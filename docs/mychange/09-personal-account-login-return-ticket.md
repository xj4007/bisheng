# 09 个人账号：授权成功页回传一次性登录票据

## 改了什么

- `src/frontend/platform/src/utils/dshLaunch.ts`
  - `dshLaunchUrl(base, identityTicket?)` 在保留原有 `server` 参数基础上，可附带 `identity_ticket`（`URLSearchParams.set`）。
  - 不传票据时输出与原来完全一致；`parseDshLaunchBase` 的安全校验不变。
- `src/frontend/platform/src/pages/DshLogin/index.tsx`
  - 授权成功（`flow.status === 'issued'`）时「返回客户端」按钮调用 `dshLaunchUrl(config.launch_url, flow.authorization?.identity_ticket)`。
- `src/frontend/platform/src/utils/dshLaunch.test.ts`、`src/frontend/platform/src/pages/DshLogin/dshLoginPage.test.tsx`
  - 补带 `identity_ticket` 的 URL 生成与按钮行为断言。

## 为什么

Chrome 154 的 Private Network Access 策略会阻止公开 HTTP 页面（当前测试环境 `http://36.134.37.238:9007`）对 `127.0.0.1` 发起 fetch/iframe 子资源请求，DshLogin 页隐藏的 callback iframe 无法到达桌面端本地回调服务（实测 callback 端口无请求、后端无 `/api/v1/dsh/token`）。「返回客户端」按钮原来只通过自定义协议携带 `server`，桌面端此时没有可用于兑换登录的票据，只能停在「等待浏览器授权…」。

平台已经在成功页展示了同一份一次性 `identity_ticket` 供手动兜底；把该票据随自定义协议 URL 交给桌面端，重新使用已有的手动兑换路径即可在不依赖浏览器访问 loopback 的前提下完成登录。

## 与上游的耦合点及冲突处理

- 不改后端 token/授权协议，仅扩展平台 `DshLogin` 成功页与 `dshLaunchUrl` 的返回深链参数。
- 复用 `flow.authorization.identity_ticket`（原本已在页面手动兜底中展示）和现有 `server` 校验；无票据时行为不变。
- 上游若重构成功页按钮或 `dshLaunchUrl` 签名，保留「`server` + 可选 `identity_ticket`」以及票据来自当前 `authorization` 的语义。

## 合并后的验证命令

在 `src/frontend/platform/` 下：

```bash
node node_modules/vitest/vitest.mjs run src/pages/DshLogin/dshLoginPage.test.tsx src/utils/dshLaunch.test.ts --reporter=dot
..\node_modules\.bin\tsc-strict.cmd
..\node_modules\.bin\eslint.cmd . --suppressions-location eslint-suppressions.json
```

在 `src/frontend/` 下：

```bash
node scripts/check-i18n.mjs
```

## 已知限制

- 票据会短暂出现在自定义协议 URL 与浏览器成功页 DOM 中；它是 60 秒一次性票据，桌面端兑换后失效，但若系统/浏览器记录 URL，可能留下历史痕迹。
- 仅当桌面端处于等待本次浏览器授权的状态时才会自动兑换；过期或已连接时不会重新登录。
- 未改 HttpOnly 登录态、平台服务端或注册流程；未验证 HTTPS 部署下 iframe 与深链同时到达的竞态（本轮测试环境为 HTTP，iframe 被 PNA 拦截）。
