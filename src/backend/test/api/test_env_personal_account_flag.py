"""GET /api/v1/env exposes the personal-account switch for registration gating."""

from __future__ import annotations

from types import SimpleNamespace


def test_env_exposes_personal_account_enabled(monkeypatch):
    from bisheng.api.v1 import endpoints as endpoints_module

    settings = endpoints_module.bisheng_settings
    # Patch on the class: ConfigService is a pydantic model with
    # validate_assignment, so assigning a non-field on the instance raises.
    settings_cls = type(settings)
    monkeypatch.setattr(settings_cls, "get_from_db", lambda self, key: None)
    monkeypatch.setattr(
        settings_cls,
        "get_system_login_method",
        lambda self: SimpleNamespace(bisheng_pro=False, dashboard_pro=False),
    )
    monkeypatch.setattr(
        settings_cls,
        "get_knowledge",
        lambda self: SimpleNamespace(image_parser_enabled=False, version_management=None),
    )

    monkeypatch.setattr(settings.personal_account, "enabled", True)
    assert endpoints_module.get_env().data["personal_account_enabled"] is True

    monkeypatch.setattr(settings.personal_account, "enabled", False)
    assert endpoints_module.get_env().data["personal_account_enabled"] is False
