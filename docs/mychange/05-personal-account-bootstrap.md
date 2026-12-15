# 05 · 个人账号幂等初始化脚本与运营清单（服务端 bisheng）

> - 仓库：`bisheng`（服务端）
> - 分支：`feat/personal-account-pr-e-bootstrap` → `sanyun-main`
> - 上游基线：`sanyun-main` @ `699dd8ebf`
> - 记录时间：2026-12-16
> - 范围：PR-E（个人账号初始化脚本与运营清单），不含支付、订单、钱包，也不导入工作台市场数据

## 0. 一句话原则

**个人账号复用现有租户/部门/角色/积分/模型可见性，脚本只做幂等补齐与打印配置片段，不静默修改运营已配权限，也不猜价格。**

## 1. 改了什么（按层）

| 文件 | 改动 |
|---|---|
| `src/backend/scripts/personal_account_bootstrap.py`（新） | 幂等初始化脚本：租户（挂载子租户 + 挂载根部门）→ 三档套餐角色（最小桌面菜单）→ 角色月额度 → 指定模型可见性；输出实际 ID、`personal_account` 配置片段和未配置项清单 |
| `src/backend/scripts/personal_account_bootstrap.sh`（新） | shell wrapper：从 `src/backend/` 运行，固定 `PYTHONPATH="./"`，沿用服务 `config` 环境变量，自动探测 `.venv/bin/python`/`python`/`python3`，原样转发参数 |
| `src/backend/test/user/test_personal_account_bootstrap_script.py`（新） | 无数据库单测：参数解析与校验、开关前置、价格状态、角色幂等（已有角色保留并报告缺失菜单，缺失角色按最小菜单创建） |
| `src/backend/scripts/README.md` | 新增 Personal-account tenant bootstrap 条目与示例命令 |
| `docs/mychange/05-personal-account-bootstrap.md`（本文件） | 二开改动记录 + 运营清单 |

未新增依赖、未改 ORM 模型、未加 Alembic 迁移、未改上游业务语义。

## 2. 为什么与关键更正

计划 §5.2 原写用 `TenantService.acreate_tenant` 创建个人租户；开工前核查（`tmp/preflight-findings.md` §6-1）确认该路径已废弃：

- `tenant_crud.py` 的租户创建路由恒返回 410，`TenantService.acreate_tenant` 无任何调用方，且它创建的是独立租户：根部门 `parent_id=None`、`is_tenant_root=0`、`mounted_tenant_id=NULL`。
- `resolve_personal_registration()` 要求个人租户的部门满足挂载形状：`is_tenant_root == 1`、`mounted_tenant_id == tenant.id`、`parent_id IS NOT NULL`；独立租户不满足，注册会直接报 `PersonalAccountConfigError`（10641）。

因此脚本使用正确路径：**先在 Root 租户的非根部门下创建挂载部门，再调用 `TenantMountService.mount_child`**（与 `POST /api/v1/departments/{dept_id}/mount-tenant` 同一服务入口，需要已配置的创建工厂、Root global-super 操作者和运行时组合）。相关服务接口：

- `DepartmentService.acreate_department` 自动生成 `dept_id`（`BS@<6位hex>`），脚本打印实际 `dept.dept_id` 供填写 `personal_account.default_department_code`。
- `TenantMountService.mount_child` 会复制 Root 内置工具、播种审批场景、同步子树并快照模型默认值，但**不播种内置技能**；新租户挂载后重启一次后端即可由启动流程幂等补种（`seed_builtin_skills`）。
- `RoleService.create_role_with_menu` 在角色归属租户下写入 `RoleAccess` 菜单（`type=99`）；脚本带最小菜单集常量 `("workstation", "home", "apps", "subscription")`，与 PR-C 的 `PERSONAL_PLAN_MINIMAL_MENUS` 一致（PR-C 未合并时本分支暂存一份，见「已知限制」）。`linsight_task_mode` 不在最小集内：计划 §3.1 将它列为条件项，当前没有免费版开放灵思任务的业务决定；需要时由运营在角色管理中额外授予，脚本不会覆盖。
- 额度与可见性分别通过 `UnifiedPolicyRepository.save_rule` / `save_visibility` 写入，必须处于个人租户上下文且只在缺失时创建；已有记录（含运营定制）一律保留，缺失/禁用/无价格项只进报告，不静默改权限或价格。

