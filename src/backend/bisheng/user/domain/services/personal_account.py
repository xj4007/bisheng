"""Personal-account tenant resolution, plan-role menus and plan groups (二开)."""

import asyncio
from dataclasses import dataclass

from sqlmodel import select

from bisheng.common.errcode.role import PersonalPlanRoleRequiredError
from bisheng.common.errcode.user import PersonalAccountConfigError
from bisheng.common.services.config_service import settings
from bisheng.core.context.tenant import bypass_tenant_filter, tenant_execution_scope
from bisheng.core.database import get_async_db_session, get_sync_db_session
from bisheng.database.constants import AdminRole
from bisheng.database.models.department import Department
from bisheng.database.models.group import Group
from bisheng.database.models.role import Role
from bisheng.database.models.role_access import AccessType, RoleAccess, WebMenuResource
from bisheng.database.models.tenant import Tenant
from bisheng.database.models.user_group import UserGroup
from bisheng.dsh.domain.models.unified_policy import CreditRule, ModelVisibility
from bisheng.user.domain.models.user_role import UserRole


@dataclass(frozen=True)
class PersonalRegistrationContext:
    tenant_id: int
    department_id: int
    role_id: int
    group_id: int


# WEB_MENU keys every personal plan role must carry: without them a
# personal user lands on /workspace with an empty sidebar. LINSIGHT_TASK_MODE
# (灵思任务模式) is intentionally not required — opening it for a plan tier is a
# business decision, and the check is coverage-based so operators may grant it
# on top. Plan credit rules and model visibility live on the same-name GROUP
# (upstream F030 retired ROLE policy subjects); scripts/personal_account_bootstrap.py
# creates both the menu roles and the same-name plan groups.
PERSONAL_PLAN_MINIMAL_MENUS: tuple[str, ...] = (
    WebMenuResource.WORKSTATION.value,
    WebMenuResource.HOME.value,
    WebMenuResource.APPS.value,
    WebMenuResource.SUBSCRIPTION.value,
)


def personal_account_enabled() -> bool:
    return bool(settings.personal_account.enabled)


def personal_tenant_type(tenant_code: str | None) -> str:
    """Classify a tenant for the desktop identity display."""
    conf = settings.personal_account
    if conf.enabled and tenant_code and tenant_code == conf.tenant_code:
        return "personal"
    return "standard"


async def read_personal_plan_unconfigured(tenant_id: int) -> tuple[bool, bool]:
    """Return (quota_unconfigured, models_unconfigured) for a personal tenant.

    A personal tenant has no effective allowance until an enabled GROUP credit
    rule exists, and no visible models until a model visibility row exists.
    Other tenants and disabled switches are never reported as unconfigured.
    """
    if not settings.personal_account.enabled or not settings.credit_billing.enabled:
        return False, False

    def read() -> tuple[bool, bool]:
        with tenant_execution_scope(int(tenant_id)):
            with get_sync_db_session() as session:
                if not is_personal_tenant(int(tenant_id), session):
                    return False, False
                has_rule = session.exec(
                    select(CreditRule.id)
                    .where(
                        CreditRule.tenant_id == int(tenant_id),
                        CreditRule.subject_type == "GROUP",
                        CreditRule.enabled.is_(True),
                    )
                    .limit(1)
                ).first()
                has_visibility = session.exec(
                    select(ModelVisibility.id).where(ModelVisibility.tenant_id == int(tenant_id)).limit(1)
                ).first()
                return has_rule is None, has_visibility is None

    return await asyncio.to_thread(read)


def resolve_personal_tenant_id(session) -> int | None:
    """Return the configured active personal tenant id, or None when disabled."""
    if not personal_account_enabled():
        return None
    code = settings.personal_account.tenant_code
    with bypass_tenant_filter():
        row = session.exec(select(Tenant.id).where(Tenant.tenant_code == code, Tenant.status == "active")).first()
    return int(row) if row is not None else None


def is_personal_tenant(tenant_id: int, session) -> bool:
    return resolve_personal_tenant_id(session) == int(tenant_id)


async def aresolve_personal_tenant_id(session) -> int | None:
    """Async-session variant of resolve_personal_tenant_id."""
    if not personal_account_enabled():
        return None
    code = settings.personal_account.tenant_code
    with bypass_tenant_filter():
        row = (
            await session.exec(select(Tenant.id).where(Tenant.tenant_code == code, Tenant.status == "active"))
        ).first()
    return int(row) if row is not None else None


