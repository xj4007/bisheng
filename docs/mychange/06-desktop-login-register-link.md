# 06 · 桌面端授权页注册入口、个人账号注册开关与授权文案去「企业」

> 个人账号整改 PR-B：桌面端授权页（`/desktop-login`）未登录态补注册入口，授权文案去掉「企业」限定；并在 `/api/v1/env` 暴露 `personal_account_enabled` 开关字段。

- 仓库：`bisheng`（服务端 / platform 前端）
- 分支：`feat/personal-account-pr-b-login-register` → `sanyun-main`
- 上游基线：`sanyun-main` @ `699dd8ebf`
- 记录时间：2026-12-16

## 1. 改了什么

| 层 | 文件 | 改动 |
|---|---|---|
| platform 页面 | `src/frontend/platform/src/pages/DshLogin/index.tsx` | ① 新增 `import { locationContext } from "@/contexts/locationContext"` 与 `const { appConfig } = useContext(locationContext)`；② 未登录分支（`authId && !user?.user_id`）在「登录」按钮后新增「没有账号？注册」链接：`<Button variant="link" asChild><a href={homeUrl} onClick={rememberDesktopLoginReturnTo}>{t("login.noAccountRegister")}</a></Button>`，仅在 `appConfig.register && appConfig.personalAccountEnabled` 同时为真时渲染；任一为假、字段缺失或 `/api/v1/env` 未返回时不渲染链接，也不会写入 returnTo（行为回到本 PR 之前）。 |
| platform context | `src/frontend/platform/src/contexts/locationContext.tsx` | `getAppConfig()` 的 `setAppConfig` 映射新增 `personalAccountEnabled: !!res.personal_account_enabled`（字段缺失时为 `false`）；其余字段与初始值不变。 |
| platform 测试 | `src/frontend/platform/src/pages/DshLogin/dshLoginPage.test.tsx` | mock `@/contexts/locationContext`（`appConfig.register` / `appConfig.personalAccountEnabled` 可切换，缺省为字段缺失）。注册与个人账号同时开启时：链接 `href="/"` 且点击后 `consumeLoginReturnTo()` 等于授权页完整 URL（保留原有断言）；`it.each` 三种关闭情形（关闭注册 / 关闭个人账号 / env 未返回该字段）均断言无该链接且 `consumeLoginReturnTo()` 为 `null`。 |
| backend API | `src/backend/bisheng/api/v1/endpoints.py` | `GET /api/v1/env` 新增 `env["personal_account_enabled"] = bool(bisheng_settings.personal_account.enabled)`；读取现有 `PersonalAccountConf`，既有 `enable_registration` 等字段语义不变。 |
| backend 测试 | `src/backend/test/api/test_env_personal_account_flag.py` | 新增聚焦测试：通过 monkeypatch 设置 `settings.personal_account.enabled` 为 `True` / `False`，断言 `GET /api/v1/env` 返回的 `personal_account_enabled` 分别为 `true` / `false`。 |
| platform 文案 | `src/frontend/platform/public/locales/zh-Hans/bs.json` | `dsh.authorizeHelp`、`dsh.authorize_without_tenant`、`dsh.authorizeWithDepartment`：「授权客户端使用企业模型」→「授权客户端使用平台模型」；`oauth2.scopes.dsh`：「访问企业桌面端模型与工作台能力」→「访问桌面端模型与工作台能力」；`dsh.reauthorizeHelp`：「将恢复 {{name}} 的企业席位」→「将恢复 {{name}} 的席位」；`dsh.authorizationCompleteHelp`：「继续使用企业模型」→「继续使用平台模型」。 |
| platform 文案 | `src/frontend/platform/public/locales/en-US/bs.json` | `oauth2.scopes.dsh`：`Access enterprise desktop model and workbench capabilities` → `Access desktop model and workbench capabilities`；`dsh.reauthorizeHelp`：`Restore the enterprise seat for {{name}}` → `Restore the seat for {{name}}`；`dsh.authorizationCompleteHelp`：`continue using your enterprise models` → `continue using your platform models`。 |
| platform 文案 | `src/frontend/platform/public/locales/ja/bs.json` | `oauth2.scopes.dsh`：`エンタープライズデスクトップのモデル・ワークベンチ機能へのアクセス` → `デスクトップのモデル・ワークベンチ機能へのアクセス`；`dsh.reauthorizeHelp`：「{{name}} の企業シートを復元」→「{{name}} のシートを復元」；`dsh.authorizationCompleteHelp`：「企業モデルを利用できます」→「プラットフォームモデルを利用できます」。 |
| 文档 | `docs/mychange/06-desktop-login-register-link.md` | 本文件。 |

