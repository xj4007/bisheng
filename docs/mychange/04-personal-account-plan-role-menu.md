# 04 · 个人账号套餐角色最小菜单集（服务端 bisheng）

> - 仓库：`bisheng`（服务端）
> - 分支：`feat/personal-account-pr-c-plan-role-menu` → `sanyun-main`
> - 上游基线：`sanyun-main` @ `699dd8ebf`
> - 记录时间：2026-12-16
> - 范围：PR-C（套餐角色 WEB_MENU 最小集校验），不含桌面端、注册页、初始化脚本

## 0. 一句话原则

**个人套餐角色必须至少被授予工作台首页所需的最小 WEB_MENU 集合；注册时只校验、不改运营已配权限，缺失就直接失败并点名缺哪些菜单。**

## 1. 最小菜单集与判定依据

`src/backend/bisheng/user/domain/services/personal_account.py` 新增公开常量：

```python
PERSONAL_PLAN_MINIMAL_MENUS: tuple[str, ...] = (
    WebMenuResource.WORKSTATION.value,   # workstation
    WebMenuResource.HOME.value,          # home
    WebMenuResource.APPS.value,          # apps
    WebMenuResource.SUBSCRIPTION.value,  # subscription
)
```

对应计划 §3.1：

| 菜单项 | 是否必需 | 依据 |
|---|---|---|
| `workstation` | 必需 | 个人用户默认进入 `/workspace`（工作台），`_ROLE_UI_WORKBENCH_CHILDREN` / `_WEB_MENU_WORKBENCH_ALL` 需要它。 |
| `home` | 必需 | 会话/首页入口；`/c` 路由由 `MenuApprovalPluginGate pluginId="home"` 门禁，缺它工作台无法正常聊天。 |
| `apps` | 必需 | 「应用」入口，计划 §3.1 明确列入最小集。 |
| `subscription` | 必需 | 「订阅」入口，计划 §3.1 明确列入最小集。 |
| `linsight_task_mode` | **非必需** | 计划 §3.1 仅把它列为待定项。代码中它同时门禁 `/linsight`（深度研究）与前端的任务模式（`ChatView.tsx` 的 `canUseTaskMode`），`workstation/domain/services/run_send.py` 的 `task_mode=true` 也要该菜单。是否向个人套餐开放灵思属于业务决策，仓库与计划中都没有“免费版开放灵思”的结论，因此不放进必需集。 |

- `PERSONAL_PLAN_MINIMAL_MENUS` 只表述“必须覆盖”，**不禁止额外授权**：校验取 `RoleAccess` 中 `type=WEB_MENU(99)` 的 `third_id` 集合做覆盖判断。运营给套餐角色额外授予 `linsight_task_mode`、`model` 等菜单时仍通过（测试 `test_plan_role_with_extra_menu_permissions_succeeds` 锁定该行为）。
- 测试环境（2026-12-15 快照）`personal-free/pro/ultra` 已有 9 条 WEB_MENU，包含本最小集，升级后注册校验可通过；缺菜单的是**未按套餐预置菜单的部署**，它们会在注册时明确失败而不是产生空侧边栏的个人用户。
- PR-E 的引导脚本应以 `PERSONAL_PLAN_MINIMAL_MENUS` 作为 `menu_ids` 传入 `RoleService.create_role_with_menu`（方案 (a)：seed 写 `RoleAccess`）；本 PR 只做校验（方案 (b)），**不静默补写或修改运营已配的角色权限**。

## 2. 改了什么（按层）

### 2.1 领域服务

| 文件 | 改动 |
|---|---|
| `src/backend/bisheng/user/domain/services/personal_account.py` | 新增 `PERSONAL_PLAN_MINIMAL_MENUS` 常量与判定依据注释；`resolve_personal_registration()` 在查到 `Role` 之后、检查 `CreditRule` 之前，查询该角色 `RoleAccess(type=WEB_MENU)` 的 `third_id` 集合；缺少任一必需项时抛 `PersonalAccountConfigError(10641)`，`msg` 形如 `personal plan role 'personal-free' is missing required menu permissions: apps, subscription`（按常量顺序点名）。 |

没有新增表、没有 Alembic 迁移、没有新配置项，也不改 `RoleService` / `RoleDefinitionRepository` 的写路径。

### 2.2 测试

| 文件 | 覆盖 |
|---|---|
| `src/backend/test/user/test_personal_account_registration.py` | `personal_db` fixture 补建 `RoleAccess` 表；`seed_personal_account` 新增 `role_menus` 参数（默认写入 `("workstation", "home", "apps", "subscription")`，`tenant_id=5`）；新增 3 例：角色无菜单→注册失败并点名全部 4 项；部分缺菜单→点名缺失的 `apps`；最小集+额外菜单→仍成功返回 `PersonalRegistrationContext(5, 10, 20)`。既有 `test_resolves_configured_personal_account` 继续覆盖“有最小集→成功”。 |