async def ais_personal_tenant(tenant_id: int, session) -> bool:
    return await aresolve_personal_tenant_id(session) == int(tenant_id)


async def is_personal_tenant_async(tenant_id: int) -> bool:
    if not personal_account_enabled():
        return False

    def read() -> bool:
        with get_sync_db_session() as session:
            return is_personal_tenant(tenant_id, session)

    return await asyncio.to_thread(read)


async def resolve_personal_registration() -> PersonalRegistrationContext | None:
    """Validate every configured personal-account fact before creating a user.

    Returns None when the feature is off, or while the platform still has no
    user 1 (the bootstrap super admin keeps the registration tenant). Any
    missing or contradictory fact raises PersonalAccountConfigError with the
    missing item named, so the registration path never falls back to the
    default tenant.
    """
    conf = settings.personal_account
    if not conf.enabled:
        return None
    if await is_first_registration():
        # The bootstrap super admin (user 1) is created before any personal
        # configuration can be trusted; it stays in the registration tenant.
        return None
    if not settings.multi_tenant.enabled:
        raise PersonalAccountConfigError(msg="personal_account.enabled requires multi_tenant.enabled")
    if not settings.credit_billing.enabled:
        raise PersonalAccountConfigError(msg="personal_account.enabled requires credit_billing.enabled")
    default_tenant_code = (settings.multi_tenant.default_tenant_code or "default").strip() or "default"
    if conf.tenant_code == default_tenant_code:
        raise PersonalAccountConfigError(
            msg=f"personal_account.tenant_code must not equal the registration tenant {default_tenant_code!r}"
        )
    if conf.default_plan_role_name not in conf.plan_role_names:
        raise PersonalAccountConfigError(
            msg=f"personal_account.default_plan_role_name {conf.default_plan_role_name!r} is not in plan_role_names"
        )
    async with get_async_db_session() as session:
        with bypass_tenant_filter():
            tenant = (await session.exec(select(Tenant).where(Tenant.tenant_code == conf.tenant_code))).first()
            if tenant is None or tenant.status != "active":
                raise PersonalAccountConfigError(
                    msg=f"personal account tenant {conf.tenant_code!r} was not found or is not active"
                )
            # The personal tenant must be a mounted child tenant: its root
            # department lives in the Root tenant tree and points back through
            # mounted_tenant_id. A standalone tenant's root department is never
            # a leaf-tenant anchor, so login-time sync would relocate every
            # personal user back to the registration tenant.
            department = (
                await session.exec(
                    select(Department).where(
                        Department.dept_id == conf.default_department_code,
                        Department.is_tenant_root == 1,
                        Department.mounted_tenant_id == tenant.id,
                        Department.parent_id.is_not(None),
                        Department.status == "active",
                        Department.is_deleted == 0,
                    )
                )
            ).first()
            if department is None:
                raise PersonalAccountConfigError(
                    msg=(
                        f"personal account department {conf.default_department_code!r} is not the active mounted "
                        f"root department of tenant {conf.tenant_code!r}"
                    )
                )
            role = (
                await session.exec(
                    select(Role).where(
                        Role.tenant_id == tenant.id,
                        Role.role_type == "tenant",
                        Role.role_name == conf.default_plan_role_name,
                        Role.department_id.is_(None),
                    )
                )
            ).first()
            if role is None:
                raise PersonalAccountConfigError(
                    msg=f"personal plan role {conf.default_plan_role_name!r} was not found in tenant {conf.tenant_code!r}"
                )
            granted_menus = set(
                (
                    await session.exec(
                        select(RoleAccess.third_id).where(
                            RoleAccess.role_id == role.id,
                            RoleAccess.type == AccessType.WEB_MENU.value,
                        )
                    )
                ).all()
            )
            missing_menus = [menu for menu in PERSONAL_PLAN_MINIMAL_MENUS if menu not in granted_menus]
            if missing_menus:
                raise PersonalAccountConfigError(
                    msg=(
                        f"personal plan role {conf.default_plan_role_name!r} is missing required menu permissions: "
                        f"{', '.join(missing_menus)}"
                    )
                )
            group = (
                await session.exec(
                    select(Group).where(Group.tenant_id == tenant.id, Group.group_name == role.role_name)
                )
            ).first()
            if group is None:
                raise PersonalAccountConfigError(
                    msg=(
                        f"personal plan group {role.role_name!r} was not found in tenant {conf.tenant_code!r}; "
                        "run scripts/personal_account_bootstrap.py to create plan groups"
                    )
                )
            rule = (
                await session.exec(
                    select(CreditRule).where(
                        CreditRule.tenant_id == tenant.id,
                        CreditRule.subject_type == "GROUP",
                        CreditRule.subject_id == group.id,
                        CreditRule.enabled.is_(True),
                    )
                )
            ).first()
            if rule is None:
                raise PersonalAccountConfigError(
                    msg=f"personal plan group {group.group_name!r} has no enabled monthly credit rule"
                )
    return PersonalRegistrationContext(int(tenant.id), int(department.id), int(role.id), int(group.id))


