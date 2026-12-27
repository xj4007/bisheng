"""personal_account.enabled=false keeps desktop usage/models markers off or omitted."""

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx

import bisheng.user.domain.services.personal_account as personal_account
from bisheng.common.services.config_service import settings
from bisheng.core.config.personal_account import PersonalAccountConf
from bisheng.dsh.api.endpoints import models as endpoints
from test.dsh.test_model_service import service_setup  # noqa: F401
from test.dsh.test_models_api import app_setup  # noqa: F401


async def test_disabled_personal_account_never_reports_personal_plan(monkeypatch):
    monkeypatch.setattr(settings, "personal_account", PersonalAccountConf(enabled=False, tenant_code="personal"))
    monkeypatch.setattr(settings.credit_billing, "enabled", True)

    def fail_db(*_args, **_kwargs):
        raise AssertionError("disabled personal_account must not query the database")

    monkeypatch.setattr(personal_account, "get_sync_db_session", fail_db)

    assert personal_account.personal_tenant_type("personal") == "standard"
    assert personal_account.personal_tenant_type("enterprise") == "standard"
    assert await personal_account.read_personal_plan_unconfigured(3) == (False, False)


async def test_disabled_personal_account_keeps_usage_and_models_unconfigured_flags_false(app_setup, monkeypatch):  # noqa: F811
    app, _runtime, model_runtime, *_ = app_setup
    monkeypatch.setattr(settings, "personal_account", PersonalAccountConf(enabled=False, tenant_code="personal"))
    monkeypatch.setattr(settings.credit_billing, "enabled", True)
    policy = SimpleNamespace(monthly_token_limit=0, model_configs=[])
    monkeypatch.setattr(endpoints, "read_policy", AsyncMock(return_value=policy))
    model_runtime.prepare_month = AsyncMock(
        return_value={
            "used": 0,
            "limit": 0,
            "remaining": 0,
            "models": {},
            "model_limits": {},
            "source": "live",
            "quota_state": "ready",
            "as_of": datetime(2026, 9, 1),
        }
    )
    headers = {"Authorization": "Bearer dedicated"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://bisheng.example") as client:
        usage = (await client.get("/api/v1/dsh/usage", headers=headers)).json()
        assert usage["quota_unconfigured"] is False
        assert usage["models_unconfigured"] is False
        monkeypatch.setattr(
            model_runtime.model,
            "list_models",
            AsyncMock(return_value={"object": "list", "data": []}),
        )
        models = (await client.get("/api/v1/dsh/models", headers=headers)).json()
        assert models["data"] == []
        # Switch off keeps the upstream /dsh/models payload byte-identical (no extra field).
        assert "models_unconfigured" not in models
