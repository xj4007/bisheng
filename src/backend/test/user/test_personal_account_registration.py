"""Personal-account registration validation and wiring (二开)."""

from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import create_engine, delete
from sqlalchemy.ext.asyncio import create_async_engine
from sqlmodel import Session, SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

from bisheng.common.errcode.user import PersonalAccountConfigError
from bisheng.common.services.config_service import settings
from bisheng.core.config.personal_account import PersonalAccountConf
from bisheng.database.models.department import Department
from bisheng.database.models.group import Group
from bisheng.database.models.role import Role
from bisheng.database.models.role_access import AccessType, RoleAccess
from bisheng.database.models.tenant import Tenant
from bisheng.dsh.domain.models.unified_policy import CreditRule
from bisheng.user.domain.models.user import User, UserCreate
from bisheng.user.domain.services import personal_account
from bisheng.user.domain.services import user as users
from bisheng.user.domain.services.account_identity_service import AccountIdentityService
from bisheng.user.domain.services.personal_account import PersonalRegistrationContext

MINIMAL_MENUS = ("workstation", "home", "apps", "subscription")


@pytest.fixture
def personal_db(tmp_path, monkeypatch):
    db_path = tmp_path / "personal-registration.db"
    sync_engine = create_engine(f"sqlite:///{db_path}")
    SQLModel.metadata.create_all(
        sync_engine,
        tables=[
            Tenant.__table__,
            Department.__table__,
            Role.__table__,
            RoleAccess.__table__,
            Group.__table__,
            CreditRule.__table__,
            User.__table__,
        ],
    )
    # The ORM table has a composite primary key with autoincrement, which SQLite cannot create.
    from test.fixtures.table_definitions import TABLE_USERGROUP

    with sync_engine.begin() as connection:
        connection.exec_driver_sql(TABLE_USERGROUP)
    # The bootstrap super admin already exists, so registration is not the
    # first one and the personal-account path is reachable.
    with Session(sync_engine) as session:
        session.add(User(user_id=1, user_name="admin", password="x"))
        session.commit()
    sync_engine.dispose()
    async_engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")

    @asynccontextmanager
    async def sessions():
        async with AsyncSession(async_engine) as session:
            yield session

    monkeypatch.setattr(personal_account, "get_async_db_session", sessions)
    monkeypatch.setattr(settings, "personal_account", PersonalAccountConf(enabled=True, tenant_code="personal"))
    monkeypatch.setattr(settings.multi_tenant, "enabled", True)
    monkeypatch.setattr(settings.multi_tenant, "default_tenant_code", "default")
    monkeypatch.setattr(settings.credit_billing, "enabled", True)
    yield async_engine


async def seed_personal_account(
    engine,
    *,
    tenant_status="active",
    department_status="active",
    department_deleted=0,
    department_mounted=True,
    with_role=True,
    with_rule=True,
    rule_enabled=True,
    role_menus=MINIMAL_MENUS,
    with_group=True,
    legacy_role_rule=False,
):
    async with AsyncSession(engine) as session:
        session.add(Tenant(id=5, tenant_code="personal", tenant_name="个人", status=tenant_status))
        # Mounted child tenant: the root department stays in the Root tenant
        # tree and points back at the personal tenant.
        session.add(
            Department(
                id=10,
                dept_id="personal-users",
                name="个人用户",
                tenant_id=1,
                parent_id=1,
                status=department_status,
                is_deleted=department_deleted,
                is_tenant_root=1 if department_mounted else 0,
                mounted_tenant_id=5 if department_mounted else None,
            )
        )
        if with_role:
            session.add(Role(id=20, role_name="personal-free", role_type="tenant", tenant_id=5))
            session.add_all(
                [
                    RoleAccess(role_id=20, third_id=menu, type=AccessType.WEB_MENU.value, tenant_id=5)
                    for menu in role_menus
                ]
            )
        if with_group:
            session.add(
                Group(
                    id=30,
                    group_name="personal-free",
                    tenant_id=5,
                    visibility="private",
                    create_user=1,
                )
            )
        if with_rule:
            session.add(
                CreditRule(
                    id=1,
                    tenant_id=5,
                    subject_type="ROLE" if legacy_role_rule else "GROUP",
                    subject_id=20 if legacy_role_rule else 30,
                    monthly_token_limit=100_000_000,
                    enabled=rule_enabled,
                    updated_by=1,
                )
            )
        await session.commit()


