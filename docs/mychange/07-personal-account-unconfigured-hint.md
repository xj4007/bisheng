# 个人账号套餐未配置提示（PR-D 服务端）

- 分支：`feat/personal-account-pr-d-unconfigured`
- 上游基线：`699dd8ebf`
- 范围：bisheng 服务端（前端 platform 授权页适配 + 契约测试）

## 改了什么

### 后端（`src/backend/`）

| 文件 | 改动 |
| --- | --- |
| `bisheng/user/domain/services/personal_account.py` | 新增 `personal_tenant_type(tenant_code)`（仅 `personal_account.enabled` 且 `tenant_code == settings.personal_account.tenant_code` 时返回 `"personal"`，否则 `"standard"`）；新增 `read_personal_plan_unconfigured(tenant_id) -> (quota_unconfigured, models_unconfigured)`，在个人租户内检查是否存在启用的 `CreditRule` 与是否存在 `ModelVisibility` 行；开关关闭时不查库直接返回 `(False, False)`。 |
| `bisheng/dsh/domain/schemas/contracts.py` | `DshTenantDisplay` 新增 `tenant_type: Literal["personal", "standard"] = "standard"`。 |
| `bisheng/dsh/domain/schemas/identity.py` | `IdentityRecord` 新增可选 `tenant_code`（保持既有位置参数构造兼容）。 |
| `bisheng/dsh/domain/repositories/identities.py` | 两处 `IdentityRecord` 构造从 `Tenant` 读取 `tenant_code`（`getattr` 兼容测试桩）。 |
| `bisheng/dsh/domain/services/identity.py` | `_check_current_identity` 用 `personal_tenant_type(record.tenant_code)` 填充 `DshTenantDisplay.tenant_type`；`/api/v1/dsh/profile` 与 `/api/v1/dsh/token` 的 tenant 对象自动带出该字段。 |
| `bisheng/dsh/api/endpoints/models.py` | 当 `personal_account.enabled=true` 时，`/api/v1/dsh/models` 结果顶层新增 `models_unconfigured: bool`（个人租户且无 `ModelVisibility` 行且模型列表为空；查询异常不附加字段）；开关关闭时不加该字段以保持上游响应结构完全一致。`/api/v1/dsh/usage` 各返回分支新增 `quota_unconfigured: bool` 与 `models_unconfigured: bool`。既有 `source`/`quota_state` 值域保持不变。 |
| `bisheng/dsh/domain/services/self_service.py` | `/api/v1/dsh/me/profile` 新增 `tenant_type`、`quota_unconfigured`、`models_unconfigured`；`/api/v1/dsh/me/usage` 新增 `quota_unconfigured`、`models_unconfigured`。 |

### 前端 platform（`src/frontend/platform/`）

| 文件 | 改动 |
| --- | --- |
| `src/hooks/useDshProfile.ts` | `/api/v1/dsh/me/profile` 响应类型补充 `tenant_type`、`quota_unconfigured`、`models_unconfigured`，并原样保存在 profile 状态中（旧服务端缺字段时按 `standard`/`false` 处理）。 |
| `src/pages/DshLogin/index.tsx` | 对 `tenant_type === "personal"` 且 `quota_unconfigured || models_unconfigured` 的已登录用户，在非完成态显示一条提示，**不阻断**授权/登录按钮。 |
| `public/locales/{zh-Hans,en-US,ja}/bs.json` | 新增 `dsh.personalPlanUnconfigured` 三语文案。 |
| `src/pages/DshLogin/dshLoginPage.test.tsx` | 新增个人账号未配置提示的行为测试（提示可见且授权按钮仍可用）。 |

### 测试

| 文件 | 改动 |
| --- | --- |
| `test/dsh/test_models_api.py` | 新增 `test_usage_distinguishes_unconfigured_personal_plan_from_exhausted`（同为 `exhausted` 时用附加布尔区分套餐未配置与真实用尽）与 `test_models_reports_missing_visibility_only_for_empty_list`。 |
| `test/dsh/test_self_service.py` | 新增 `/dsh/me/usage` 未配置标记与 `/dsh/me/profile` 个人身份/未配置字段测试。 |
| `test/dsh/test_personal_plan_switch_off.py` | 新增开关关闭专项用例（不依赖 `DSH_TEST_DATABASE_URL`/Redis）：`personal_account.enabled=false` 时 `personal_tenant_type("personal")` 为 `"standard"`、`read_personal_plan_unconfigured` 直接返回 `(False, False)` 且不查库、`/dsh/usage` 的未配置标记不置真、`/dsh/models` 不附加 `models_unconfigured` 字段（上游合并后为与 `test_default_model.py` 精确字典断言兼容而收敛）。 |
| `test/dsh/test_identity.py` | 更新 `/dsh/profile` 的 tenant 精确断言；新增个人租户类型测试（开关开启才标 `personal`）。 |
| `test/dsh/test_profile_avatar.py`、`test/dsh/test_platform_ticket_exchange.py` | 同步 tenant 对象的精确断言（新增 `tenant_type: "standard"`）。 |

## 为什么

计划 §4/§6 要求：个人租户在套餐尚未配置（额度 0 且无启用额度规则）时，桌面端不能把它显示成「剩余积分 0」或与真实用尽混为一谈；模型列表为空且无任何 `ModelVisibility` 行时也要给出可读原因；`/desktop-login` 授权页对个人身份显示非阻断提示；同时关闭 `personal_account.enabled` 时行为与现状一致。

