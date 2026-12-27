# 11 · 个人账号套餐适配上游 F030：菜单角色 + 同名套餐用户组（服务端 bisheng）

> - 仓库：`bisheng`（服务端）
> - 背景：合并上游 `main`（`300c54d83`，`Feat/3.2.0 alpha2 (#3011)`，包含 F030 `451d4e731`）到 `sanyun-main`
> - 关联前序文档：`02-personal-plan-roles.md`、`04-personal-account-plan-role-menu.md`、`05-personal-account-bootstrap.md`、`07-personal-account-unconfigured-hint.md`

## 改了什么

上游 F030（`451d4e731 feat(credits): move credit settings to the model menu and allocate by user group`）把积分分配从角色迁到用户组，`bisheng/dsh/domain/schemas/unified_policy.py` 的 `PolicySubject.kind` 收紧为 `Literal["DEPARTMENT", "GROUP", "USER"]`（注释明确：`ROLE` 已退役，历史 `ROLE` 行留在库里但不再读取；`_validate_subject` 也不再接受 `ROLE`）。

二开原有「个人套餐角色」直接给 `ROLE` 主体配月度积分与模型可见性的方式在新上游下既无法通过仓储校验写入，也不再被策略读取。本次按 **方案 A（保留套餐角色 + 增加同名套餐用户组）** 适配，对外配置键保持不变：

- **菜单权限与「恰好一个套餐角色」约束仍挂在同名 `Role`** 上（保留 `PERSONAL_PLAN_MINIMAL_MENUS` 与 `enforce_personal_plan_role`）。
- **月度积分规则与模型可见性改挂在同名 `Group`**（`group_name == role.role_name`，同一 `tenant_id` 下），额度与可见性策略主体均为 `GROUP`。
- **用户组归属跟随套餐角色**：个人用户加入其套餐对应的同名 `Group`（普通非管理员成员，策略读取只看非 `is_group_admin` 成员），非套餐组不受影响。

按层列出文件：

- 后端服务与仓储
  - `src/backend/bisheng/user/domain/services/personal_account.py`
    - `PersonalRegistrationContext` 增加 `group_id: int`。
    - `resolve_personal_registration`：在原套餐角色/最小菜单校验之上，校验同 `tenant_id` 下同名 `Group` 存在、且该 `GROUP` 主体有启用中的 `CreditRule`，缺失抛 `PersonalAccountConfigError`（不回退默认租户）。文档字符串补充套餐规则/模型可见性位于同名 `GROUP`。
    - `read_personal_plan_unconfigured`：「额度未配置」改为检查当前租户是否存在 `subject_type == "GROUP"` 且 `enabled` 的 `CreditRule`。
    - 新增 `sync_personal_plan_group_membership(session, user_id, home_tenant_id, final_role_ids)`：在个人租户内将用户在套餐组中的成员关系收敛为「目标套餐组的唯一非 admin `UserGroup` 行」（显式写 `tenant_id = home_tenant_id`，删除其余套餐组或 admin 行；非套餐组不动；`AdminRole` 或无角色时跳过）。
    - 新增 `backfill_personal_plan_group_memberships(tenant_id, batch_size=500, apply=False)`：按 `user_id` 游标分页扫描个人租户成员，跳过 `AdminRole` 与套餐角色数不为 1 的用户，对齐同名套餐组成员关系；每页固定 3 次查询，默认 `apply=False` 只统计计划变更数（`planned`）不落库，`apply=True` 才写入并提交（累计 `changed`）。
  - `src/backend/bisheng/user/domain/repositories/policy_binding_repository.py`
    - 角色绑定写入事务内调用 `enforce_personal_plan_role` 后紧接着调用 `sync_personal_plan_group_membership`，套餐角色与套餐组成员关系在同一事务提交或回滚（所有角色变更的统一收口处）。
  - `src/backend/bisheng/user/domain/services/user.py`
    - 个人注册 `AccountIdentityService.acreate_local(..., group_ids=[personal_registration.group_id])`：新用户注册时即写入套餐组 `UserGroup`（`user.py` 已在调用前设置 `set_current_tenant_id(assigned_tenant_id)`，`before_flush` 自动填充 `tenant_id`）。
  - `src/backend/bisheng/core/config/personal_account.py`
    - 仅更新 docstring 说明（配置项名称、默认值、YAML 解析完全不变）。
- 运维脚本
  - `src/backend/scripts/personal_account_bootstrap.py`
    - 直接复用 `personal_account.PERSONAL_PLAN_MINIMAL_MENUS`（删除重复常量）。
    - 新增 `_ensure_plan_groups`：在个人租户内幂等创建缺失的同名套餐 `Group`（保留既有 `Group` 的 id 与属性）。
    - `_ensure_credit_rules`、`_ensure_visibility_rows` 改用 `PolicySubject(kind="GROUP", ...)` 与 `subject_type == "GROUP"`。
    - 新增 `--backfill-members` 开关：默认 dry-run（只统计 `membership_backfill.planned` 并在 `notes` 中提示），显式传入 `--backfill-members` 时才调用 `backfill_personal_plan_group_memberships(..., apply=True)` 补齐存量成员。
    - JSON 报告新增 `groups` 与 `membership_backfill` 字段，`unconfigured` 结构保持兼容。