未改：client、桌面端仓库、既有接口字段语义/协议。后端仅在 `GET /api/v1/env` 增加一个附加字段 `personal_account_enabled`，不新增环境变量、依赖或数据库迁移。

`en-US` / `ja` 的 `dsh.authorizeHelp`、`dsh.authorize_without_tenant`、`dsh.authorizeWithDepartment` 原文本来就不含 enterprise / 企業 字样，因此只改了 `oauth2.scopes.dsh`；三个语言的 key 集合不变（`pnpm check-i18n` 通过）。

## 2. 为什么

1. 个人账号没有企业租户，授权页写「授权客户端使用企业模型」会让人以为需要企业版；`oauth2.scopes.dsh` 是 OAuth 授权确认页展示给用户的 scope 说明，同样不该带「企业」限定。
2. 桌面端授权页未登录态原来只有「请先登录网页账号」+「登录」，个人用户没有自助注册入口。
3. 平台**没有** `/register` 路由：注册是登录页内的内联切换（`src/frontend/platform/src/pages/LoginPage/login.tsx:378-386`，条件 `!shouldUseLdap && appConfig.register`，`appConfig.register` 来自 `/api/v1/env` 的 `enable_registration`，见 `src/frontend/platform/src/contexts/locationContext.tsx:89`）。因此链接指向登录页 `homeUrl`（`import.meta.env.BASE_URL`），并在点击时调用 `rememberDesktopLoginReturnTo()` 把桌面端授权页完整 URL 写入 localStorage，登录/注册成功后由登录页 `consumeLoginReturnTo()` 跳回（`login.tsx:272-283`）。不在 `href` 里拼 `/register`。
4. 复用已有 i18n key `login.noAccountRegister`（三语已存在），不新增 key。
5. 个人账号注册入口必须受 `personal_account.enabled` 控制：`GET /api/v1/env` 新增的 `personal_account_enabled`（取值自现有 `bisheng_settings.personal_account.enabled`）供平台登录页与桌面端门禁个人注册入口；开关关闭时该字段为 `false`，保持无个人注册入口。它与既有 `enable_registration`（平台是否开放注册）语义分开，后者取值与行为不变。
6. UI 侧消费该字段：`locationContext` 把 `personal_account_enabled` 映射为 `appConfig.personalAccountEnabled`，`DshLogin` 的注册链接要求 `appConfig.register && appConfig.personalAccountEnabled`。只有个人账号部署才出现注册入口；企业版部署、开关关闭、或后端未返回该字段（旧版本后端）时页面与本 PR 之前完全一致。
7. 复核发现的同类残留：`dsh.reauthorizeHelp`（三语仍写「企业席位 / enterprise seat / 企業シート」）与 `dsh.authorizationCompleteHelp`（授权完成页写「继续使用企业模型 / your enterprise models / 企業モデル」，该文案直接展示在 `/desktop-login` 授权完成态）。两条都改成中性表述（席位 / seat / シート；平台模型 / platform models / プラットフォームモデル），与同命名空间既有措辞（`dsh.revokeHelp` 的「席位 / seat / シート」、`调用平台模型` / `Invoke platform models` / `プラットフォームモデルを実行`）保持一致；只改值，不删 key。
8. `dsh` 命名空间其余含「企业 / enterprise / 企業」的条目（`commercialLicenseSubject` / `commercialLicenseApplication` / `commercialLicenseContact` 的「客户端企业版」、`enterprisePlugins`「企业插件」、`unified.everyoneVisibleHelp`「企业内所有成员」）以及 `login.slogen` 属于产品版本名、插件功能名、模型可见范围文案与平台标语，不是注册/授权文案，按范围未改。

## 3. 上游耦合点与冲突处理

- `pages/DshLogin/index.tsx`、`pages/DshLogin/dshLoginPage.test.tsx`：上游若改动桌面端登录页结构，按 hunk 合并；本改动只新增一个条件渲染节点和一个 context 读取，冲突时保留上游结构、重新挂上注册链接即可。
- `public/locales/*/bs.json`：上游与二开都在改同一批文件，冲突时**逐 key 解决**，不要 `git checkout --theirs <file>`（会丢二开独有条目）；解完用 `node scripts/check-i18n.mjs` 校验 key 对齐。
- `contexts/locationContext.tsx`：只在 `setAppConfig` 映射里新增一行 `personalAccountEnabled`；上游若重排该映射，按 hunk 合并、保留新增行即可。
- `api/v1/endpoints.py` 的 `get_env`：只新增一行 `personal_account_enabled` 赋值，冲突时保留上游 `env` 字段并补回该字段。