`dsh_market_workbench` / `dsh_market_install_policy` 为租户级市场数据，脚本不写入也不导入；个人租户默认市场为空，需要时由运营导入/发布工作台与安装策略。

## 3. 脚本用法

脚本会先校验 `multi_tenant.enabled` 与 `credit_billing.enabled`，任一不满足即退出，不会部分写入。运行环境必须与目标服务使用**同一份 `config` 和同一代码版本**。

### 3.1 参数

| 参数 | 说明 |
|---|---|
| `--operator-user-id ID`（必填） | 活跃的 Root global-super 管理员用户 ID（复用 `repair_model_sharing.operator_identity` 校验） |
| `--tenant-code CODE` | 个人租户 code，默认取 `settings.personal_account.tenant_code`；不能等于 `multi_tenant.default_tenant_code` |
| `--tenant-name NAME`（必填） | 新建子租户的显示名；已有租户时忽略 |
| `--parent-department-id ID`（必填） | Root 租户下用于挂载的**非根**部门 ID（`parent_id` 非空、`is_tenant_root!=1`、未挂载）；已有租户时忽略 |
| `--department-name NAME`（必填） | 子租户挂载根部门名（2–50 字符）；已有租户时忽略 |
| `--plan ROLE=CREDITS`（必填，可重复） | 套餐角色名与月额度（credits，按 `CreditRuleInput` 校验；1 credit = 1,000,000 tokens）；角色名唯一 |
| `--default-plan-role ROLE` | 默认注册角色，默认取 `settings.personal_account.default_plan_role_name`，必须属于 `--plan` 中的角色 |
| `--visible-model MODEL_ID=everyone` 或 `MODEL_ID=ROLE[,ROLE]`（可重复） | 为指定模型创建缺失的可见性行；`everyone` 与角色列表互斥；角色必须属于 `--plan`；指定的模型 ID 若当前租户不可见会记入 `visible_model_not_in_tenant` |
| `--shared-provider-id ID`（可重复） | 新建子租户时共享给它的 Root LLM provider ID（仅新建租户生效；已有租户忽略） |

### 3.2 示例

```bash
cd src/backend
export config=/path/to/config.yaml      # 与服务一致
bash scripts/personal_account_bootstrap.sh \
  --operator-user-id 1 \
  --tenant-code personal \
  --tenant-name "个人用户" \
  --parent-department-id 2 \
  --department-name "个人用户" \
  --plan personal-free=10 \
  --plan personal-pro=500 \
  --plan personal-ultra=2000 \
  --default-plan-role personal-free \
  --visible-model 1=everyone \
  --visible-model 2=personal-pro,personal-ultra \
  --shared-provider-id 4
```

运行后输出 JSON 报告，包含：

- `tenant`、`department`（真实 `id`/`dept_id`/`parent_id` 与动作 `created`/`mounted`/`exists`）；
- `roles`、`credits`、`visibility`（每项动作 `created`/`exists`，已有项的原值）；
- `models`（当前租户可见的在线 LLM 模型及价格状态 `ok`/`missing`/`invalid`）；
- `unconfigured`：`role_menu_missing`、`credit_rule_disabled`、`model_visibility_missing`、`model_price_missing`、`visible_model_not_in_tenant`；
- `personal_account`：可直接粘贴进 `config.yaml` 的配置片段（其中 `default_department_code` 为本次真实 `dept_id`）；
- `notes`：被忽略的参数、新租户需重启补种内置技能、`personal_account.enabled` 当前为 false 等提示。

退出码：`0` 成功；`1` 未预期的运行时失败（如数据库/中间件错误）；`2` 前置开关/参数/操作者不满足；`3` 既有状态冲突（如租户状态非 active、部门已是挂载点、默认角色名被非预期数据占用）。脚本为幂等增量写入：重复执行不会覆盖已有租户、角色、菜单、额度、可见性和价格状态。

### 3.3 运行环境

