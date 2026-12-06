# 01 · 品牌替换改动说明（服务端 bisheng）

> 本文记录把服务端用户可见品牌从 **BISHENG / 毕昇** 改为 **三云Buddy** 的全部改动，供后续合并上游 `main` 时判断冲突怎么解。
>
> - 仓库：`bisheng`（服务端）
> - 分支：`feat/sanyunbuddy-brand` → `sanyun-main`（PR #1）
> - 提交：`d648773c6`（89 文件，+211/−175）
> - 上游基线：`main` @ `45d51b527`
> - 记录时间：2026-12-06

## 0. 一句话原则

**只改用户可见的品牌展示，不动任何内部标识；合并上游时以上游逻辑为准，把品牌值重新贴回去。**

## 1. 品牌值与资产规格

| 项 | 值 | 定义位置 |
|---|---|---|
| 品牌名（中/英同形） | `三云Buddy` | `src/backend/bisheng/brand/domain/schemas/brand_schema.py` |
| 品牌蓝 | `#395BF8`（rgb 57,91,248） | 品牌资产 |
| 图标牌底色 | `#161616` | 品牌资产 |
| 字标黑 | `#1D1D1D` | 品牌资产 |
| 登录页大图 | 浅色：品牌蓝渐变（B 方案）；深色：近黑（C 方案） | `login-logo-big.png` / `login-logo-dark.png` |

### 必须保留的内部标识（不要跟着改）

| 类别 | 示例 |
|---|---|
| Python 包 / 命名空间 | `bisheng`、`bisheng.*`、`@bisheng/*` |
| 环境变量 | `BISHENG_*` |
| 资产路径 | `/assets/bisheng/...`、`build/bisheng-*` |
| 协议头 | `X-BiSheng-Access-Token` |
| 数据库名 / 部署名 | `bisheng` |
| 上游开源署名 | README、LICENSE、third-party notices、`.claude/skills`、根 `AGENTS.md` 中的上游引用 |

## 2. 改动清单（按层）

### 2.1 后端默认值与文案

| 文件 | 改了什么 |
|---|---|
| `src/backend/bisheng/brand/domain/schemas/brand_schema.py:54,:66` | `BrandConfig` / `BrandConfigUpdate` 的 `brandName` 默认值改为 `BrandText(zh="三云Buddy", en="三云Buddy")`。**接口字段、`/runtime-config` 协议未变** |
| `src/backend/bisheng/oauth2_provider/domain/repositories/client.py:78-79` | 内置 OAuth 客户端默认 `client_name` / `description` 换新名（管理端 OAuth 列表与授权页会显示） |
| `src/backend/bisheng/dsh/domain/services/authorization.py:44,:110` | dsh 授权回退 client_name |
| `src/backend/bisheng/dsh/api/endpoints/identity.py:57` | 默认 client_name |
| `src/backend/bisheng/dsh/domain/services/capability_catalog.py:102` | provider 展示值 |
| `src/backend/bisheng/common/errcode/channel.py:4-11` | 19001 / 19002 默认错误文案里的旧品牌（前端另有同名 i18n 兜底） |
| `src/backend/bisheng/core/prompts/yaml/knowledge_space.yaml:10` | 提示词中的品牌名 |
| `src/backend/bisheng/database/data/template.json`（12 处） | 示例应用模板文案 |
| `src/backend/bisheng/dev_toolkit/guides/*.md`、`skills/**` | 给 Agent 的指南与技能提示词 |
| `examples/apps/form-survey/{README.md,bisheng-app.yaml,main.py}` | 示例应用 |
| `scripts/deploy.sh:68` | 运维 banner `BiSheng 运维管理脚本` |

### 2.2 CLI（含分发制品）

| 文件 | 改了什么 |
|---|---|
| `src/bisheng-cli/bisheng_cli/cli.py:86` | `--help` 描述 |
| `src/bisheng-cli/bisheng_cli/agent_skills.py:225-227` | 生成到用户项目的 AGENTS.md 段落 |
| `src/bisheng-cli/bisheng_cli/__init__.py`、`pyproject.toml`、`README.md` | 版本/描述文案 |
| `src/backend/bisheng/dev_toolkit/artifacts/bisheng_cli-3.0.0.post3-py3-none-any.whl` | **重新打包**的 wheel（95940B，sha256 `d86bcf8f…`） |
| `src/backend/bisheng/dev_toolkit/artifacts/manifest.json` | wheel 的 sha256 同步 |