async def test_disabled_personal_account_keeps_original_registration(monkeypatch):
    monkeypatch.setattr(settings, "personal_account", PersonalAccountConf(enabled=False))
    assert await personal_account.resolve_personal_registration() is None


async def test_resolves_configured_personal_account(personal_db):
    await seed_personal_account(personal_db)
    context = await personal_account.resolve_personal_registration()
    assert context == PersonalRegistrationContext(tenant_id=5, department_id=10, role_id=20, group_id=30)


async def test_first_registration_stays_on_default_tenant(personal_db):
    """The bootstrap super admin (user 1) must not be moved into the personal tenant."""
    await seed_personal_account(personal_db)
    async with AsyncSession(personal_db) as session:
        # Core delete: loading the ORM row would pull its relationship tables.
        await session.exec(delete(User).where(User.user_id == 1))
        await session.commit()
    assert await personal_account.resolve_personal_registration() is None


async def test_missing_personal_tenant_fails_closed(personal_db):
    with pytest.raises(PersonalAccountConfigError, match="tenant 'personal' was not found"):
        await personal_account.resolve_personal_registration()


async def test_inactive_personal_tenant_fails_closed(personal_db):
    await seed_personal_account(personal_db, tenant_status="disabled")
    with pytest.raises(PersonalAccountConfigError, match="not found or is not active"):
        await personal_account.resolve_personal_registration()


async def test_missing_personal_department_fails_closed(personal_db):
    await seed_personal_account(personal_db, department_status="archived")
    with pytest.raises(PersonalAccountConfigError, match="is not the active mounted root department"):
        await personal_account.resolve_personal_registration()


async def test_deleted_personal_department_fails_closed(personal_db):
    await seed_personal_account(personal_db, department_deleted=1)
    with pytest.raises(PersonalAccountConfigError, match="is not the active mounted root department"):
        await personal_account.resolve_personal_registration()


async def test_unmounted_personal_department_fails_closed(personal_db):
    """A standalone tenant root is not a leaf anchor; login would relocate the user."""
    await seed_personal_account(personal_db, department_mounted=False)
    with pytest.raises(PersonalAccountConfigError, match="is not the active mounted root department"):
        await personal_account.resolve_personal_registration()


async def test_missing_plan_role_fails_closed(personal_db):
    await seed_personal_account(personal_db, with_role=False)
    with pytest.raises(PersonalAccountConfigError, match="plan role 'personal-free' was not found"):
        await personal_account.resolve_personal_registration()


async def test_missing_enabled_credit_rule_fails_closed(personal_db):
    await seed_personal_account(personal_db, rule_enabled=False)
    with pytest.raises(PersonalAccountConfigError, match="no enabled monthly credit rule"):
        await personal_account.resolve_personal_registration()


async def test_missing_plan_group_fails_closed(personal_db):
    await seed_personal_account(personal_db, with_group=False)
    with pytest.raises(PersonalAccountConfigError, match="plan group 'personal-free' was not found"):
        await personal_account.resolve_personal_registration()


async def test_legacy_role_credit_rule_no_longer_satisfies_registration(personal_db):
    await seed_personal_account(personal_db, legacy_role_rule=True)
    with pytest.raises(PersonalAccountConfigError, match="no enabled monthly credit rule"):
        await personal_account.resolve_personal_registration()


async def test_plan_role_without_menu_permissions_fails_closed(personal_db):
    await seed_personal_account(personal_db, role_menus=())
    with pytest.raises(
        PersonalAccountConfigError,
        match="missing required menu permissions: workstation, home, apps, subscription",
    ):
        await personal_account.resolve_personal_registration()


async def test_plan_role_with_partial_menu_permissions_names_missing_items(personal_db):
    await seed_personal_account(personal_db, role_menus=("workstation", "home", "subscription"))
    with pytest.raises(PersonalAccountConfigError, match=r"missing required menu permissions: apps$"):
        await personal_account.resolve_personal_registration()


