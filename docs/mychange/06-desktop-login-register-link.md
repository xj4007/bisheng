# 06 · 桌面端授权页注册入口与授权文案去「企业」（platform 前端）

> 个人账号整改 PR-B：桌面端授权页（`/desktop-login`）未登录态补注册入口，授权文案去掉「企业」限定。

- 仓库：`bisheng`（服务端 / platform 前端）
- 分支：`feat/personal-account-pr-b-login-register` → `sanyun-main`
- 上游基线：`sanyun-main` @ `699dd8ebf`
- 记录时间：2026-12-16

## 1. 改了什么

| 层 | 文件 | 改动 |
|---|---|---|
| platform 页面 | `src/frontend/platform/src/pages/DshLogin/index.tsx` | ① 新增 `import { locationContext } from "@/contexts/locationContext"` 与 `const { appConfig } = useContext(locationContext)`；② 未登录分支（`authId && !user?.user_id`）在「登录」按钮后新增「没有账号？注册」链接：`<Button variant="link" asChild><a href={homeUrl} onClick={rememberDesktopLoginReturnTo}>{t("login.noAccountRegister")}</a></Button>`，仅在 `appConfig.register` 为真时渲染。 |
| platform 测试 | `src/frontend/platform/src/pages/DshLogin/dshLoginPage.test.tsx` | mock `@/contexts/locationContext`（`appConfig.register` 可切换），新增 2 个用例：开启注册时链接 `href="/"` 且点击后 `consumeLoginReturnTo()` 等于授权页完整 URL；关闭注册时不渲染该链接。 |
| platform 文案 | `src/frontend/platform/public/locales/zh-Hans/bs.json` | `dsh.authorizeHelp`、`dsh.authorize_without_tenant`、`dsh.authorizeWithDepartment`：「授权客户端使用企业模型」→「授权客户端使用平台模型」；`oauth2.scopes.dsh`：「访问企业桌面端模型与工作台能力」→「访问桌面端模型与工作台能力」。 |
| platform 文案 | `src/frontend/platform/public/locales/en-US/bs.json` | `oauth2.scopes.dsh`：`Access enterprise desktop model and workbench capabilities` → `Access desktop model and workbench capabilities`。 |
| platform 文案 | `src/frontend/platform/public/locales/ja/bs.json` | `oauth2.scopes.dsh`：`エンタープライズデスクトップのモデル・ワークベンチ機能へのアクセス` → `デスクトップのモデル・ワークベンチ機能へのアクセス`。 |
| 文档 | `docs/mychange/06-desktop-login-register-link.md` | 本文件。 |

未改：后端、client、桌面端仓库、任何接口/协议。

`en-US` / `ja` 的 `dsh.authorizeHelp`、`dsh.authorize_without_tenant`、`dsh.authorizeWithDepartment` 原文本来就不含 enterprise / 企業 字样，因此只改了 `oauth2.scopes.dsh`；三个语言的 key 集合不变（`pnpm check-i18n` 通过）。

## 2. 为什么

1. 个人账号没有企业租户，授权页写「授权客户端使用企业模型」会让人以为需要企业版；`oauth2.scopes.dsh` 是 OAuth 授权确认页展示给用户的 scope 说明，同样不该带「企业」限定。
2. 桌面端授权页未登录态原来只有「请先登录网页账号」+「登录」，个人用户没有自助注册入口。
3. 平台**没有** `/register` 路由：注册是登录页内的内联切换（`src/frontend/platform/src/pages/LoginPage/login.tsx:378-386`，条件 `!shouldUseLdap && appConfig.register`，`appConfig.register` 来自 `/api/v1/env` 的 `enable_registration`，见 `src/frontend/platform/src/contexts/locationContext.tsx:89`）。因此链接指向登录页 `homeUrl`（`import.meta.env.BASE_URL`），并在点击时调用 `rememberDesktopLoginReturnTo()` 把桌面端授权页完整 URL 写入 localStorage，登录/注册成功后由登录页 `consumeLoginReturnTo()` 跳回（`login.tsx:272-283`）。不在 `href` 里拼 `/register`。
4. 复用已有 i18n key `login.noAccountRegister`（三语已存在），不新增 key。

## 3. 上游耦合点与冲突处理

- `pages/DshLogin/index.tsx`、`pages/DshLogin/dshLoginPage.test.tsx`：上游若改动桌面端登录页结构，按 hunk 合并；本改动只新增一个条件渲染节点和一个 context 读取，冲突时保留上游结构、重新挂上注册链接即可。
- `public/locales/*/bs.json`：上游与二开都在改同一批文件，冲突时**逐 key 解决**，不要 `git checkout --theirs <file>`（会丢二开独有条目）；解完用 `node scripts/check-i18n.mjs` 校验 key 对齐。
- `contexts/locationContext.tsx`：只读取已有字段 `appConfig.register`，未改该文件。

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

- `pnpm --filter bisheng test src/pages/DshLogin/dshLoginPage.test.tsx`：`17 passed`（原 15 + 新增 2）
- `pnpm --filter bisheng lint`：`0 errors`，1 条既有 warning（`src/pages/KnowledgePage/components/BatchTagDraftDialog.tsx:58`，与本次改动无关）
- `pnpm --filter bisheng typecheck`：`1512 strict files`，全部通过
- `node scripts/check-i18n.mjs`：`OK — no new i18n drift`
- `git diff --check`：无空白错误

未验证：本机没有后端与浏览器联调环境，链接的真实跳转与登录页注册切换未做端到端实测；仅由单测覆盖「开启/关闭注册」与「returnTo 写入」。

## 5. 已知限制

- 链接落到登录页后，用户仍需自己点登录页上的「没有账号？注册」才会展开注册表单；平台没有独立注册路由，无法深链到注册表单。
- `returnTo` 只在同标签页点击时写入（`onClick`）；右键「在新标签页打开」不会写入 returnTo，行为与页面已有的「登录」按钮一致。
- `appConfig.register` 在 `/api/v1/env` 返回前为假值，链接会在配置加载完成后才出现。
