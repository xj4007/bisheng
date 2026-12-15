"""Personal tenants fail closed for quota and model visibility (二开)."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlmodel import Session

from bisheng.common.services.config_service import settings
from bisheng.core.config.personal_account import PersonalAccountConf
from bisheng.database.models.tenant import Tenant
from bisheng.dsh.domain.models.unified_policy import (
    CreditRule,
    ModelVisibility,
    PersonalLedgerState,
    UnifiedPolicyAudit,
)
from bisheng.dsh.domain.repositories.unified_policy import UnifiedPolicyRepository
from bisheng.dsh.domain.schemas.unified_policy import (
    UNLIMITED_TOKEN_LIMIT,
    CreditRuleInput,
    ModelVisibilityInput,
    PolicySubject,
)
from test.dsh.test_subject_policy import subject_store as subject_store


@pytest.fixture
def store(subject_store):
    for model in (CreditRule, ModelVisibility, PersonalLedgerState, UnifiedPolicyAudit):
        model.__table__.create(subject_store)
    from bisheng.core.database.tenant_filter import register_tenant_filter_events

    register_tenant_filter_events()
    return subject_store


@pytest.fixture
def personal_store(store, monkeypatch):
    monkeypatch.setattr(settings, "personal_account", PersonalAccountConf(enabled=True, tenant_code="personal"))
    with Session(store) as session, session.begin():
        session.get(Tenant, 2).tenant_code = "personal"
    return store


def test_personal_tenant_without_policy_fails_closed(personal_store):
    with Session(personal_store) as session:
        repo = UnifiedPolicyRepository(session)
        policy = repo.effective(21, model_ids=[7])
        assert policy.monthly_token_limit == 0
        assert policy.allowed_model_ids == []
        assert repo.visible_model_ids(21, [7]) == set()
        assert repo.preview_user_limit(21, CreditRuleInput(version=0, monthly_credits="0", enabled=False)) == 0


def test_personal_tenant_explicit_policy_applies(personal_store):
    with Session(personal_store) as session, session.begin():
        repo = UnifiedPolicyRepository(session)
        repo.save_rule(PolicySubject(kind="ROLE", id=41), 20, CreditRuleInput(version=0, monthly_credits="500"))
        repo.save_visibility(7, 20, ModelVisibilityInput(version=0, everyone=True))
        repo.save_visibility(8, 20, ModelVisibilityInput(version=0, subjects=[PolicySubject(kind="ROLE", id=41)]))

    with Session(personal_store) as session:
        repo = UnifiedPolicyRepository(session)
        assert repo.effective(20).monthly_token_limit == 500_000_000
        assert repo.effective(20).allowed_model_ids == [7, 8]
        assert repo.effective(21).monthly_token_limit == 0
        assert repo.effective(21).allowed_model_ids == [7]
        assert repo.visible_model_ids(20, [7, 8]) == {7, 8}
        assert repo.visible_model_ids(21, [7, 8]) == {7}


def test_non_personal_tenant_keeps_unlimited_default(store, monkeypatch):
    monkeypatch.setattr(settings, "personal_account", PersonalAccountConf(enabled=True, tenant_code="personal"))
    with Session(store) as session:
        repo = UnifiedPolicyRepository(session)
        policy = repo.effective(21, model_ids=[7])
        assert policy.monthly_token_limit == UNLIMITED_TOKEN_LIMIT
        assert policy.allowed_model_ids == [7]
        assert repo.visible_model_ids(21, [7]) == {7}


async def test_billing_disabled_personal_tenant_reports_zero(monkeypatch):
    from bisheng.dsh.api.endpoints.unified_policy import month_credits
    from bisheng.user.domain.services import personal_account

    monkeypatch.setattr(settings.credit_billing, "enabled", False)
    runtime = SimpleNamespace(settings=SimpleNamespace(billing_timezone="UTC"))

    monkeypatch.setattr(personal_account, "is_personal_tenant_async", AsyncMock(return_value=True))
    personal = await month_credits(runtime, 2, 21)
    assert personal["limit"] == "0"
    assert personal["used"] is None
    assert personal["billing_enabled"] is False

    monkeypatch.setattr(personal_account, "is_personal_tenant_async", AsyncMock(return_value=False))
    enterprise = await month_credits(runtime, 1, 21)
    assert enterprise["unlimited"] is True
    assert enterprise["billing_enabled"] is False