现有 `/api/v1/dsh/usage` 的 `quota_state` 只有 `available/exhausted/unavailable`，个人租户没有规则时 `limit` 为 0，`used=0` 也会落入 `exhausted`，无法和真实用完区分；桌面端严格 `parseUsage` 也只接受这三个值。为避免破坏旧客户端契约与既有断言，方案选择**新增附加布尔字段**而不是改写 `quota_state`：

- `quota_unconfigured`：`personal_account.enabled` + `credit_billing.enabled` + 当前租户为个人租户（`tenant_code` 匹配且启用）+ 存在策略且租户内没有任何启用的 `CreditRule`。
- `models_unconfigured`：同上前置条件 + 租户内没有任何 `ModelVisibility` 行；`/dsh/models` 还要求返回的模型列表为空。
- `tenant_type`：供授权页与桌面端识别个人身份，值 `personal`/`standard`；`personal_account.enabled` 关闭或租户编码不匹配时为 `standard`，因此开关关闭时不会新出现「个人版」展示。

## 与上游的耦合点及冲突处理

- `DshTenantDisplay` 属于 DSH 身份契约，`extra="forbid"`；新增字段带默认值，`DshTenantDisplay(id=..., name=...)` 的既有构造不受影响；但 `/dsh/profile` 与 `/dsh/token` 的序列化会多出 `tenant_type`，已同步依赖精确断言的上游测试。
- `DshSelfService` / `/dsh/models` 的响应形状属于 DSH 协议面，本次只增字段、不改已有字段语义；桌面端 `bisheng-desktop/packages/dsh-desktop-enterprise/contract.js` 的 `identity()`（只保留 `{id,name}`）与 `parseUsageLenient`/`parseModelsLenient` 需由 PR-D 桌面侧（t7）同步放行新字段，否则桌面端拿不到提示所需数据。
- 与 PR-B 的耦合：两边都会改 `DshLogin/index.tsx` 与 `bs.json` 的 `dsh` 段（PR-B 加注册入口，本 PR 加未配置提示）；合并时按 hunk 合并，保留双方的 key 与 UI。本分支基于 `699dd8ebf`，不包含 PR-B 改动。
- 与 PR-C 的耦合：PR-C 的 `PERSONAL_PLAN_MINIMAL_MENUS` 仅角色菜单相关，本 PR 不依赖该常量。

## 合并后的验证命令

```bash
# 后端（在 src/backend 下）
uv run pytest test/user/test_personal_account_registration.py test/user/test_personal_plan_roles.py test/dsh/test_personal_plan_policy.py -q
uv run pytest test/dsh/test_personal_plan_switch_off.py -q
uv run pytest test/dsh/test_models_api.py test/dsh/test_self_service.py test/dsh/test_identity.py test/dsh/test_profile_avatar.py test/dsh/test_platform_ticket_exchange.py -q
uv run ruff format --check <改动的 Python 文件>
uv run ruff check <改动的 Python 文件>

# 前端 platform（在 src/frontend 下）
pnpm --filter bisheng lint
pnpm --filter bisheng typecheck
pnpm --filter bisheng test -- src/pages/DshLogin/dshLoginPage.test.tsx
pnpm check-i18n

git diff --check
```

已实测（2026-12-16，Windows，Python 3.11.15 / pytest 9.0.3；worktree `src/backend`，`PYTHONPATH` 指向 `tmp/win-pytest-shim`、`BS_SECRET_KEYS_FILE=' '`；以 `.venv\Scripts\python.exe -m pytest` 运行）：

- `pytest test/dsh/test_personal_plan_switch_off.py -q`：`2 passed`。
- 新增文件 + 邻近未配置用例（`test_models_api.py` 的两个未配置用例、`test_self_service.py` 的 `usage`/`profile` 未配置用例、`test_identity.py` 的个人租户类型用例）：`7 passed`。
- `ruff format --check test/dsh/test_personal_plan_switch_off.py`：`1 file already formatted`；`ruff check test/dsh/test_personal_plan_switch_off.py`：`All checks passed!`。
- `git diff --check`：通过（无空白错误）。

## 已知限制

- 未配置标记只按「是否存在启用 `CreditRule`」「是否存在 `ModelVisibility` 行」判断，不校验规则数值（例如存在启用规则但月额度为 0）或模型是否在线/有有效价格；这类配置问题由 PR-E 初始化脚本的未配置清单提示。
- `/dsh/models` 与 `/dsh/usage` 的个人未配置标记依赖 `credit_billing.enabled`；关闭计费时两者均返回 `false`，与现有 `billing_enabled=false` 行为保持兼容。
- 本机未连接真实后端/OpenFGA/MySQL 联调；新增后端断言以服务/响应单测覆盖，未执行测试环境端到端验证。授权页提示依赖 `/dsh/me/profile` 的成功返回，接口失败时沿用现有页面行为不显示额外提示。
- `/dsh/me/profile` 的 `tenant_type` 与 `/dsh/token` 的 tenant 字段需与 t7 桌面侧契约解析同步发布；未同步前桌面端会忽略新字段（不会误显示）。