- **源码/构建环境**：在 `src/backend/` 执行（见上），或直接 `python scripts/personal_account_bootstrap.py ...`（脚本自行注入后端根路径到 `sys.path`）。
- **测试环境（Docker Compose）**：部署目录 `/opt/bisheng/docker`，服务代码与配置在 `bisheng-backend` 容器内（`/app/bisheng/config.yaml`，`/app/scripts/`）。先用包含本 PR 的镜像/代码替换或挂载脚本，再在容器内以与服务相同的配置运行，例如：

  ```bash
  cd /opt/bisheng/docker
  docker compose exec -e config=/app/bisheng/config.yaml bisheng-backend \
    python scripts/personal_account_bootstrap.py --operator-user-id 1 ...
  ```

  若当前镜像早于本 PR（例如 `feat-personal-plan-20261215b`），不能直接运行其中的旧脚本版本；先重建/替换镜像，或确保容器内 `scripts/personal_account_bootstrap.py` 来自包含本 PR 的代码。不要从与容器不同版本的宿主代码写入同一数据库。
- 测试环境当前已知个人租户状态（2026-12-15 核查）：`tenant_code=personal`、部门 `BS@2559d3`、角色 `personal-free/pro/ultra`、模型 1/8 为 `everyone`、三档额度已存在；在该环境重跑脚本时这些项应报告 `exists` 而不改动，仅补齐缺失项并打印 `default_department_code`。

## 4. 运营清单

### 4.1 一次性配置

1. 确认 `config.yaml` 已开启 `multi_tenant.enabled=true`、`credit_billing.enabled=true`；如开启 `openfga.enabled`，确保权限 Runtime 所需组件可用（脚本会按 `repair_model_sharing.prepare_runtime` 准备 FGA/Catalog Runtime）。
2. 准备一个活跃的 Root global-super 管理员 ID 作为 `--operator-user-id`；准备好 Root 下的非根父部门 ID 与挂载根部门名。
3. 明确业务输入：三档套餐角色名与月额度、需要开放的模型 ID 及可见范围（`everyone` 或按角色）、可选的 Root 共享 provider ID。脚本默认只做缺失创建，不覆盖既有配置。
4. 运行脚本（见 §3.2）。将输出 `unconfigured` 清零或在运营侧确认可接受：
   - `credit_rule_disabled`：已有角色月额度被禁用，需在管理中重新启用或确认；
   - `role_menu_missing`：已有角色缺少最小桌面菜单，按运营决定在角色管理里补菜单（脚本不静默改权限）；
   - `model_visibility_missing` / `model_price_missing`：在模型管理里确认可见性与有效价格（`ModelPricing` 需有 `currency/input/cache_read/output/source` 等有效字段）；脚本只报告，不猜价格；
   - `visible_model_not_in_tenant`：该模型在个人租户当前不可见（未共享或未创建），先完成模型共享/创建。
5. 把报告里的 `personal_account` 片段写入目标 `config.yaml`（如 `default_department_code` 使用真实 `dept_id`），并设置 `personal_account.enabled: true`；重启后端使配置生效。
6. **新挂载的租户需重启一次后端**以播种内置 Linsight 技能；工作台市场（`dsh_market_workbench` / `dsh_market_install_policy`）为空时，按需在管理中导入/发布工作台与安装策略。
7. 回归验证：个人用户首次注册进入个人租户/挂载部门/默认套餐角色且角色菜单含最小集；个人普通用户登录默认进入 `/workspace`；关闭 `personal_account.enabled` 时行为恢复原路径。

### 4.2 日常两个动作

1. **切换用户套餐**：在用户管理中将用户绑定切换到唯一的套餐角色（`personal-free`/`personal-pro`/`personal-ultra`）；不要同时保留多个套餐角色。
2. **新增模型时确认可见性与价格**：新模型上线后，在模型管理中确认个人租户的 `ModelVisibility`（个人租户无行即不可见）与有效价格；必要时重跑本脚本（指定 `--visible-model`）仅补齐缺失行。

### 4.3 回滚

将 `config.yaml` 的 `personal_account.enabled` 设为 `false` 并重启后端，个人注册/套餐写入恢复关闭行为（不删除已建的租户、角色、额度和可见性数据）。如需清理数据，按租户下线流程人工处理，脚本不提供删除模式。