> wheel 不要手改内容，用仓库脚本重新生成：`scripts/pack_cli_wheel.sh`，再同步 manifest。

### 2.3 前端 platform（管理/搭建端）

| 文件 | 改了什么 |
|---|---|
| `src/frontend/platform/index.html:21` | `<title>三云Buddy</title>` |
| `src/frontend/platform/public/locales/*/bs.json` | 手维护文案：登录、OAuth 授权、上传说明、`BISHENG · 企业能力` eyebrow 等 |
| `src/frontend/platform/public/locales/*/{api_errors,shared}.json` | **生成物**（见 §3） |
| `src/frontend/platform/src/i18n.js:74-75` | `bisheng` / `bishengZh` 兜底改读 `brandDefaults.json` |
| `src/frontend/platform/src/locales/brandDefaults.{ts,json}` | 新增：`DEFAULT_BRAND_NAME = { zh, en }` |
| `src/frontend/platform/src/pages/SystemPage/theme/brandTypes.ts:10` | 品牌设置页默认值改读常量 |
| `src/frontend/platform/src/pages/SystemPage/theme/BrandPreviewPanel.tsx:110/153/204` | 三处 `|| "BISHENG"` 兜底改常量 |
| `src/frontend/platform/src/components/bs-comp/apiComponent/ApiWorkflowEvents.tsx:13` | `t('bisheng') === '三云Buddy'` 分支哨兵 |
| `src/frontend/platform/src/pages/BuildPage/flow/FlowNode/index.tsx:257` | 同上，比较值随默认品牌名更新 |
| `src/frontend/platform/src/App.css` | 水印 `content: "三云Buddy"` |
| `src/frontend/platform/public/tutorial/hosted-app.html` | 教程页写死的品牌名与 `alt` |

### 2.4 前端 client（终端用户端）

| 文件 | 改了什么 |
|---|---|
| `src/frontend/client/src/locales/*/translation.json` | 手维护文案（"由毕昇提供"、"BISHENG 提供的邀请码"、eyebrow 等） |
| `src/frontend/client/src/locales/*/{api_errors.gen,shared.gen}.json` | **生成物**（见 §3） |
| `src/frontend/client/src/locales/defaultBrand.ts` | 新增：从 `shared.gen.json` 读 `defaultBrandName` |
| `src/frontend/client/src/locales/i18n.ts:71-72` | `bisheng` / `bishengZh` 兜底改常量 |
| `src/frontend/client/src/components/Auth/AuthLayout.tsx:68` | logo `alt` 兜底 |
| `src/frontend/client/src/api/chat/data-service.ts:270` | `appTitle` 兜底 |
| `src/frontend/client/src/layouts/WorkbenchSidebar/WorkbenchSidebar.tsx:22` | `DEFAULT_BRAND_NAME` |
| 测试文件 | `artifactUtils.test.ts`、`WorkbenchSidebar.mobile.test.tsx`、`PersonalTokenDialog.test.tsx`、`KnowledgeHomePage.test.tsx`、`catalog.test.ts` 中的品牌断言 |

### 2.5 i18n 源（SSOT）

| 文件 | 改了什么 |
|---|---|
| `src/frontend/packages/locales/src/shared/{zh-Hans,en,ja}.json` | 新增 `defaultBrandName: "三云Buddy"`；`emptyDescription` 品牌名替换 |
| `src/frontend/packages/locales/src/api_errors/{zh-Hans,en,ja}.json` | 19001 / 19002 / 11090 文案 |

### 2.6 品牌资产（15 个槽位）

`src/frontend/platform/public/assets/bisheng/` 与 `src/frontend/client/public/assets/bisheng/` 下同名：

`favicon.ico`、`login-logo-big.png`、`login-logo-dark.png`、`login-logo-small.png`、`logo-small-dark.png`、`logo.jpeg`、`loading.svg`（platform 7 个 + client 7 个），另加 client 独有 `logo-mark.svg`。

> 容器格式与扩展名不一致是**刻意兼容上游**，不要"修正"：
> - `favicon.ico` 内部其实是 PNG 48×48
> - `login-logo-big.png` 内部其实是 JPEG RGB 840×1408
> - `login-logo-small.png` 为 PNG RGB 410×120
>
> 完整母版与规格见 `tmp/brand/ASSETS.md`（不随仓库提交）。

