"""Bootstrap the personal-account tenant, plan roles, credits and model visibility.

Run from src/backend with the same ``config`` the API uses. The command is
additive and idempotent: missing records are created, existing records are kept
as configured and any gap is listed under ``unconfigured``.

  python scripts/personal_account_bootstrap.py
      --operator-user-id 1 --tenant-name "个人用户"
      --parent-department-id 2 --department-name "个人用户"
      --plan personal-free=10 --plan personal-pro=500 --plan personal-ultra=2000
      --visible-model 1=everyone --visible-model 2=personal-pro,personal-ultra
      --shared-provider-id 4

The script verifies ``multi_tenant.enabled`` and ``credit_billing.enabled``
first, creates a child tenant through the normal department + mount service
path (never the retired tenant-creation route), creates missing plan roles with
the minimal desktop menu set plus same-name plan groups, initializes missing
GROUP credit rules and model visibility rows (upstream F030 retired ROLE policy
subjects), then prints the generated ``personal_account`` config snippet
plus every unconfigured item (missing role menus, disabled credit rules, models
without visibility, models without valid pricing, requested models not visible
in the tenant).

It does not configure payment, orders or wallets; plan credits and model
visibility are operator business inputs. Pricing is reported, not guessed.

Exit codes: 0 success, 1 unexpected runtime failure, 2 precondition/argument
failure, 3 conflicting existing state.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from loguru import logger
from pydantic import ValidationError
from sqlmodel import select

from bisheng.common.errcode.dsh import DshOperationConflictError
from bisheng.common.errcode.role import RoleNameDuplicateError
from bisheng.common.services.config_service import settings
from bisheng.core.context import close_app_context, initialize_app_context
from bisheng.core.context.tenant import management_tenant_scope, set_current_tenant_id, tenant_execution_scope
from bisheng.core.database import get_sync_db_session, sync_get_database_connection
from bisheng.database.models.department import DepartmentDao
from bisheng.database.models.group import Group
from bisheng.database.models.role import RoleDao
from bisheng.database.models.tenant import ROOT_TENANT_ID, TenantDao
from bisheng.dsh.domain.schemas.unified_policy import CreditRuleInput
from bisheng.user.domain.services.personal_account import PERSONAL_PLAN_MINIMAL_MENUS

EXIT_PRECONDITION = 2
EXIT_CONFLICT = 3


class BootstrapError(Exception):
    def __init__(self, message: str, exit_code: int):
        super().__init__(message)
        self.exit_code = exit_code


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"expected a positive integer, got {value!r}") from error
    if number <= 0:
        raise argparse.ArgumentTypeError(f"expected a positive integer, got {value!r}")
    return number


def _parse_plan_arg(value: str) -> tuple[str, str]:
    role_name, separator, credits = value.partition("=")
    role_name = role_name.strip()
    credits = credits.strip()
    if not separator or not role_name or not credits:
        raise argparse.ArgumentTypeError("expected ROLE=CREDITS")
    if len(role_name) > 128:
        raise argparse.ArgumentTypeError("role name must be at most 128 characters")
    try:
        CreditRuleInput(version=0, monthly_credits=credits)
    except ValidationError as error:
        message = error.errors()[0].get("msg", str(error))
        raise argparse.ArgumentTypeError(f"invalid credits for {role_name!r}: {message}") from error
    return role_name, credits


def _parse_visible_model_arg(value: str) -> tuple[int, tuple[str, ...] | None]:
    raw_model, separator, raw_scope = value.partition("=")
    if not separator:
        raise argparse.ArgumentTypeError("expected MODEL_ID=everyone or MODEL_ID=ROLE[,ROLE]")
    try:
        model_id = int(raw_model.strip())
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"invalid model ID {raw_model!r}") from error
    if model_id <= 0:
        raise argparse.ArgumentTypeError(f"invalid model ID {raw_model!r}")
    scope = raw_scope.strip()
    if scope == "everyone":
        return model_id, None
    parts = [part.strip() for part in scope.split(",")]
    if not scope or any(not part for part in parts):
        raise argparse.ArgumentTypeError("expected 'everyone' or a comma-separated list of plan names")
    return model_id, tuple(dict.fromkeys(parts))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--operator-user-id",
        type=_positive_int,
        required=True,
        help="An active Root global-super administrator",
    )
    parser.add_argument(
        "--tenant-code",
        help="Personal tenant code (default: settings.personal_account.tenant_code)",
    )
    parser.add_argument("--tenant-name", required=True, help="Display name for a new child tenant")
    parser.add_argument(
        "--parent-department-id",
        type=_positive_int,
        required=True,
        help="Active non-root Root-tenant department that will hold the mounted department",
    )
    parser.add_argument("--department-name", required=True, help="Child tenant root department name (2-50 chars)")
    parser.add_argument(
        "--plan",
        action="append",
        type=_parse_plan_arg,
        required=True,
        metavar="ROLE=CREDITS",
        help="Plan name and monthly credits; repeat for each plan (creates menu role + plan group)",
    )
    parser.add_argument(
        "--default-plan-role",
        help="Default registration role (default: settings.personal_account.default_plan_role_name)",
    )
    parser.add_argument(
        "--visible-model",
        action="append",
        type=_parse_visible_model_arg,
        default=[],
        metavar="MODEL_ID=everyone|PLAN[,PLAN]",
        help="Create a missing ModelVisibility row for this model; repeatable",
    )
    parser.add_argument(
        "--shared-provider-id",
        dest="shared_provider_ids",
        action="append",
        type=_positive_int,
        default=[],
        metavar="ID",
        help="Root LLM provider ID shared with a newly mounted child; repeatable",
    )
    parser.add_argument(
        "--backfill-members",
        action="store_true",
        help="Apply plan group membership reconciliation for existing personal users (default: dry-run count only)",
    )
    return parser


def _validate_args(parser: argparse.ArgumentParser, args) -> None:
    args.tenant_name = args.tenant_name.strip()
    args.department_name = args.department_name.strip()
    if not args.tenant_name:
        parser.error("--tenant-name must not be empty")
    if len(args.tenant_name) > 128:
        parser.error("--tenant-name must be at most 128 characters")
    if not 2 <= len(args.department_name) <= 50:
        parser.error("--department-name must be 2-50 characters")

    role_names = [name for name, _credits in args.plan]
    if len(set(role_names)) != len(role_names):
        parser.error("--plan role names must be unique")

    tenant_code = (args.tenant_code or settings.personal_account.tenant_code).strip()
    if not tenant_code:
        parser.error("--tenant-code must not be empty")
    if len(tenant_code) > 64:
        parser.error("--tenant-code must be at most 64 characters")
    default_tenant_code = (settings.multi_tenant.default_tenant_code or "default").strip()
    if tenant_code == default_tenant_code:
        parser.error("--tenant-code must not be the default tenant code")

    default_role = (args.default_plan_role or settings.personal_account.default_plan_role_name).strip()
    if default_role not in role_names:
        parser.error("--default-plan-role must be one of the --plan role names")

    args.tenant_code = tenant_code
    args.default_plan_role = default_role
    args.shared_provider_ids = list(dict.fromkeys(args.shared_provider_ids))

    seen_model_ids: set[int] = set()
    for model_id, scope_names in args.visible_model:
        if model_id in seen_model_ids:
            parser.error(f"--visible-model {model_id} was specified more than once")
        seen_model_ids.add(model_id)
        if scope_names is None:
            continue
        unknown = [name for name in scope_names if name not in role_names]
        if unknown:
            parser.error(f"--visible-model {model_id} names plans not declared in --plan: {', '.join(unknown)}")


def validate_switches() -> None:
    if not settings.multi_tenant.enabled:
        raise BootstrapError("multi_tenant.enabled must be true to initialize the personal tenant", EXIT_PRECONDITION)
    if not settings.credit_billing.enabled:
        raise BootstrapError(
            "credit_billing.enabled must be true to initialize personal plan credits", EXIT_PRECONDITION
        )


async def _find_child_department(parent_id: int, name: str):
    children = await DepartmentDao.aget_children(parent_id)
    return next((row for row in children if row.name == name), None)


async def _existing_mount(tenant, notes: list[str]):
    if tenant.parent_tenant_id != ROOT_TENANT_ID:
        raise BootstrapError(
            f"Tenant {tenant.tenant_code!r} is not a child of the Root tenant; refusing to modify it",
            EXIT_CONFLICT,
        )
    if tenant.status != "active":
        raise BootstrapError(f"Tenant {tenant.tenant_code!r} is {tenant.status!r}, not active", EXIT_CONFLICT)
    if tenant.root_dept_id is None:
        raise BootstrapError(f"Tenant {tenant.tenant_code!r} has no root department", EXIT_CONFLICT)
    department = await DepartmentDao.aget_by_id(tenant.root_dept_id)
    if (
        department is None
        or department.is_deleted
        or department.status != "active"
        or int(getattr(department, "is_tenant_root", 0) or 0) != 1
        or department.mounted_tenant_id != tenant.id
        or department.parent_id is None
    ):
        raise BootstrapError(
            f"Mounted department for tenant {tenant.tenant_code!r} is missing or inconsistent",
            EXIT_CONFLICT,
        )
    notes.append(
        "An existing tenant was found; --tenant-name, --parent-department-id, --department-name "
        "and --shared-provider-id are ignored."
    )
    return department


async def _ensure_tenant(args, operator, tenant_code: str, notes: list[str]):
    from bisheng.common.errcode.department import DepartmentNameDuplicateError
    from bisheng.common.errcode.tenant_tree import (
        TenantTreeMountConflictError,
        TenantTreeNestingForbiddenError,
        TenantTreeRootDeptMountError,
    )
    from bisheng.department.domain.schemas.department_schema import DepartmentCreate
    from bisheng.department.domain.services.department_service import DepartmentService
    from bisheng.tenant.domain.services.tenant_mount_service import TenantMountService

    tenant = await TenantDao.aget_by_code(tenant_code)
    if tenant is not None:
        department = await _existing_mount(tenant, notes)
        return tenant, department, False, False

    parent = await DepartmentDao.aget_by_id(args.parent_department_id)
    if parent is None or parent.is_deleted or parent.status != "active":
        raise BootstrapError(
            f"Parent department {args.parent_department_id} was not found or is not active", EXIT_PRECONDITION
        )
    if (
        parent.tenant_id != ROOT_TENANT_ID
        or parent.parent_id is None
        or int(getattr(parent, "is_tenant_root", 0) or 0) == 1
        or parent.mounted_tenant_id is not None
    ):
        raise BootstrapError(
            f"Parent department {args.parent_department_id} must be a non-root department of the Root tenant "
            "without a mounted tenant",
            EXIT_CONFLICT,
        )

    department = await _find_child_department(parent.id, args.department_name)
    department_created = False
    if department is None:
        try:
            department = await DepartmentService.acreate_department(
                DepartmentCreate(name=args.department_name, parent_id=parent.id),
                operator,
            )
        except DepartmentNameDuplicateError:
            department = await _find_child_department(parent.id, args.department_name)
            if department is None:
                raise
        else:
            department_created = True
    if int(getattr(department, "is_tenant_root", 0) or 0) == 1 or department.mounted_tenant_id is not None:
        raise BootstrapError(
            f"Department {department.id} ({department.name!r}) is already or was previously a tenant mount point",
            EXIT_CONFLICT,
        )

    try:
        tenant = await TenantMountService.mount_child(
            dept_id=department.id,
            tenant_code=tenant_code,
            tenant_name=args.tenant_name,
            operator=operator,
            shared_server_ids=tuple(args.shared_provider_ids),
        )
    except (TenantTreeMountConflictError, TenantTreeRootDeptMountError, TenantTreeNestingForbiddenError) as error:
        raise BootstrapError(f"Mounting tenant failed: {error}", EXIT_CONFLICT) from error
    mounted_department = await DepartmentDao.aget_by_id(department.id)
    if mounted_department is None:
        raise BootstrapError(f"Department {department.id} disappeared after mounting tenant", EXIT_CONFLICT)
    notes.append(
        "New tenant mounted; its builtin linsight skills are seeded on backend startup. "
        "Restart the backend once after this script."
    )
    return tenant, mounted_department, department_created, True


async def _ensure_plan_roles(tenant_id: int, role_names: list[str], operator) -> dict[str, dict]:
    from bisheng.role.domain.repositories.role_definition_repository import RoleDefinitionRepository
    from bisheng.role.domain.schemas.role_schema import RoleCreateRequest
    from bisheng.role.domain.services.role_service import RoleService

    role_actor = operator.model_copy(update={"tenant_id": tenant_id})
    rows: dict[str, dict] = {}
    for role_name in role_names:
        try:
            role = await RoleService.create_role_with_menu(
                RoleCreateRequest(
                    role_name=role_name,
                    role_type="tenant",
                    department_id=None,
                    menu_ids=list(PERSONAL_PLAN_MINIMAL_MENUS),
                ),
                role_actor,
            )
        except RoleNameDuplicateError:
            role = await RoleDao.aget_role_by_name(
                tenant_id=tenant_id,
                role_type="tenant",
                role_name=role_name,
                department_id=None,
            )
            if role is None:
                raise BootstrapError(
                    f"Role {role_name!r} already exists in tenant {tenant_id} but could not be loaded",
                    EXIT_CONFLICT,
                )
            menu_rows = await RoleDefinitionRepository.menu(role)
            existing_menus = {row.third_id for row in menu_rows}
            missing = [menu for menu in PERSONAL_PLAN_MINIMAL_MENUS if menu not in existing_menus]
            rows[role_name] = {"id": role.id, "action": "exists", "missing_menus": missing}
            continue
        rows[role_name] = {"id": role.id, "action": "created", "missing_menus": []}
    return rows


def _ensure_plan_groups(tenant_id: int, plan_names: list[str], actor_id: int) -> dict[str, dict]:
    """Ensure each plan has a same-name user group for GROUP policy subjects."""
    from bisheng.core.context.tenant import bypass_tenant_filter

    rows: dict[str, dict] = {}
    with get_sync_db_session() as session:
        with bypass_tenant_filter():
            existing = {
                group.group_name: group
                for group in session.exec(select(Group).where(Group.tenant_id == tenant_id)).all()
                if group.group_name in plan_names
            }
        for name in plan_names:
            group = existing.get(name)
            if group is not None:
                rows[name] = {"id": group.id, "action": "exists"}
                continue
            group = Group(group_name=name, tenant_id=tenant_id, create_user=actor_id, update_user=actor_id)
            try:
                with session.begin_nested():
                    session.add(group)
                    session.flush()
            except Exception as error:
                from sqlalchemy.exc import IntegrityError

                if not isinstance(error, IntegrityError):
                    raise
                with bypass_tenant_filter():
                    group = session.exec(
                        select(Group).where(Group.tenant_id == tenant_id, Group.group_name == name)
                    ).first()
                if group is None:
                    raise BootstrapError(f"Plan group {name!r} conflicted and could not be reloaded", EXIT_CONFLICT)
                rows[name] = {"id": group.id, "action": "exists"}
                continue
            rows[name] = {"id": group.id, "action": "created"}
        session.commit()
    return rows


def _ensure_credit_rules(group_rows: dict[str, dict], plan_credits: list[tuple[str, str]], actor_id: int) -> list[dict]:
    from bisheng.dsh.domain.repositories.unified_policy import UnifiedPolicyRepository
    from bisheng.dsh.domain.schemas.unified_policy import PolicySubject

    results = []
    with get_sync_db_session() as session:
        repository = UnifiedPolicyRepository(session)
        rules_by_subject = {(rule["subject_type"], rule["subject_id"]): rule for rule in repository.rules()}
        for plan_name, credits in plan_credits:
            group_id = group_rows[plan_name]["id"]
            current = rules_by_subject.get(("GROUP", group_id))
            action = "exists"
            if current is None:
                try:
                    saved = repository.save_rule(
                        PolicySubject(kind="GROUP", id=group_id),
                        actor_id,
                        CreditRuleInput(version=0, monthly_credits=credits),
                    )
                    session.commit()
                    current = saved
                    action = "created"
                except DshOperationConflictError:
                    session.rollback()
                    rules_by_subject = {(rule["subject_type"], rule["subject_id"]): rule for rule in repository.rules()}
                    current = rules_by_subject.get(("GROUP", group_id))
                    action = "exists"
            results.append(
                {
                    "group_name": plan_name,
                    "group_id": group_id,
                    "action": action,
                    "requested_credits": credits,
                    "monthly_credits": current["monthly_credits"] if current else None,
                    "enabled": bool(current["enabled"]) if current else False,
                }
            )
    return results


def _ensure_visibility_rows(
    group_rows: dict[str, dict],
    visible_models: list[tuple[int, tuple[str, ...] | None]],
    actor_id: int,
) -> list[dict]:
    from bisheng.dsh.domain.repositories.unified_policy import UnifiedPolicyRepository
    from bisheng.dsh.domain.schemas.unified_policy import ModelVisibilityInput, PolicySubject

    results = []
    with get_sync_db_session() as session:
        repository = UnifiedPolicyRepository(session)
        for model_id, plan_names in visible_models:
            current = repository.visibility(model_id)
            requested = "everyone" if plan_names is None else list(plan_names)
            action = "exists"
            if current["version"] == 0:
                value = ModelVisibilityInput(
                    version=0,
                    everyone=plan_names is None,
                    subjects=[PolicySubject(kind="GROUP", id=group_rows[name]["id"]) for name in (plan_names or ())],
                )
                try:
                    current = repository.save_visibility(model_id, actor_id, value)
                    session.commit()
                    action = "created"
                except DshOperationConflictError:
                    session.rollback()
                    current = repository.visibility(model_id)
                    action = "exists"
            results.append(
                {
                    "model_id": model_id,
                    "requested": requested,
                    "action": action,
                    "everyone": bool(current["everyone"]),
                    "subjects": current["subjects"],
                }
            )
    return results


def _price_state(value) -> str:
    if value is None:
        return "missing"
    from bisheng.llm.domain.pricing.schemas import ModelPricing

    try:
        ModelPricing.model_validate(value)
    except ValidationError:
        return "invalid"
    return "ok"


async def _visible_chat_models() -> list:
    from bisheng.core.context.tenant import bypass_tenant_filter, get_current_tenant_id
    from bisheng.llm.domain.models.llm_server import LLMDao, LLMModelType
    from bisheng.llm.domain.services.llm import LLMService

    leaf_id = get_current_tenant_id() or ROOT_TENANT_ID
    servers = await LLMService.acollect_visible_servers(leaf_id, strict=settings.openfga.enabled)
    server_ids = list({server.id for server in servers if server.id is not None})
    if not server_ids:
        return []
    with bypass_tenant_filter():
        models = await LLMDao.aget_model_by_server_ids(server_ids)
    return sorted(
        [model for model in models if model.online and (model.model_type or "").strip() == LLMModelType.LLM.value],
        key=lambda row: row.id,
    )


async def _collect_model_state(tenant_id: int, models: list) -> dict:
    from bisheng.dsh.domain.repositories.unified_policy import UnifiedPolicyRepository
    from bisheng.llm.domain.pricing.tenant_pricing import aread_effective_pricings

    prices = await aread_effective_pricings(models, tenant_id)
    visibility_versions: dict[int, int] = {}
    with get_sync_db_session() as session:
        repository = UnifiedPolicyRepository(session)
        for model in models:
            visibility_versions[model.id] = repository.visibility(model.id)["version"]

    rows = []
    missing_visibility = []
    missing_price = []
    for model in models:
        state = _price_state(prices.get(model.id))
        rows.append(
            {
                "model_id": model.id,
                "name": model.name,
                "model_name": model.model_name,
                "price": state,
            }
        )
        if visibility_versions.get(model.id, 0) == 0:
            missing_visibility.append({"model_id": model.id, "name": model.name})
        if state != "ok":
            missing_price.append({"model_id": model.id, "name": model.name, "reason": state})
    return {
        "models": rows,
        "model_visibility_missing": missing_visibility,
        "model_price_missing": missing_price,
    }


async def bootstrap(args, operator) -> dict:
    if not getattr(operator, "is_global_super", False):
        raise BootstrapError("An active Root global-super operator is required", EXIT_PRECONDITION)

    plan_roles = list(args.plan)
    role_names = [name for name, _credits in plan_roles]
    notes: list[str] = []
    tenant, department, department_created, mounted_now = await _ensure_tenant(args, operator, args.tenant_code, notes)
    if not settings.personal_account.enabled:
        notes.append("personal_account.enabled is false in the current config; set it to true and restart the backend.")

    with tenant_execution_scope(tenant.id):
        role_rows = await _ensure_plan_roles(tenant.id, role_names, operator)
        group_rows = _ensure_plan_groups(tenant.id, role_names, operator.user_id)
        credit_rows = _ensure_credit_rules(group_rows, plan_roles, operator.user_id)
        models_before = await _visible_chat_models()
        known_model_ids = {model.id for model in models_before}
        requested_visibility = [
            (model_id, scope_names) for model_id, scope_names in args.visible_model if model_id in known_model_ids
        ]
        unknown_requested_ids = [
            model_id for model_id, _scope_names in args.visible_model if model_id not in known_model_ids
        ]
        visibility_rows = _ensure_visibility_rows(group_rows, requested_visibility, operator.user_id)
        model_state = await _collect_model_state(tenant.id, await _visible_chat_models())

    from bisheng.user.domain.services.personal_account import backfill_personal_plan_group_memberships

    backfill_stats = await backfill_personal_plan_group_memberships(
        tenant.id, batch_size=500, apply=bool(getattr(args, "backfill_members", False))
    )
    if backfill_stats["planned"] > 0 and not backfill_stats["applied"]:
        notes.append(
            f"{backfill_stats['planned']} existing personal users need plan group membership reconciliation; "
            "re-run with --backfill-members to apply."
        )

    unconfigured = {
        "role_menu_missing": [
            {"role_name": name, "role_id": row["id"], "missing_menus": row["missing_menus"]}
            for name, row in role_rows.items()
            if row["missing_menus"]
        ],
        "credit_rule_disabled": [
            {"group_name": row["group_name"], "group_id": row["group_id"], "monthly_credits": row["monthly_credits"]}
            for row in credit_rows
            if not row["enabled"]
        ],
        "model_visibility_missing": model_state["model_visibility_missing"],
        "model_price_missing": model_state["model_price_missing"],
        "visible_model_not_in_tenant": unknown_requested_ids,
    }
    return {
        "tenant": {
            "id": tenant.id,
            "tenant_code": tenant.tenant_code,
            "tenant_name": tenant.tenant_name,
            "action": "created" if mounted_now else "exists",
        },
        "department": {
            "id": department.id,
            "dept_id": department.dept_id,
            "name": department.name,
            "parent_id": department.parent_id,
            "is_tenant_root": bool(department.is_tenant_root),
            "mounted_tenant_id": department.mounted_tenant_id,
            "action": "created" if department_created else ("mounted" if mounted_now else "exists"),
        },
        "roles": [
            {"role_name": name, "id": row["id"], "action": row["action"], "missing_menus": row["missing_menus"]}
            for name, row in role_rows.items()
        ],
        "groups": [{"group_name": name, "id": row["id"], "action": row["action"]} for name, row in group_rows.items()],
        "credits": credit_rows,
        "membership_backfill": backfill_stats,
        "visibility": visibility_rows,
        "models": model_state["models"],
        "unconfigured": unconfigured,
        "personal_account": {
            "enabled": True,
            "tenant_code": tenant.tenant_code,
            "default_department_code": department.dept_id,
            "default_plan_role_name": args.default_plan_role,
            "plan_role_names": role_names,
        },
        "notes": notes,
    }


async def run(args) -> dict:
    validate_switches()
    from scripts.repair_model_sharing import operator_identity, prepare_runtime

    set_current_tenant_id(ROOT_TENANT_ID)
    connection = None
    try:
        await initialize_app_context(config=settings, instance_role="script")
        connection = sync_get_database_connection()
        if settings.openfga.enabled:
            await prepare_runtime()
        else:
            from bisheng.resource_reference.composition import register as register_reference_composition

            register_reference_composition()
        from bisheng.tenant.application.tenant_creation import create_mounted_tenant_with_coverage
        from bisheng.tenant.domain.services.tenant_mount_service import TenantMountService

        TenantMountService.configure_creation(create_mounted_tenant_with_coverage)
        with management_tenant_scope(ROOT_TENANT_ID):
            try:
                operator = await operator_identity(args.operator_user_id)
            except ValueError as error:
                raise BootstrapError(str(error), EXIT_PRECONDITION) from error
        return await bootstrap(args, operator)
    finally:
        if connection is not None:
            try:
                connection.close_sync()
            except Exception:
                logger.exception("Failed to dispose the synchronous database engine")
        await close_app_context()


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    _validate_args(parser, args)
    logger.remove()
    try:
        report = asyncio.run(run(args))
    except BootstrapError as error:
        print(str(error), file=sys.stderr)
        return error.exit_code
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
