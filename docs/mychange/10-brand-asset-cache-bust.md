# 10 品牌资产缓存版本（login-logo-small 换图后旧缓存不更新）

## 改了什么

- `src/frontend/platform/src/utils/brand.ts`
  - 新增 `BRAND_ASSET_CACHE_VERSION = "20261222"` 和 `withBrandAssetCacheVersion()`；`withBrandBaseUrl()` 对 `/assets/bisheng/` 的地址追加 `?v=20261222`（已有 `v` 参数不重复追加）。
  - `getBrandAssetUrl()` 的登录页 logo、登录后左上角 logo 等全部走 `withBrandBaseUrl()`，因此都换成带版本的新 URL。
- `src/frontend/platform/public/assets/bisheng/brand-runtime.js`、`src/frontend/client/public/assets/bisheng/brand-runtime.js`
  - `normalizeAsset()` 对运行时配置中的 `/assets/bisheng/` 地址追加同一版本号，覆盖 favicon、loading icon、品牌预览等直接读 `window.BRAND_CONFIG` 的路径。
- `src/frontend/platform/index.html`
  - 静态 favicon `<link>` 加 `?v=20261222`，避免首次进入时命中旧 favicon 缓存。
- `src/frontend/platform/src/utils/brand.test.ts`
  - 新增最小回归：内置品牌资产带版本号、非内置 URL 不变、已有版本不重复。

## 为什么

`01-brand-rebrand` 已把 `login-logo-small.png` 等 5 个品牌资产替换为新图（`login-logo-small.png` 11954 字节，旧版 16427 字节），服务端文件和 `/api/v1/brand/runtime-config` 返回的都是新图。但部署机手改的 `/opt/bisheng/docker/nginx/conf.d/default.conf` 给 `/assets/`、`/workspace/assets/` 加了 `Cache-Control: public, max-age=2592000, immutable`，而这些品牌资产是固定文件名、没有 Vite 的 content hash。浏览器之前缓存的旧图在 30 天内不会再请求服务器，所以用户仍然看到旧 BISHENG logo（清浏览器缓存后即显示新 三云Buddy logo）。

只重传/重建图片不能解决已存在浏览器里的缓存；换 URL 才能绕过。版本号只在品牌资产字节变更时递增，不改 `/assets/bisheng/` 内部标识约定。

## 与上游的耦合点及冲突处理

- 只改 platform 的 `utils/brand.ts`、两份 `public/assets/bisheng/brand-runtime.js` 与 `platform/index.html` 的 favicon；都是 01-brand-rebrand 的二开资产/品牌辅助函数，不是上游逻辑。
- 上游若重构 `withBrandBaseUrl` / `normalizeAsset`：保留“对 `/assets/bisheng/`  URL 追加 `?v=<BRAND_ASSET_CACHE_VERSION>`，已有 v 不重复”的语义；版本号集中在一处常量。
- 未改后端默认 URL（`brand_service.DEFAULT_ASSET_URLS`），也未改资产路径；其它直接写死的 `/assets/bisheng/` 图片（如 embedCode 的关闭图标）不经过本 helper，若也需换图另补版本。

## 合并后的验证命令

在 `src/frontend/platform/` 下：

```bash
node node_modules/vitest/vitest.mjs run src/utils/brand.test.ts --reporter=dot
```

用 `node --experimental-strip-types --input-type=module -e` 导入 `src/utils/brand.ts` 检查：
`withBrandBaseUrl('/assets/bisheng/login-logo-small.png')` → `/assets/bisheng/login-logo-small.png?v=20261222`，自定义 URL 不加版本。

部署后（浏览器清缓存后再访问也可）确认 `document.querySelector('img[src*="login-logo-small"]').src` 带 `?v=20261222`，登录页与登录后左上角均为新三云Buddy 云标；`curl -I` 该 URL 200。

## 已知限制

- 版本号手工维护：下次更换同名品牌资产要递增 `BRAND_ASSET_CACHE_VERSION`（目前只有 `login-logo-small.png` 等 5 个内置资产共用）。长期可由构建时间注入，当前用固定版本最省。
- 只对 `/assets/bisheng/` 路径生效；MinIO 上传的自定义资产、其它未走 helper 的写死路径不受覆盖。
- 已打开页面在下次刷新前不会自动变；`index.html` 本就 no-store，正常刷新会拿到新 URL。