## 4. 合并后的验证

```bash
cd src/frontend
pnpm install
pnpm --filter bisheng test src/pages/DshLogin/dshLoginPage.test.tsx   # 单测
pnpm --filter bisheng lint                                             # ESLint
pnpm --filter bisheng typecheck                                        # tsc-strict
node scripts/check-i18n.mjs                                            # i18n key 对齐 + 错误码覆盖
git diff --check
```

已实测（2026-12-16，Windows，Node 24.15.0，pnpm 9.15.9）：

- `pnpm --filter bisheng test src/pages/DshLogin/dshLoginPage.test.tsx`：`19 passed`（原 15 + 注册入口 4：开启 1 + 关闭/字段缺失 3）
- `pnpm --filter bisheng lint`：`0 errors`，1 条既有 warning（`src/pages/KnowledgePage/components/BatchTagDraftDialog.tsx:58`，与本次改动无关）
- `pnpm --filter bisheng typecheck`：`1512 strict files`，全部通过
- `node scripts/check-i18n.mjs`：`OK — no new i18n drift`
- `git diff --check`：无空白错误
- 三语 key 检查：逐语言解析 `public/locales/{zh-Hans,en-US,ja}/bs.json`，`dsh` 命名空间 key 集合三语一致（各 318 个，`missing=[] extra=[]`）；复查 `dsh` / `login` / `oauth2` 范围内仍含「企业 / enterprise / 企業」的条目，只剩第 8 条列出的范围外文案。

后端字段（2026-12-16，Windows，Python 3.11.15 / pytest 9.0.3，worktree `src/backend`，`PYTHONPATH` 指向 `tmp/win-pytest-shim`、`BS_SECRET_KEYS_FILE=' '`）：

```bash
cd src/backend
.venv/bin/python -m pytest test/api/test_env_personal_account_flag.py -q
# -> 1 passed
.venv/bin/python -m pytest test/app_runtime/test_runtime_layer_switch.py::test_env_exposes_app_runtime_enabled_anonymously test/api/test_route_login_guard.py -q
# -> 2 passed, 1 failed (既有失败，见下)
.venv/bin/python -m ruff format --check bisheng/api/v1/endpoints.py test/api/test_env_personal_account_flag.py  # 2 files already formatted
.venv/bin/python -m ruff check test/api/test_env_personal_account_flag.py  # All checks passed
git diff --check  # 无空白错误
```

- 新增 `test/api/test_env_personal_account_flag.py`：`1 passed`。
- 既有 `/api/v1/env` 测试 `test_env_exposes_app_runtime_enabled_anonymously`：通过。
- `test/api/test_route_login_guard.py::test_no_new_route_without_login_dependency`：**既有失败**，报出 19 条历史路由未在白名单中（如 `/api/v1/auth/*`、`/api/v1/oauth2/*`、`/api/v1/dsh/telemetry/events`）；本次改动未新增路由，与字段改动无关；同文件 `test_reported_report_temp_route_is_authenticated` 通过。
- `ruff check bisheng/api/v1/endpoints.py` 仍报 4 条 `RUF001`（无关行上的全角分号），在未改动的 `HEAD` 版本上同样报出；本 PR 新增行无 lint 问题。为保持改动聚焦，未顺带修改无关行。

未验证：本机没有后端与浏览器联调环境，链接的真实跳转、登录页注册切换与 `/api/v1/env` 实际返回 `personal_account_enabled` 的联调未做端到端实测；仅由单测覆盖「注册 + 个人账号双开关 / 字段缺失」四分支与「returnTo 写入」。

## 5. 已知限制

- 链接落到登录页后，用户仍需自己点登录页上的「没有账号？注册」才会展开注册表单；平台没有独立注册路由，无法深链到注册表单。
- `returnTo` 只在同标签页点击时写入（`onClick`）；右键「在新标签页打开」不会写入 returnTo，行为与页面已有的「登录」按钮一致。
- `appConfig.register` 与 `appConfig.personalAccountEnabled` 在 `/api/v1/env` 返回前为假值，链接会在配置加载完成后才出现。
- 后端未返回 `personal_account_enabled`（旧版本后端）时按 `false` 处理，不显示注册入口。
