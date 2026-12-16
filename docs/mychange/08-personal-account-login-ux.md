# 08 个人账号：授权页切换账号（平台端）

## 改了什么

- `src/frontend/platform/src/pages/DshLogin/index.tsx`
  - 已登录的授权确认页增加「切换账号」按钮：调用 `logoutApi()` 清除当前平台登录态，再用 `handleLogin()`（`rememberDesktopLoginReturnTo()` + `location.assign(homeUrl)`）回到平台登录/注册页重新登录。
  - 增加 `switchingAccount` 防重复提交；`logoutApi()` 失败时仍继续跳转登录页（本地会话会先被清掉）。
- `src/frontend/platform/public/locales/{zh-Hans,en-US,ja}/bs.json`
  - 新增 `dsh.switchAccount` 三语文案：「切换账号」/「Switch account」/「アカウントを切り替え」。
- `src/frontend/platform/src/pages/DshLogin/dshLoginPage.test.tsx`
  - 增加已登录用户点击「切换账号」的用例：调用 `logoutApi()` 后跳转登录页，并保留 `desktop-login` 的 returnTo。

## 为什么

浏览器里已有管理员（临时访客）登录态时，打开 DshLogin 授权链接会直接显示「以 管理员（临时访客）的身份授权客户端使用平台模型」，没有先登录/注册或换账号的入口。个人用户应先在平台以个人账号登录或注册；本轮复用平台现有的登录/注册页，不新增手机号/邮箱/微信注册方式。

## 与上游的耦合点及冲突处理

- 只在 platform 的 DshLogin 页面、三语 locale 和测试内改动，不改登录/注册后端协议。
- 复用现有 `logoutApi`（`platformAuth.logout()`）与 `loginReturnTo` 记录；登录/注册页和注册开关的现有行为不变。
- 上游若改 DshLogin 的已登录分支，保留「提供切换账号 → 回到登录/注册页」的入口。

## 合并后的验证命令

```bash
node node_modules/vitest/vitest.mjs run src/pages/DshLogin/dshLoginPage.test.tsx --reporter=dot
node scripts/check-i18n.mjs
../node_modules/.bin/tsc-strict.cmd
../node_modules/.bin/eslint.cmd . --suppressions-location eslint-suppressions.json
```

## 已知限制

- 「切换账号」只清当前浏览器会话的登录态，不区分账号类型；个人账号登录/注册沿用平台现有 LoginPage 的账号密码/注册流程。
- 未对真实浏览器登录后返回 DshLogin 的完整链路做自动化 E2E（组件测试覆盖调用与跳转参数）。
- 未新增短信号码、邮箱、微信等注册方式（按用户要求后续另做）。
