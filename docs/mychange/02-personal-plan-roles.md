# 02 · 个人账号套餐角色（服务端 bisheng）

> - 仓库：`bisheng`（服务端）
> - 分支：`feat/personal-plan-roles` → `sanyun-main`
> - 上游基线：`sanyun-main` @ `bd5363343`
> - 记录时间：2026-12-15
> - 范围：PR1（注册归属与套餐角色），不含前端展示、支付、空间切换器

## 0. 一句话原则

**个人账号复用现有租户/角色/积分/模型可见性，不新增套餐表或钱包；默认关闭，开启后配置缺失必须失败而不是回退到默认租户。**

## 1. 配置与运营前置

新增 `Settings.personal_account`（`src/backend/bisheng/core/config/personal_account.py`）：

| 字段 | 默认 | 说明 |
|---|---|---|
| `enabled` | `false` | 总开关；关闭时注册与角色写入完全走原路径 |
| `tenant_code` | `personal` | 个人用户归属租户的 `tenant_code`，必须与 `multi_tenant.default_tenant_code` 不同 |
| `default_department_code` | `personal-users` | 个人租户**挂载根部门**的 `dept_id`（该部门在 Root 租户树内，`is_tenant_root=1`、`mounted_tenant_id=个人租户 id`、`parent_id` 非空） |
| `default_plan_role_name` | `personal-free` | 注册时绑定的套餐角色名（租户级 `role_name`） |
| `plan_role_names` | `["personal-free", "personal-pro", "personal-ultra"]` | 计入“个人套餐角色”的角色名；同一用户必须恰好命中 1 个 |

开启前需在数据库预置：

1. `multi_tenant.enabled=true`、`credit_billing.enabled=true`。
2. **挂载子租户** `tenant_code=personal`（`status=active`、`parent_tenant_id=Root`、`root_dept_id=挂载部门`），不要复用默认注册租户。用 `POST /api/v1/tenant/departments/{dept_id}/mount-tenant`（`TenantMountService.mount_child`）创建，不要用独立租户创建接口。
3. 挂载根部门：`status=active`、`is_deleted=0`、`dept_id=personal-users`，位于 Root 租户树内且已挂载到个人租户。
4. 该租户下 `role_type=tenant`、`department_id IS NULL`、`role_name=personal-free` 的角色（另按需创建 `personal-pro`/`personal-ultra`）。
5. 默认套餐角色至少一条 `enabled=true` 的 `CreditRule(subject_type='ROLE', subject_id=角色 id)`。
6. 在个人租户内为每个允许使用的模型建立 `ModelVisibility` 行（含 `credit_rate`）；个人租户没有行时按不可见处理。

配置写入 `config.yaml` 时请放在部署模板的注释示例中，避免旧镜像拒绝未知 key；`personal_account` 默认关闭。

> **为什么必须是挂载子租户**：独立租户（`POST /api/v1/tenant/`）的根部门 `is_tenant_root=0`、`mounted_tenant_id=NULL`，`TenantResolver.resolve_user_leaf_tenant` 只认 `is_tenant_root=1` 的祖先挂载点，找不到就回退 Root；而 `UserTenantSyncService.sync_user` 在注册与**登录**时都会按 leaf 重定位用户。独立租户里的个人用户会在下一次登录被迁回默认租户，套餐角色与 fail-closed 随之失效。代码按挂载形状校验（`is_tenant_root=1` + `mounted_tenant_id=个人租户` + `parent_id` 非空），不满足时注册直接失败。

### 1.1 运营注意（上线必查）

以下四条是 review 阶段确认的行为边界，本 PR 不改代码，靠运营流程兜住：

1. **套餐角色名不能改名。** 套餐角色按 `role_name` 识别（`Role` 没有 code 字段），改名后已绑定用户改任何角色都会报 24007、新注册报 10641。要换展示名请新建角色并迁移绑定，不要改已有角色名。
2. **个人租户内新建模型默认全员可见。** `UnifiedPolicyRepository.initialize_model_visibility` 对任何租户都写 `everyone=True`，fail-closed 只覆盖“没有可见性行”的模型。在个人租户新增模型后，必须立刻显式设置 `ModelVisibility`（含 `credit_rate`），否则个人用户可直接使用。
3. **删除/退役角色路径只删不加。** `retire_invalid` / `retire_role` 不经过“恰好一个套餐角色”校验，可能把个人用户留在 0 个套餐角色上——此时额度按 0 处理且没有告警。角色清理后需巡检个人租户内的套餐角色绑定数。
4. **个人租户被停用时保护静默失效。** 个人租户判定只认 `status='active'`；停用租户后注册会失败、fail-closed 不再生效，需按“租户下线”流程处理。

## 2. 改了什么（按层）

### 2.1 配置与错误码

