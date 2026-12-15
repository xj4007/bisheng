"""Personal-account plan role uniqueness (二开)."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlmodel import select

from bisheng.common.errcode.role import PersonalPlanRoleRequiredError
from bisheng.common.services.config_service import settings
from bisheng.core.config.personal_account import PersonalAccountConf
from bisheng.core.context.tenant import bypass_tenant_filter
from bisheng.database.constants import AdminRole
from bisheng.database.models.audit_log import AuditLog
from bisheng.database.models.department import Department, UserDepartment
from bisheng.database.models.role import Role
from bisheng.database.models.tenant import Tenant, UserTenant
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

    await policy_db.create(AuditLog)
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
                ]
            )
            (await session.get(UserTenant, 2)).tenant_id = 9
            await session.commit()

    await replace_policy_bindings(78, 9, set(), {50})
    with bypass_tenant_filter():
        async with policy_db.sessions() as session:
            rows = (await session.exec(select(UserRole).where(UserRole.user_id == 78))).all()
            assert [(row.role_id, row.tenant_id) for row in rows] == [(50, 9)]

    with pytest.raises(PersonalPlanRoleRequiredError):
        await replace_policy_bindings(78, 9, set(), {50, 52})
    with pytest.raises(PersonalPlanRoleRequiredError):
        await replace_policy_bindings(78, 9, {50}, {51})

    with bypass_tenant_filter():
        async with policy_db.sessions() as session:
            rows = (await session.exec(select(UserRole).where(UserRole.user_id == 78))).all()
            assert [row.role_id for row in rows] == [50]
