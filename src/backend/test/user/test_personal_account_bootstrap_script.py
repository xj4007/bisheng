"""Unit tests for scripts/personal_account_bootstrap.py (no database required)."""

import argparse
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from bisheng.common.dependencies.user_deps import UserPayload
from bisheng.common.errcode.role import RoleNameDuplicateError
from bisheng.common.services.config_service import settings
from bisheng.database.models.role import RoleDao
from bisheng.role.domain.repositories.role_definition_repository import RoleDefinitionRepository
from bisheng.role.domain.services.role_service import RoleService
from scripts import personal_account_bootstrap as script


def _base_args(*extra: str) -> list[str]:
    return [
        "--operator-user-id",
        "1",
        "--tenant-name",
        "Personal",
        "--parent-department-id",
        "2",
        "--department-name",
        "Personal Users",
        "--plan",
        "personal-free=10",
        *extra,
    ]


def test_build_parser_requires_operator_plan_and_tenant_inputs():
    with pytest.raises(SystemExit):
        script.build_parser().parse_args([])
    args = script.build_parser().parse_args(_base_args())
    assert args.plan == [("personal-free", "10")]
    assert args.visible_model == []
    assert args.shared_provider_ids == []


@pytest.mark.parametrize(
    "value",
    [
        "personal-free",
        "=10",
        "personal-free=",
        "personal-free=0.01",
        "personal-free=1000000.1",
        "personal-free=abc",
    ],
)
def test_parse_plan_rejects_invalid_values(value):
    with pytest.raises(argparse.ArgumentTypeError):
        script._parse_plan_arg(value)


def test_parse_plan_accepts_credit_input():
    assert script._parse_plan_arg(" personal-pro = 500 ") == ("personal-pro", "500")


def test_parse_visible_model_accepts_everyone_and_role_list():
    assert script._parse_visible_model_arg("1=everyone") == (1, None)
    assert script._parse_visible_model_arg("2=personal-free, personal-pro,personal-free") == (
        2,
        ("personal-free", "personal-pro"),
    )
    with pytest.raises(argparse.ArgumentTypeError):
        script._parse_visible_model_arg("3")
    with pytest.raises(argparse.ArgumentTypeError):
        script._parse_visible_model_arg("3=")


def test_validate_args_applies_defaults_and_rejects_unknown_visibility_role(monkeypatch):
    monkeypatch.setattr(settings.personal_account, "tenant_code", "personal")
    monkeypatch.setattr(settings.multi_tenant, "default_tenant_code", "default")
    monkeypatch.setattr(settings.personal_account, "default_plan_role_name", "personal-free")
    parser = script.build_parser()
    args = parser.parse_args(_base_args("--visible-model", "4=personal-free"))
    script._validate_args(parser, args)
    assert args.tenant_code == "personal"
    assert args.default_plan_role == "personal-free"

    args = parser.parse_args(_base_args("--visible-model", "4=missing-role"))
    with pytest.raises(SystemExit):
        script._validate_args(parser, args)
    args = parser.parse_args(_base_args("--tenant-code", "default"))
    with pytest.raises(SystemExit):
        script._validate_args(parser, args)


def test_validate_switches_requires_multi_tenant_and_credit_billing(monkeypatch):
    monkeypatch.setattr(settings.multi_tenant, "enabled", False)
    monkeypatch.setattr(settings.credit_billing, "enabled", True)
    with pytest.raises(script.BootstrapError) as error:
        script.validate_switches()
    assert error.value.exit_code == script.EXIT_PRECONDITION

    monkeypatch.setattr(settings.multi_tenant, "enabled", True)
    monkeypatch.setattr(settings.credit_billing, "enabled", False)
    with pytest.raises(script.BootstrapError):
        script.validate_switches()

    monkeypatch.setattr(settings.credit_billing, "enabled", True)
    script.validate_switches()


def test_price_state_reports_missing_invalid_and_ok():
    assert script._price_state(None) == "missing"
    assert script._price_state({"currency": "CNY"}) == "invalid"
    valid = {
        "currency": "CNY",
        "input": "1",
        "cache_read": "0",
        "output": "1",
        "source": "MANUAL",
    }
    assert script._price_state(valid) == "ok"


async def test_ensure_plan_roles_keeps_existing_role_and_creates_missing_one(monkeypatch):
    operator = UserPayload(user_id=1, user_name="root", user_role=[], tenant_id=1, is_global_super=True)
    existing = SimpleNamespace(id=71, role_name="personal-free")
    created = SimpleNamespace(id=72, role_name="personal-pro")

    async def fake_lookup(tenant_id, role_type, role_name, department_id):
        assert (tenant_id, role_type, role_name, department_id) == (3, "tenant", "personal-free", None)
        return existing

    async def fake_menu(role):
        assert role is existing
        return [SimpleNamespace(third_id=key) for key in ("workstation", "home", "apps")]

    monkeypatch.setattr(RoleDao, "aget_role_by_name", fake_lookup)
    monkeypatch.setattr(RoleDefinitionRepository, "menu", fake_menu)
    create = AsyncMock(side_effect=[RoleNameDuplicateError(), created])
    monkeypatch.setattr(RoleService, "create_role_with_menu", create)

    rows = await script._ensure_plan_roles(3, ["personal-free", "personal-pro"], operator)

    assert rows["personal-free"] == {"id": 71, "action": "exists", "missing_menus": ["subscription"]}
    assert rows["personal-pro"] == {"id": 72, "action": "created", "missing_menus": []}
    assert create.await_count == 2
    assert list(create.await_args_list[0].args[0].menu_ids) == list(script.PLAN_ROLE_MINIMAL_MENUS)
    assert create.await_args_list[0].args[1].tenant_id == 3