| 文件 | 改动 |
|---|---|
| `src/backend/bisheng/core/config/personal_account.py`（新） | `PersonalAccountConf` 模型、字段校验（非空/唯一） |
| `src/backend/bisheng/core/config/settings.py` | `Settings` 新增 `personal_account` 字段 |
| `src/backend/bisheng/common/errcode/user.py` | `PersonalAccountConfigError`（10641） |
| `src/backend/bisheng/common/errcode/role.py` | `PersonalPlanRoleRequiredError`（24007） |
| `src/frontend/packages/locales/src/api_errors/{zh-Hans,en,ja}.json` | 10641 / 24007 的三语文案（唯一可编辑源） |
| `src/frontend/platform/public/locales/{zh-Hans,en-US,ja}/api_errors.json`、`src/frontend/client/src/locales/{zh-Hans,en,ja}/api_errors.gen.json` | `pnpm --filter @bisheng/locales build` 生成的产物，禁止手改 |

### 2.2 注册链路

| 文件 | 改动 |
|---|---|
| `src/backend/bisheng/user/domain/services/personal_account.py`（新） | 配置解析与校验（`resolve_personal_registration`）、个人租户判定（同步/异步）、套餐角色唯一性校验（`enforce_personal_plan_role`）、首个用户判定（`is_first_registration`） |
| `src/backend/bisheng/user/domain/repositories/account_identity_repository.py` | `bootstrap=True` 时：1 号用户仍强制 `AdminRole`；非 1 号用户保留显式 `role_ids`，未传才回退 `DefaultRole` |
| `src/backend/bisheng/user/domain/services/user.py` | `user_register`：开启时先校验个人配置；用个人租户/默认套餐角色创建用户；主部门改为个人部门；不再加入 `BS@guest`；同步角色、默认租户关联、审计保持原流程。平台尚无 1 号用户时（首个超管）不进入个人分支 |

### 2.3 套餐角色唯一性

| 文件 | 改动 |
|---|---|
| `src/backend/bisheng/user/domain/repositories/policy_binding_repository.py` | `replace` 在合法性校验后、写绑定/审计前调用 `enforce_personal_plan_role`：个人租户内最终角色集合中租户级套餐角色必须恰好 1 个 |

`grant_policy_bindings` 经 `replace` 写入，同样受约束；1 号管理员与管理员角色不受影响。

### 2.4 个人租户额度与模型可见性 fail-closed

| 文件 | 改动 |
|---|---|
| `src/backend/bisheng/dsh/domain/schemas/unified_policy.py` | `effective_token_limit` 新增 `default_limit` 参数（默认仍为 unlimited） |
| `src/backend/bisheng/dsh/domain/repositories/unified_policy.py` | 个人租户无匹配启用规则时默认额度 0；无 `ModelVisibility` 行时默认不可见；`effective` 不再为未配置模型补全员可见行 |
| `src/backend/bisheng/dsh/api/endpoints/unified_policy.py` | `month_credits` 在 `credit_billing.enabled=false` 时，个人租户返回额度 0 而不是 unlimited |

显式配置的 `CreditRule`、`ModelVisibility` 仍按原逻辑生效；非个人租户与关闭开关时行为不变。

### 2.5 测试

| 文件 | 覆盖 |
|---|---|
| `src/backend/test/user/test_personal_account_registration.py` | 配置缺失/关闭/开关依赖/默认租户冲突；注册传入个人租户、部门、套餐角色且不加 guest 部门 |
| `src/backend/test/user/test_personal_plan_roles.py` | 0/1/2 个套餐角色、管理员/非个人租户放行；真实 `replace_policy_bindings` 写入校验 |
| `src/backend/test/dsh/test_personal_plan_policy.py` | 个人租户额度与可见性 fail-closed、显式策略生效、非个人租户不变、billing 关闭时个人余额 0 |

## 3. 为什么

- 三云Buddy 现有注册直接进入默认租户并绑定 `DefaultRole`，没有个人套餐概念；个人用户与企业用户共用租户会让额度、模型可见性、成员管理边界混在一起。
- 复用租户隔离、`Role`、`CreditRule`、`ModelVisibility`，可以避免新增套餐表、订单表、钱包表和迁移；个人/企业各自在自己的租户内计费。
- 默认关闭并 fail-closed，保证未配置时不影响现有部署；配置错误时明确报错，避免个人用户误入默认租户。

## 4. 上游耦合点与冲突处理

