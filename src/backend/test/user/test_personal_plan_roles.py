"""Personal-account plan role uniqueness (二开)."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlmodel import select

from bisheng.common.errcode.role import PersonalPlanRoleRequiredError
from bisheng.common.errcode.user import PersonalAccountConfigError
from bisheng.common.services.config_service import settings
from bisheng.core.config.personal_account import PersonalAccountConf
from bisheng.core.context.tenant import bypass_tenant_filter
from bisheng.database.constants import AdminRole
from bisheng.database.models.audit_log import AuditLog
from bisheng.database.models.department import Department, UserDepartment
from bisheng.database.models.group import Group
from bisheng.database.models.role import Role
from bisheng.database.models.tenant import Tenant, UserTenant
from bisheng.database.models.user_group import UserGroup
from bisheng.user.domain.models.user import User
from bisheng.user.domain.models.user_role import UserRole
from bisheng.user.domain.services import personal_account
from bisheng.user.domain.services.personal_account import enforce_personal_plan_role
from test.fixtures.managed_tenant import managed_db as managed_db
from test.role.test_effective_roles import policy_db as policy_db

FREE = SimpleNamespace(id=20, role_name="personal-free", role_type="tenant", tenant_id=5, department_id=None)
PRO = SimpleNamespace(id=21, role_name="personal-pro", role_type="tenant", tenant_id=5, department_id=None)
OTHER = SimpleNamespace(id=22, role_name="other", role_type="tenant", tenant_id=5, department_id=None)


async def test_personal_tenant_requires_exactly_one_plan_role(monkeypatch):
    monkeypatch.setattr(personal_account, "ais_personal_tenant", AsyncMock(return_value=True))
    await enforce_personal_plan_role(None, 5, [FREE, PRO, OTHER], {20})
    with pytest.raises(PersonalPlanRoleRequiredError, match="found 0"):
        await enforce_personal_plan_role(None, 5, [FREE, PRO, OTHER], {22})
    with pytest.raises(PersonalPlanRoleRequiredError, match="found 2"):
        await enforce_personal_plan_role(None, 5, [FREE, PRO, OTHER], {20, 21})


async def test_admin_role_and_non_personal_tenant_bypass_plan_check(monkeypatch):
    personal_tenant = AsyncMock(return_value=True)
    monkeypatch.setattr(personal_account, "ais_personal_tenant", personal_tenant)
    await enforce_personal_plan_role(None, 5, [], {AdminRole})
    personal_tenant.assert_not_awaited()

    monkeypatch.setattr(personal_account, "ais_personal_tenant", AsyncMock(return_value=False))
    await enforce_personal_plan_role(None, 6, [FREE, OTHER], {22})


async def test_replace_policy_bindings_enforces_one_plan_role(policy_db, monkeypatch):
    from bisheng.user.application.policy_bindings import replace_policy_bindings

    await policy_db.create(AuditLog, Group, UserGroup)
    monkeypatch.setattr(settings, "personal_account", PersonalAccountConf(enabled=True, tenant_code="personal"))
    with bypass_tenant_filter():
        async with policy_db.sessions() as session:
            session.add(Tenant(id=9, tenant_code="personal", tenant_name="Personal", root_dept_id=90))
            session.add(Department(id=90, dept_id="personal-users", name="Personal users", tenant_id=9, path="/90/"))
            session.add(UserDepartment(id=3, user_id=78, department_id=90, is_primary=1))
            session.add_all(
                [
                    Role(id=50, role_name="personal-free", role_type="tenant", tenant_id=9),
                    Role(id=51, role_name="other", role_type="tenant", tenant_id=9),
                    Role(id=52, role_name="personal-pro", role_type="tenant", tenant_id=9),
                    Group(id=501, group_name="personal-free", tenant_id=9, visibility="private", create_user=1),
                    Group(id=502, group_name="personal-pro", tenant_id=9, visibility="private", create_user=1),
                    Group(id=503, group_name="ops-circle", tenant_id=9, visibility="private", create_user=1),
                    UserGroup(user_id=78, group_id=502, is_group_admin=False, tenant_id=9),
                    UserGroup(user_id=78, group_id=503, is_group_admin=False, tenant_id=9),
                ]
            )
            (await session.get(UserTenant, 2)).tenant_id = 9
            await session.commit()

    await replace_policy_bindings(78, 9, set(), {50})
    with bypass_tenant_filter():
        async with policy_db.sessions() as session:
            rows = (await session.exec(select(UserRole).where(UserRole.user_id == 78))).all()
            assert [(row.role_id, row.tenant_id) for row in rows] == [(50, 9)]
            group_ids = sorted(
                row.group_id for row in (await session.exec(select(UserGroup).where(UserGroup.user_id == 78))).all()
            )
            # Switched from stale pro group to free group; non-plan group 503 is preserved.
            assert group_ids == [501, 503]

    # Switching free -> pro swaps group membership in the same transaction.
    await replace_policy_bindings(78, 9, {50}, {52})
    with bypass_tenant_filter():
        async with policy_db.sessions() as session:
            role_ids = [
                row.role_id for row in (await session.exec(select(UserRole).where(UserRole.user_id == 78))).all()
            ]
            group_ids = sorted(
                row.group_id for row in (await session.exec(select(UserGroup).where(UserGroup.user_id == 78))).all()
            )
            assert role_ids == [52]
            assert group_ids == [502, 503]

    with pytest.raises(PersonalPlanRoleRequiredError):
        await replace_policy_bindings(78, 9, set(), {52, 50})
    with pytest.raises(PersonalPlanRoleRequiredError):
        await replace_policy_bindings(78, 9, {52}, {51})

    with bypass_tenant_filter():
        async with policy_db.sessions() as session:
            rows = (await session.exec(select(UserRole).where(UserRole.user_id == 78))).all()
            assert [row.role_id for row in rows] == [52]
            group_ids = sorted(
                row.group_id for row in (await session.exec(select(UserGroup).where(UserGroup.user_id == 78))).all()
            )
            assert group_ids == [502, 503]

    # Missing target plan group fails closed and rolls back the role change too.
    with bypass_tenant_filter():
        async with policy_db.sessions() as session:
            await session.delete(await session.get(Group, 501))
            await session.commit()

    with pytest.raises(PersonalAccountConfigError, match="personal plan group 'personal-free' was not found"):
        await replace_policy_bindings(78, 9, {52}, {50})

    with bypass_tenant_filter():
        async with policy_db.sessions() as session:
            role_ids = [
                row.role_id for row in (await session.exec(select(UserRole).where(UserRole.user_id == 78))).all()
            ]
            group_ids = sorted(
                row.group_id for row in (await session.exec(select(UserGroup).where(UserGroup.user_id == 78))).all()
            )
            assert role_ids == [52]
            assert group_ids == [502, 503]


async def test_backfill_plan_group_memberships_is_batched_idempotent_and_dry_run_safe(policy_db, monkeypatch):
    monkeypatch.setattr(settings, "personal_account", PersonalAccountConf(enabled=True, tenant_code="personal"))
    monkeypatch.setattr(personal_account, "get_async_db_session", policy_db.sessions)
    with bypass_tenant_filter():
        async with policy_db.sessions() as session:
            await policy_db.create(AuditLog, Group, UserGroup)
            session.add(Tenant(id=9, tenant_code="personal", tenant_name="Personal", root_dept_id=90))
            session.add(Department(id=90, dept_id="personal-users", name="Personal users", tenant_id=9, path="/90/"))
            session.add_all(
                [
                    Role(id=50, role_name="personal-free", role_type="tenant", tenant_id=9),
                    Role(id=52, role_name="personal-pro", role_type="tenant", tenant_id=9),
                    Role(id=53, role_name="other", role_type="tenant", tenant_id=9),
                    Group(id=501, group_name="personal-free", tenant_id=9),
                    Group(id=502, group_name="personal-pro", tenant_id=9),
                    Group(id=503, group_name="ops-circle", tenant_id=9),
                ]
            )
            # 78: missing -> add 501; 79: already ok -> untouched; 80: stale 502 -> swap to 501;
            # 81: AdminRole -> skipped; 82: two plan roles -> skipped; 83: keep non-plan 503, add 501.
            for uid in (79, 80, 81, 82, 83):
                session.add(User(user_id=uid, user_name=f"u{uid}", password="fixture-only"))
            session.add_all(
                [
                    UserRole(user_id=78, role_id=50, tenant_id=9),
                    UserRole(user_id=79, role_id=52, tenant_id=9),
                    UserRole(user_id=80, role_id=50, tenant_id=9),
                    UserRole(user_id=81, role_id=AdminRole, tenant_id=9),
                    UserRole(user_id=81, role_id=50, tenant_id=9),
                    UserRole(user_id=82, role_id=50, tenant_id=9),
                    UserRole(user_id=82, role_id=52, tenant_id=9),
                    UserRole(user_id=83, role_id=50, tenant_id=9),
                    UserGroup(user_id=79, group_id=502, is_group_admin=False, tenant_id=9),
                    UserGroup(user_id=80, group_id=502, is_group_admin=False, tenant_id=9),
                    UserGroup(user_id=83, group_id=503, is_group_admin=False, tenant_id=9),
                ]
            )
            await session.commit()

    dry = await personal_account.backfill_personal_plan_group_memberships(9, batch_size=2, apply=False)
    assert dry == {"applied": False, "scanned": 5, "planned": 3, "changed": 0}
    with bypass_tenant_filter():
        async with policy_db.sessions() as session:
            rows_78 = (await session.exec(select(UserGroup).where(UserGroup.user_id == 78))).all()
            assert rows_78 == []

    applied = await personal_account.backfill_personal_plan_group_memberships(9, batch_size=2, apply=True)
    assert applied == {"applied": True, "scanned": 5, "planned": 3, "changed": 3}

    async def groups_of(uid: int) -> list[int]:
        with bypass_tenant_filter():
            async with policy_db.sessions() as session:
                rows = (await session.exec(select(UserGroup).where(UserGroup.user_id == uid))).all()
                return sorted(int(r.group_id) for r in rows)

    assert await groups_of(78) == [501]
    assert await groups_of(79) == [502]
    assert await groups_of(80) == [501]
    assert await groups_of(81) == []
    assert await groups_of(82) == []
    assert await groups_of(83) == [501, 503]

    again = await personal_account.backfill_personal_plan_group_memberships(9, batch_size=2, apply=True)
    assert again == {"applied": True, "scanned": 5, "planned": 0, "changed": 0}
