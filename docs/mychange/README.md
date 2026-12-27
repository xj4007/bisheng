# 二开改动记录（mychange）

本目录记录三云Buddy 对上游 BISHENG 的二开改动，供后续合并上游时判断冲突怎么解。

## 命名

`NN-<slug>.md`，两位序号递增，本仓库内唯一：

| 文件 | 内容 |
|---|---|
| `01-brand-rebrand.md` | 品牌替换：BISHENG / 毕昇 → 三云Buddy |
| `02-personal-plan-roles.md` | 个人账号套餐角色（服务端） |
| `03-management-directory-scope-test-fix.md` | 成员编辑表单测试在无权限运行时环境下失败（服务端） |
| `04-personal-account-plan-role-menu.md` | 个人账号套餐角色最小菜单集（服务端） |
| `05-personal-account-bootstrap.md` | 个人账号幂等初始化脚本与运营清单（服务端） |
| `06-desktop-login-register-link.md` | 桌面端授权页注册入口、个人账号注册开关与授权文案去「企业」 |
| `07-personal-account-unconfigured-hint.md` | 个人账号套餐未配置提示（PR-D 服务端） |
| `08-personal-account-login-ux.md` | 个人账号：授权页切换账号（平台端） |
| `09-personal-account-login-return-ticket.md` | 个人账号：授权成功页回传一次性登录票据 |
| `10-brand-asset-cache-bust.md` | 品牌资产缓存版本（login-logo-small 换图后旧缓存不更新） |
| `11-personal-plan-groups.md` | 个人账号套餐适配上游 F030：菜单角色 + 同名套餐用户组（GROUP 额度与模型可见性） |
| `12-upstream-main-merge-adapt.md` | 合并上游 main：个人套餐用户组、未配置提示与 16149 文案适配（服务端） |

## 什么时候写

每开发一个新功能、做一次上游没有的改造或修复，**在同一个 PR 里**新增一份。纯上游同步（`main` 合并 `upstream/main`）不需要写。

## 每份至少包含

1. **改了什么**：按层列出文件与改动点（后端 / platform / client / assets / 构建脚本）
2. **为什么**：二开需求与约束
3. **上游耦合点**：哪些文件上游也在改；冲突时保留哪边、如何判断
4. **合并后的验证**：命令、预期结果、无法自动验证的部分
5. **已知限制**

## 分支模型

- `main`：纯上游镜像，只同步上游，不承载二开提交
- `sanyun-main`：二开集成分支，所有二开改动先合入这里
- `feat/*`、`fix/*`：从 `sanyun-main` 拉出，PR 合回 `sanyun-main`

完整流程（含上游更新命令）见仓库根 [`AGENTS.md`](../AGENTS.md) §0。