async def test_plan_role_with_extra_menu_permissions_succeeds(personal_db):
    """Operators may grant more than the minimum; validation only checks coverage."""
    await seed_personal_account(personal_db, role_menus=(*MINIMAL_MENUS, "linsight_task_mode", "model"))
    context = await personal_account.resolve_personal_registration()
    assert context == PersonalRegistrationContext(tenant_id=5, department_id=10, role_id=20, group_id=30)


async def test_personal_account_requires_multi_tenant(personal_db, monkeypatch):
    await seed_personal_account(personal_db)
    monkeypatch.setattr(settings.multi_tenant, "enabled", False)
    with pytest.raises(PersonalAccountConfigError, match=r"requires multi_tenant\.enabled"):
        await personal_account.resolve_personal_registration()


async def test_personal_account_requires_credit_billing(personal_db, monkeypatch):
    await seed_personal_account(personal_db)
    monkeypatch.setattr(settings.credit_billing, "enabled", False)
    with pytest.raises(PersonalAccountConfigError, match=r"requires credit_billing\.enabled"):
        await personal_account.resolve_personal_registration()


async def test_personal_tenant_must_differ_from_registration_tenant(personal_db, monkeypatch):
    await seed_personal_account(personal_db)
    monkeypatch.setattr(settings, "personal_account", PersonalAccountConf(enabled=True, tenant_code="default"))
    with pytest.raises(PersonalAccountConfigError, match="must not equal the registration tenant"):
        await personal_account.resolve_personal_registration()


async def test_default_plan_role_must_be_listed(personal_db, monkeypatch):
    await seed_personal_account(personal_db)
    monkeypatch.setattr(
        settings,
        "personal_account",
        PersonalAccountConf(
            enabled=True,
            tenant_code="personal",
            default_plan_role_name="not-a-plan",
            plan_role_names=["personal-free"],
        ),
    )
    with pytest.raises(PersonalAccountConfigError, match="is not in plan_role_names"):
        await personal_account.resolve_personal_registration()


async def test_registration_uses_personal_tenant_department_and_plan_role(monkeypatch):
    monkeypatch.setattr(
        users,
        "settings",
        SimpleNamespace(get_from_db=lambda _: False, multi_tenant=SimpleNamespace(enabled=False)),
    )
    monkeypatch.setattr(
        personal_account,
        "resolve_personal_registration",
        AsyncMock(return_value=PersonalRegistrationContext(tenant_id=5, department_id=10, role_id=20, group_id=30)),
    )

    async def persist(row, *, bootstrap, role_ids, group_ids):
        assert bootstrap is True
        assert role_ids == [20]
        assert group_ids == [30]
        row.user_id = 2
        return row

    create = AsyncMock(side_effect=persist)
    monkeypatch.setattr(AccountIdentityService, "acreate_local", create)
    sync = AsyncMock()
    monkeypatch.setattr(users.LegacyRBACSyncService, "sync_user_auth_created", sync)
    monkeypatch.setattr(users.UserService, "decrypt_md5_password_strict", lambda _: "encrypted-password-hash")
    monkeypatch.setattr(users.UserService, "_resolve_registration_tenant_id", AsyncMock(return_value=1))
    default_tenant = AsyncMock()
    monkeypatch.setattr(users.UserService, "_ensure_user_default_tenant_association", default_tenant)
    guest_department = AsyncMock()
    monkeypatch.setattr(users.UserService, "_ensure_user_guest_department_membership", guest_department)
    personal_department = AsyncMock()
    monkeypatch.setattr(users.UserService, "_ensure_personal_department_membership", personal_department)
    monkeypatch.setattr(users.UserService, "areconcile_first_user_dashboard_permissions", AsyncMock())

    from bisheng.api.services.audit_log import AuditLogService

    monkeypatch.setattr(AuditLogService, "record", lambda **kwargs: None)

    row = await users.UserService.user_register(
        UserCreate(user_name="personal", external_id="personal-1", password="ciphertext")
    )

    assert row.user_id == 2
    create.assert_awaited_once()
    sync.assert_awaited_once_with(2, [20])
    default_tenant.assert_awaited_once_with(2, tenant_id=5)
    personal_department.assert_awaited_once_with(2, 10)
    guest_department.assert_not_awaited()