- 测试
  - `src/backend/test/user/test_personal_account_registration.py`：断言默认套餐上下文含 `group_id=30`、同名套餐组缺失/无启用 `GROUP` 额度规则时报 `PersonalAccountConfigError`、注册调用 `acreate_local` 携带 `group_ids=[30]`。
  - `src/backend/test/user/test_personal_plan_roles.py`：新增套餐角色切换同步组成员（`personal-free` → `personal-pro` 切换 `UserGroup`、保留非套餐组、去除 admin 套餐组行）与存量 backfill dry-run/apply 用例（SQLite 下 `user_group` 用 `test.fixtures.table_definitions.TABLE_USERGROUP` 原生 DDL 建表，避开复合主键 autoincrement 限制）。
  - `src/backend/test/user/test_personal_account_bootstrap_script.py`：适配同名 `Group` 幂等创建、`GROUP` 额度/可见性写入与 `--backfill-members` dry-run / apply 行为。
  - `src/backend/test/dsh/test_personal_plan_policy.py`：适配 `GROUP` 主体策略校验与 SQLite 建表。

## 为什么

- 上游 F030 之后只有 `DEPARTMENT`、`GROUP`、`USER` 三种主体参与额度与模型可见性判定，且 `UnifiedPolicyRepository` 拒绝写入 `ROLE` 主体。
- 二开「一个用户只能选一个套餐」的约束、套餐最小菜单集（`workstation`/`home`/`apps`/`subscription`）都属于角色能力，上游并没有用 `Group` 替代菜单授权；直接删掉套餐 `Role` 会破坏菜单与 PR-C/PR-E 契约。
- 因此采用「`Role` 管菜单与套餐唯一性，`Group` 管积分与模型可见性，同名绑定、成员随角色同步」的增量兼容方案，不改上游 `UnifiedPolicyRepository` 与 `PolicySubject` 语义（遵循工作区「上游兼容优先」规则）。

## 与上游的耦合点及冲突处理

- `bisheng/dsh/domain/schemas/unified_policy.py`（`PolicySubject.kind`、`ModelVisibilityInput`）：只读引用 `kind="GROUP"`，不修改上游模型。若上游以后新增 `ROLE` 之外的套餐主体或再次调整主体类型，只需调整 `personal_account.py` 与 bootstrap 中的主体映射。
- `bisheng/dsh/domain/repositories/unified_policy.py`：
  - `save_rule` / `save_visibility` 通过 `_validate_subject` 校验 `GROUP` 在本租户存在；bootstrap 在 `tenant_execution_scope(tenant.id)` 内调用，满足 `strict_tenant_filter()`。
  - 策略生效计算 `_group_ids(user_id)` 只统计普通成员（非 `is_group_admin`），所以同步逻辑强制 `is_group_admin=False` 并清理误设为组管理员的套餐组行。
- `bisheng/user/domain/repositories/policy_binding_repository.py`：上游若重构角色绑定事务，需保证 `enforce_personal_plan_role` 与 `sync_personal_plan_group_membership` 仍在同一事务内、在所有角色写入完成后调用。
- `bisheng/database/models/group.py`（`UniqueConstraint('tenant_id', 'group_name')`）与 `bisheng/database/models/user_group.py`（`tenant_id` 有 `before_flush` 自动填充）：同名 `Group` 在同一租户内唯一；显式创建 `UserGroup` 的地方均显式写 `tenant_id`。

## 合并后的验证

在 `src/backend/` 下运行（Windows 本地无 `fcntl`/`os.lchown`/`os.O_NONBLOCK` 原生实现时，测试 runner 需先做对应 shim，并设置临时 `BS_SECRET_KEYS_FILE` 与 `config`）：

```bash
uv run pytest \
  test/user/test_personal_account_registration.py \
  test/user/test_personal_plan_roles.py \
  test/user/test_personal_account_bootstrap_script.py \
  test/dsh/test_personal_plan_policy.py \
  test/dsh/test_subject_policy.py \
  test/department/test_management_directory_scope.py \
  test/role/test_effective_roles.py \
  test/user/test_account_login_rules.py -q
# 已实测：85 passed

uv run ruff check --ignore RUF001,RUF002,RUF003 \
  bisheng/user/domain/services/personal_account.py \
  bisheng/user/domain/repositories/policy_binding_repository.py \
  bisheng/core/config/personal_account.py \
  scripts/personal_account_bootstrap.py
# 已实测：All checks passed
```

存量环境升级操作顺序（人工运维步骤，不在启动时自动执行）：

1. 先运行 `python scripts/personal_account_bootstrap.py --operator-user-id ... --tenant-name ... --parent-department-id ... --department-name ... --plan ... --visible-model ...`（不加 `--backfill-members`），创建缺失的同名套餐 `Group`、`GROUP` 积分与可见性，并查看 `membership_backfill.planned` 预检数量。
2. 确认预检结果无误后，追加 `--backfill-members` 重跑同一命令，为存量个人用户补齐套餐组成员关系（幂等，可重复执行）。

## 已知限制

- 组成员同步挂钩在 `PolicyBindingRepository` 角色绑定事务与注册链路上；若管理员在用户组管理页直接手工改套餐组成员而不改套餐角色，系统不会立即回写角色，但下一次套餐角色变更会按角色纠正回来。套餐组成员请尽量通过套餐角色调整。
- 历史遗留的 `ROLE` 主体 `CreditRule` / `ModelVisibility` 行上游 F030 已不再读取，脚本不主动删除这些历史行（只新增/保留 `GROUP` 行）。
- 若存量用户套餐角色数不为 1，backfill 会跳过并在计数中体现（只处理恰好一个套餐角色的普通用户）。
- 未在真实 MySQL/DM8 + Redis 环境执行过 `--backfill-members` 实写；本地验证为 SQLite 单测（Windows 本机无 `fcntl`/`lchown` 原生支持，涉及 `local_uid_pool` 的上游测试文件在 Windows 有平台导入限制）。