## 3. 为什么

- 计划 §3 现状：套餐角色由运营手工创建，`RoleAccess` 可以为空；个人用户注册成功后进入 `/workspace` 会看到空侧边栏，且每日默认入口等逻辑失效。这是配置错误，应在注册前 fail-closed。
- 选 (a)+(b)：seed 侧由 PR-E 明确写入 `menu_ids`（一个入口，运营可见、可审计）；运行期只校验，不自动补权限——静默修改运营配置会掩盖漏配、并在不同环境产生不可预期的权限差异。
- 把 `linsight_task_mode` 排除在必需集外，避免在没有任何业务授权的情况下把灵思能力带给所有个人套餐。

## 4. 上游耦合点与冲突处理

| 上游文件 | 耦合点 | 冲突时处理 |
|---|---|---|
| `bisheng/database/models/role_access.py` | `RoleAccess` 字段（`role_id`、`third_id`、`type`、`tenant_id`）与 `WebMenuResource`、`AccessType.WEB_MENU` 枚举 | 查询只依赖 `role_id` + `type` + `third_id`；上游改表结构或菜单枚举时同步修改常量与查询条件 |
| `bisheng/user/domain/services/personal_account.py` | `resolve_personal_registration()` 校验顺序 | 菜单校验放在角色存在之后、`CreditRule` 之前；上游新增校验步骤时保持此顺序，错误仍用 `PersonalAccountConfigError(10641)` |
| `bisheng/role/domain/repositories/role_definition_repository.py` | `replace_menu` 是 `RoleAccess` 的写入口 | 本 PR 不修改写路径；上游若调整 `RoleAccess.tenant_id` 过滤/写入语义，重新核对 `replace_menu` 写入的行仍可被本查询按 `role_id`+`type` 命中 |

合并上游（`sanyun-main` ← `main`）时：按上游语义逐 hunk 解冲突；确认 `PERSONAL_PLAN_MINIMAL_MENUS` 常量与 `resolve_personal_registration()` 中的 `RoleAccess` 校验仍在；若上游新增 `WebMenuResource` 必需菜单或调整路由门禁，复核最小集并同步测试。

## 5. 合并后的验证

在 `src/backend/` 下：

```bash
uv run pytest test/user/test_personal_account_registration.py test/user/test_personal_plan_roles.py test/dsh/test_personal_plan_policy.py
uv run ruff check bisheng/user/domain/services/personal_account.py test/user/test_personal_account_registration.py
git diff --check
```

本次验证结果（Windows，worktree `worktrees\bisheng-pr-c` 内 `.venv` 为 CPython 3.11.15，`uv sync --frozen --python 3.11`；按简报在仓库外 `tmp\win-pytest-shim\sitecustomize.py` 绕过 Windows 缺失的 `os.O_NONBLOCK`/Unix 模块）：

- 改动树：`25 passed`（`test/user/test_personal_account_registration.py` 18、`test/user/test_personal_plan_roles.py` 3、`test/dsh/test_personal_plan_policy.py` 4）。
- 改动前基线（`bisheng` 主树 @ `699dd8ebf`，同一选择与同一 venv/python）：`22 passed`（15 / 3 / 4）。
- 差值：新增 3 项测试全部通过，**0 新增失败、0 消失失败**。
- `ruff format` 两文件无改动；`ruff check` 在项目配置下通过；`git diff --check` 通过。

## 6. 已知限制

- 只校验必需菜单是否被授予；不检查菜单权限是否绑定到正确的租户（`RoleAccess.tenant_id`），也不清理多余菜单。上游 `RoleAccessDao.get_role_access` 本来只按 `role_id`+`type` 读取，与本次校验口径一致。
- 不自动为已有套餐角色补菜单。升级到本 PR 后，若某部署的套餐角色未按 §3.1 授权，该部署的个人注册会报 10641，需运营先授权菜单或运行 PR-E 的引导脚本。
- `linsight_task_mode` 不在必需集内，个人用户默认没有灵思入口；如需开放，由运营给套餐角色额外授权，本 PR 的校验不会拦截。
- 不覆盖管理员角色、非个人租户角色；`personal_account.enabled=false` 时 `resolve_personal_registration()` 不会被调用，原有注册行为不变。
- 未在真实 MySQL/测试环境上执行注册端到端验证（本机无后端/DB），只做单元测试与代码核查；PR-E 引导脚本与测试环境角色菜单的实际对齐由 PR-E 及部署验证覆盖。