## 5. 上游耦合点与冲突处理

- `src/backend/scripts/` 与 `scripts/README.md` 属于上游目录：本 PR 只新增脚本、测试与 README 段落，不改上游已有脚本。上游更新 `README.md` 时保留本条目（`## Personal-account tenant bootstrap`）并合并其内容；如上游重排目录，仅移动位置、不改脚本行为。
- 依赖的上游服务接口：`DepartmentService.acreate_department`、`TenantMountService.mount_child` / `configure_creation`、`create_mounted_tenant_with_coverage`、`RoleService.create_role_with_menu`、`RoleDao.aget_role_by_name`、`RoleDefinitionRepository.menu`、`UnifiedPolicyRepository.save_rule` / `save_visibility` / `rules` / `visibility`、`LLMService.acollect_visible_servers`、`LLMDao.aget_model_by_server_ids`、`aread_effective_pricings`、`ModelPricing`、`settings.personal_account`、`scripts/repair_model_sharing.operator_identity` / `prepare_runtime`。上游签名变更时适配脚本的参数与返回值，不改变上游语义；冲突优先保留上游的新接口，同步更新本文件与单测。
- `RoleAccess` 菜单 key、`CreditRuleInput` 额度正则/上限、`ModelVisibilityInput` 互斥规则均以上游 schema 为准；若上游放宽/调整，脚本保持「只创建缺失、不覆盖」的契约。
- 最小菜单常量：PR-C 合并后会从 `bisheng.user.domain.services.personal_account.PERSONAL_PLAN_MINIMAL_MENUS` 导入并删除本地 `PLAN_ROLE_MINIMAL_MENUS`（脚本注释已标记）；在此之前两边需人工保持一致。

## 6. 合并后验证

在 `src/backend/` 执行（Linux/CI 环境）：

```bash
uv run ruff format --check scripts/personal_account_bootstrap.py test/user/test_personal_account_bootstrap_script.py
uv run ruff check scripts/personal_account_bootstrap.py test/user/test_personal_account_bootstrap_script.py
uv run pytest test/user/test_personal_account_bootstrap_script.py -q
git diff --check
```

本次交付前在本机 Windows（通过仓库外 shim 绕过 `os.O_NONBLOCK`/keyring 权限检查）实际运行同一组检查，结果为：`ruff format --check` 通过、`ruff check` 通过、单测 13 passed（0 failed）、脚本 `--help` 可输出用法。未在本机对真实数据库执行写入（本机无后端依赖中间件），也未在测试环境执行脚本；真实挂载租户、FGA Runtime、模型价格/可见性、重启补种内置技能等需在部署环境验证。

## 7. 已知限制

- 脚本只做幂等新增，不修改已有角色菜单、额度、可见性或价格；需要在运营侧修复的问题会出现在 `unconfigured`。
- 脚本不创建/解析 `config.yaml` 也不写配置文件，只打印 `personal_account` 配置片段；需人工粘贴并重启服务。
- 新挂载租户的内置技能不在 `mount_child` 中播种，需重启后端补种；审批场景由 `mount_child` 播种。个人租户工作台市场数据默认空，需另行导入/发布。
- 脚本不做支付、订单、钱包、额度充值等功能；套餐额度与模型可见范围是运营业务输入。
- 并发管理员同时运行脚本时，依赖服务层版本/唯一约束冲突检测；脚本把版本冲突按「已存在」处理并重新读取现状，不重试覆盖。
- 已有租户时忽略 `--tenant-name`、`--parent-department-id`、`--department-name`、`--shared-provider-id`（报告中给出 note）；若需为已有租户补共享 provider，请在管理台或共享流程中执行。
- 单测不依赖数据库，未覆盖真实 `mount_child`、FGA Runtime 初始化、`UnifiedPolicyRepository` 事务提交与重启补种流程；需用集成环境/人工验收覆盖。
- `PLAN_ROLE_MINIMAL_MENUS` 在 PR-C 合并前重复定义；合并后按 §5 导入 PR-C 常量，避免两处漂移。