| 上游文件 | 耦合点 | 冲突时处理 |
|---|---|---|
| `user/domain/services/user.py` | `user_register` 流程 | 保留上游的验证码/账号校验/审计顺序，只把个人分支插入创建用户前后；上游新增注册步骤需同步接入个人分支 |
| `user/domain/repositories/account_identity_repository.py` | `bootstrap` 分支 | 保留上游首管理员逻辑；非首用户显式 `role_ids` 优先，仅未传时回退 `DefaultRole` |
| `user/domain/repositories/policy_binding_repository.py` | `replace` 写入口 | 个人套餐唯一性检查放在合法性与 home 校验之后；上游新增写入路径需同样调用 `enforce_personal_plan_role` |
| `dsh/domain/schemas/unified_policy.py`、`dsh/domain/repositories/unified_policy.py`、`dsh/api/endpoints/unified_policy.py` | 额度/可见性默认值 | 个人租户分支独立判断；上游修改默认规则时保留 `default_limit` 与个人分支 |
| `src/frontend/packages/locales/src/api_errors/*.json` | 新错误码文案 | 上游新增错误码只补文案不改结构；产物必须用 `pnpm --filter @bisheng/locales build` 重新生成 |

合并上游（`sanyun-main` ← `main`）时的处理顺序：

1. 按上游语义逐 hunk 解冲突（`git checkout --merge -- <file>`，不要用 `--theirs` 整文件覆盖，会丢掉本 PR 的分支）。
2. 逐个确认本 PR 的 6 个锚点仍在：
   - `Settings.personal_account` 字段；
   - `user_register` 里的 `resolve_personal_registration()` 调用与个人部门分支；
   - `AccountIdentityRepository.create` 的 bootstrap `elif not role_ids`；
   - `PolicyBindingRepository.replace` 里的 `enforce_personal_plan_role` 调用；
   - `effective_token_limit(..., default_limit=...)` 与 `UnifiedPolicyRepository` 的个人租户分支；
   - `month_credits` 的个人租户 billing 关闭分支。
3. 上游若新增写 `UserRole` 的路径（除 `replace` 与注册外），必须同样接入 `enforce_personal_plan_role`，否则“恰好一个套餐角色”会被绕过。
4. 重跑第 5 节的命令与 i18n 两个门禁。

## 5. 合并后的验证

在 `src/backend/` 下：

```bash
uv run pytest test/user/test_personal_account_registration.py test/user/test_personal_plan_roles.py test/dsh/test_personal_plan_policy.py
uv run ruff check <改动文件>
git diff --check
```

预期：新增测试全部通过；默认关闭时原注册/角色测试（如 `test/user/test_first_registration_admin.py`、`test/user/test_account_identity_repository.py`）保持通过。

i18n 门禁（`src/frontend/` 下）：

```bash
pnpm --filter @bisheng/locales build   # 重新生成产物
pnpm --filter @bisheng/locales check   # 产物与源一致（CI 门禁）
pnpm check-i18n                        # 后端错误码 vs zh-Hans key
```

本次验证结果（Windows，项目 `.venv` 为 CPython 3.11）：

- 新增 3 个测试文件共 22 项全部通过（`test/user/test_personal_account_registration.py` 15、`test/user/test_personal_plan_roles.py` 3、`test/dsh/test_personal_plan_policy.py` 4）。
- i18n：两个门禁均通过（`no new i18n drift`），10641 / 24007 三语齐全；本次本地用等价的 node 直调执行（`node packages/locales/scripts/build.mjs --check`、`node scripts/check-i18n.mjs`），CI 走上面的 pnpm 命令。
- 相关既有测试集合共 58 passed / 11 failed / 17 errors；剩余失败与改动前主树基线逐项一致（Windows keyring 文件权限 1 项、`test_v300_role_read_compatibility.py` 的 `AuthJwt` 8 项、`test/dsh/test_unified_policy_repository.py` 的 `RolePolicyUnavailableError` 2 项、`test/common/test_yaml_settings_loading.py` 的 keyring 17 errors），无新增回归。
- 新增/修改文件 `python -m compileall`、`git diff --check` 通过；新文件 `ruff check` 通过。修改的既有文件仅含改动前已存在的 RUF001 全角标点告警。

## 6. 已知限制

- 本次不包含运营后台套餐展示、用户侧套餐/剩余额度展示、购买入口和支付；支付接入另立 PR。
- 不新增空间切换器：个人账号进入个人空间，企业成员通过企业登录进入企业空间；当前一个用户只有一个 active leaf 租户。
- 不自动创建个人租户/部门/角色/额度规则，全部由运营预置；缺失时注册直接失败。
- 已有用户不迁移；`personal_account` 关闭即回滚到原注册路径。
- `enable_registration` 开关与注册限流未在本次 PR 接入，属于后续上线保护项。
- DSH 桌面端席位由商业 Gateway/席位服务控制（`docs/dsh-seat-allocation.md`），原生后端无席位门禁；本 PR 不覆盖。
- 个人租户的模型可见性必须显式配置；未配置模型对个人用户不可见（fail-closed）。
- 套餐角色按 `role_name` 识别、改名即失效；个人租户内新建模型默认全员可见；删除/退役角色可能留下 0 个套餐角色。详见 1.1 运营注意。