async def is_first_registration() -> bool:
    """True while the platform has no user 1 yet (the bootstrap super admin)."""
    from bisheng.user.domain.models.user import User

    async with get_async_db_session() as session:
        with bypass_tenant_filter():
            row = (await session.exec(select(User.user_id).where(User.user_id == 1))).first()
    return row is None


async def enforce_personal_plan_role(
    session,
    home_tenant_id: int,
    locked_definitions,
    final_role_ids: set[int],
) -> None:
    """Require exactly one configured plan role on personal-tenant bindings."""
    if AdminRole in final_role_ids or not await ais_personal_tenant(home_tenant_id, session):
        return
    role_names = {
        int(role.id): role.role_name
        for role in locked_definitions
        if role.role_type == "tenant" and int(role.tenant_id) == int(home_tenant_id) and role.department_id is None
    }
    missing = set(final_role_ids) - {int(role.id) for role in locked_definitions}
    if missing:
        with bypass_tenant_filter():
            rows = (
                await session.exec(
                    select(Role.id, Role.role_name, Role.role_type, Role.tenant_id, Role.department_id).where(
                        Role.id.in_(missing)
                    )
                )
            ).all()
        for role_id, role_name, role_type, tenant_id, department_id in rows:
            if role_type == "tenant" and int(tenant_id) == int(home_tenant_id) and department_id is None:
                role_names[int(role_id)] = role_name
    plan_names = set(settings.personal_account.plan_role_names)
    selected = sorted(name for role_id, name in role_names.items() if role_id in final_role_ids and name in plan_names)
    if len(selected) != 1:
        found = ", ".join(selected) if selected else "none"
        raise PersonalPlanRoleRequiredError(
            msg=f"Personal accounts must have exactly one personal plan role (found {len(selected)}: {found})"
        )


async def sync_personal_plan_group_membership(
    session, user_id: int, home_tenant_id: int, final_role_ids: set[int]
) -> None:
    """Keep exactly one non-admin UserGroup row in the selected plan's same-name group.

    Runs inside the caller's role-binding transaction so role and group changes
    commit or roll back together. Non-plan groups are never touched.
    """
    if AdminRole in final_role_ids or not final_role_ids:
        return
    if not await ais_personal_tenant(home_tenant_id, session):
        return
    conf = settings.personal_account
    with bypass_tenant_filter():
        roles = (
            await session.exec(
                select(Role).where(
                    Role.id.in_(final_role_ids),
                    Role.tenant_id == home_tenant_id,
                    Role.role_type == "tenant",
                    Role.department_id.is_(None),
                    Role.role_name.in_(conf.plan_role_names),
                )
            )
        ).all()
        plan_names = sorted({role.role_name for role in roles})
        if len(plan_names) != 1:
            # enforce_personal_plan_role owns the uniqueness error message.
            return
        target_name = plan_names[0]
        groups = (
            await session.exec(
                select(Group).where(Group.tenant_id == home_tenant_id, Group.group_name.in_(conf.plan_role_names))
            )
        ).all()
        target_group = next((group for group in groups if group.group_name == target_name), None)
        if target_group is None:
            raise PersonalAccountConfigError(
                msg=(
                    f"personal plan group {target_name!r} was not found in tenant {home_tenant_id}; "
                    "run scripts/personal_account_bootstrap.py to create plan groups"
                )
            )
        group_ids = [int(group.id) for group in groups]
        memberships = (
            await session.exec(
                select(UserGroup).where(
                    UserGroup.user_id == user_id,
                    UserGroup.group_id.in_(group_ids),
                )
            )
        ).all()
        target_id = int(target_group.id)
        has_valid_membership = False
        for row in memberships:
            if int(row.group_id) == target_id and not row.is_group_admin and row.tenant_id == home_tenant_id:
                has_valid_membership = True
            else:
                await session.delete(row)
        if not has_valid_membership:
            session.add(
                UserGroup(
                    user_id=user_id,
                    group_id=target_id,
                    is_group_admin=False,
                    tenant_id=int(home_tenant_id),
                )
            )