## 3. i18n 生成物机制（最容易解错的地方）

**生成物禁止手改。** 源文件在 `src/frontend/packages/locales/src/{shared,api_errors}/<lang>.json`，用脚本编译：

```bash
# 仓库根目录
node src/frontend/packages/locales/scripts/build.mjs           # 写入
node src/frontend/packages/locales/scripts/build.mjs --check   # CI 门禁，过期则 exit 1

# 或在 src/frontend 下
pnpm locales:build
pnpm locales:check
pnpm check-i18n
```

生成目标：

- `src/frontend/platform/public/locales/{zh-Hans,en-US,ja}/{api_errors,shared}.json`
- `src/frontend/client/src/locales/{zh-Hans,en,ja}/{api_errors.gen,shared.gen}.json`

合并上游时：**先解源文件冲突 → 再重跑 build.mjs → 生成物直接提交新结果**，不要手工合并生成物。

## 4. 合并上游冲突处理手册

### 4.1 流程

```bash
# 1) 只在 main 上同步上游，保持 main 纯净
git fetch upstream
git checkout main && git merge upstream/main

# 2) 回到集成分支合并 main
git checkout sanyun-main && git merge main
```

### 4.2 按冲突类型处理

| 冲突位置 | 处理方式 |
|---|---|
| `brand_schema.py` 默认值 | 采用上游新结构/新字段，`brandName` 默认值改为 `三云Buddy` |
| 其他后端品牌字面量（OAuth 默认名、CLI 文案、示例、banner） | 采用上游代码，把展示文案换回 `三云Buddy`；函数签名/参数一律以上游为准 |
| i18n **源** JSON | 逐 key 合并：上游新增的 key 全保留，品牌相关 value 换成 `三云Buddy`。**禁止 `git checkout --theirs <file>`**（会丢掉自己一侧独有的 key） |
| i18n **生成物** | 不解冲突：先取上游或重生成，再跑 `build.mjs` 覆盖，最后 `--check` |
| 品牌图片（二进制） | 一律保留我方（ours）。上游更新的是 BISHENG 的 logo，对我们无意义 |
| `index.html` / `App.css` / 教程页 | 保留上游结构，只把品牌字面量换回 `三云Buddy` |
| 后端测试断言 | 品牌断言改 `三云Buddy`；行为契约断言以上游新期望为准 |
| wheel / manifest | 若上游改了 CLI 文案，按上游代码重新打包 wheel，再更新 manifest sha256 |

### 4.3 判断"这个 BISHENG 要不要改"

```bash
git grep -n -I -E 'BISHENG|毕昇|BiSheng' -- \
  src/backend src/frontend/platform/src src/frontend/client/src \
  src/frontend/platform/public src/frontend/client/public \
  src/bisheng-cli examples scripts
```

分类规则：

1. **内部标识**（包名、路径、环境变量、协议头、DB 名）→ 保留。
2. **用户可见文案**（页面、报错、帮助、提示词、示例）→ 改 `三云Buddy`。
3. **测试 fixture / 注释** → 可保留；断言用户可见值的要改。
4. **上游文档 / 署名** → 保留。

## 5. 合并后验证

```bash
# i18n：源与生成物一致 + 三语 key 对齐
node src/frontend/packages/locales/scripts/build.mjs --check
cd src/frontend && node scripts/check-i18n.mjs

# Python 语法
python -m py_compile <改动过的 .py>

# 所有改动 JSON 可解析
python - <<'PY'
import json,glob
for f in glob.glob('src/**/*.json', recursive=True): json.load(open(f, encoding='utf-8'))
PY

# 残留巡检（见 §4.3）
```

装了依赖时可补跑：`pytest`（后端）、`pnpm lint` / `pnpm typecheck`（前端）。

## 6. 已知限制

- **存量数据库优先**：DB 里已有 `brand_config` 时运行期优先于新默认值，升级后需在「系统设置 → 品牌自定义」把品牌名改一次；没有迁移脚本。
- `login-logo-big.png` 的扩展名与内部编码不一致是上游历史行为，不要转码。
- 品牌名被当作"是否改过品牌"的哨兵参与比较（`t('bisheng') === '三云Buddy'`），上游若改默认品牌逻辑，这两处要一起看。

## 7. 变更记录

| 日期 | 内容 |
|---|---|
| 2026-12-06 | 初始版本：品牌 BISHENG/毕昇 → 三云Buddy，提交 `d648773c6` |