async def backfill_personal_plan_group_memberships(
    tenant_id: int, *, batch_size: int = 500, apply: bool = False
) -> dict:
    """Reconcile existing personal users' plan GROUP memberships in batches (二开).

    Dry run (apply=False) only counts; apply=True commits one page per transaction.
    Per page cost is 3 fixed queries (page user_ids, their roles, their plan-group
    rows), so SQL call count scales as O(users / batch_size), never O(users).
    """
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    stats = {"applied": apply, "scanned": 0, "planned": 0, "changed": 0}
    conf = settings.personal_account
    if not settings.personal_account.enabled or not conf.plan_role_names:
        return stats
    plan_names = sorted(set(conf.plan_role_names))
    with tenant_execution_scope(int(tenant_id)):
        async with get_async_db_session() as session:
            roles = (
                await session.exec(
                    select(Role.id, Role.role_name).where(
                        Role.tenant_id == tenant_id,
                        Role.role_type == "tenant",
                        Role.department_id.is_(None),
                        Role.role_name.in_(plan_names),
                    )
                )
            ).all()
            plan_name_by_role_id = {int(role_id): name for role_id, name in roles if role_id is not None}
            groups = (
                await session.exec(select(Group).where(Group.tenant_id == tenant_id, Group.group_name.in_(plan_names)))
            ).all()
            group_by_name = {g.group_name: g for g in groups if g.id is not None}
            group_ids = sorted({int(g.id) for g in group_by_name.values()})
            if not group_ids:
                return stats

            cursor = 0
            while True:
                page_ids = [
                    int(uid)
                    for uid in (
                        await session.exec(
                            select(UserRole.user_id)
                            .where(UserRole.tenant_id == tenant_id, UserRole.user_id > cursor)
                            .distinct()
                            .order_by(UserRole.user_id)
                            .limit(batch_size)
                        )
                    ).all()
                    if uid is not None
                ]
                if not page_ids:
                    break
                cursor = page_ids[-1]
                role_rows = (
                    await session.exec(
                        select(UserRole.user_id, UserRole.role_id).where(
                            UserRole.tenant_id == tenant_id, UserRole.user_id.in_(page_ids)
                        )
                    )
                ).all()
                memberships = (
                    await session.exec(
                        select(UserGroup).where(
                            UserGroup.tenant_id == tenant_id,
                            UserGroup.user_id.in_(page_ids),
                            UserGroup.group_id.in_(group_ids),
                        )
                    )
                ).all()
                role_ids_by_user: dict[int, set[int]] = {uid: set() for uid in page_ids}
                for uid, rid in role_rows:
                    if uid is not None and rid is not None:
                        role_ids_by_user[int(uid)].add(int(rid))
                rows_by_user: dict[int, list[UserGroup]] = {uid: [] for uid in page_ids}
                for row in memberships:
                    uid = int(row.user_id)
                    if uid in rows_by_user:
                        rows_by_user[uid].append(row)

                batch_changed = 0
                for uid in page_ids:
                    rids = role_ids_by_user[uid]
                    if AdminRole in rids:
                        continue
                    stats["scanned"] += 1
                    target_names = {plan_name_by_role_id[rid] for rid in rids if rid in plan_name_by_role_id}
                    if len(target_names) != 1:
                        continue
                    target_group = group_by_name.get(next(iter(target_names)))
                    if target_group is None or target_group.id is None:
                        continue
                    target_id = int(target_group.id)
                    has_valid = False
                    has_stale = False
                    for row in rows_by_user[uid]:
                        if int(row.group_id) == target_id and not row.is_group_admin and row.tenant_id == tenant_id:
                            has_valid = True
                        else:
                            has_stale = True
                    if not (has_stale or not has_valid):
                        continue
                    stats["planned"] += 1
                    if apply:
                        batch_changed += 1
                        for row in rows_by_user[uid]:
                            if int(row.group_id) != target_id or row.is_group_admin or row.tenant_id != tenant_id:
                                await session.delete(row)
                        if not has_valid:
                            session.add(
                                UserGroup(
                                    user_id=uid,
                                    group_id=target_id,
                                    is_group_admin=False,
                                    tenant_id=int(tenant_id),
                                )
                            )
                if apply:
                    stats["changed"] += batch_changed
                    await session.commit()
    return stats
