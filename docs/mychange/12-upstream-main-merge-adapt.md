# 12 合并上游 main（300c54d83）：个人套餐用户组与未配置提示适配（服务端）

## 改了什么

把 `main`（纯上游镜像，已合并 `upstream/main`）合入 `sanyun-main`。上游把积分策略主体从 ROLE 改为 GROUP（提交说明里的 F030），个人账号相关代码随之适配，方案与细节见 `11-personal-plan-groups.md`；其余合并适配如下。

| 文件 | 改动 |
|---|---|
| `src/backend/bisheng/user/domain/services/personal_account.py` | 注册上下文新增 `group_id`，按「个人租户 + 与套餐角色同名」的用户组落库，缺失则 fail-closed（`PersonalAccountConfigError`）；新增 `sync_personal_plan_group_membership`（角色绑定事务内保证恰好一个非管理员 `UserGroup` 行）与 `backfill_personal_plan_group_memberships`（存量分页回填，支持 dry-run）；`read_personal_plan_unconfigured` 的额度规则条件加 `subject_type == "GROUP"` |
| `src/backend/bisheng/user/domain/repositories/policy_binding_repository.py`、`src/backend/bisheng/user/domain/services/user.py` | 角色写入后同步用户组成员；注册传入 `group_ids` |
| `src/backend/scripts/personal_account_bootstrap.py` | 新增 `_ensure_plan_groups`（同名用户组，幂等），积分与可见性策略写 `PolicySubject(kind="GROUP", id=group_id)`，新增 `--backfill-members`；复用 `PERSONAL_PLAN_MINIMAL_MENUS` |
| `src/backend/bisheng/core/config/personal_account.py` | 注释补充「同名套餐用户组 + GROUP 额度规则」前置条件 |
| `src/backend/bisheng/dsh/api/endpoints/models.py` | `models_unconfigured` 仅在 `settings.personal_account.enabled` 时附加，异常只记 warning，不阻塞上游模型发现 |
| `src/backend/bisheng/common/errcode/app_factory.py` 与 9 个 `api_errors` 语言文件 | 16149 文案由上游的「请将毕昇桌面端升级到 1.3.1 或以上后使用此功能 / Upgrade BISHENG Desktop to 1.3.1 or later to use this feature」改为「请升级三云Buddy桌面端到最新版本后使用此功能 / Upgrade 三云Buddy Desktop to the latest version to use this feature」 |
| `src/backend/bisheng/dev_toolkit/guides/cloud-workbench-guide.md` | 上游新增的云端工作台指南：用户可见品牌 `BISHENG` → 三云Buddy；外部工具深链 `bisheng://workbench/...` / `bisheng-dev://` → `sanyunbuddy://workbench/...` / `sanyunbuddy-dev://`（内部标识 `.bisheng/`、`bisheng-app.yaml`、`bisheng_cloud_workbench`、`BISHENG_APP_*`、`X-BiSheng-*`、`bisheng skills` 保留） |
| `src/backend/bisheng/dsh/domain/schemas/settings.py`、`src/frontend/client/src/utils/dshLaunch.ts`、`src/frontend/platform/src/utils/dshLaunch.ts` | 桌面端启动地址默认值 `bisheng://login` → `sanyunbuddy://login`（桌面端已注册 `sanyunbuddy`/`sanyunbuddy-dev` 协议并保留旧协议兼容）；`settings.py` 与前端 `dshLaunch.test.ts` 断言同步 |
| `src/frontend/platform/src/contexts/locationContext.tsx` | 冲突残留清理，只保留上游 `uploadFileMaxSize: res.uploaded_files_maximum_size \|\| 200` |
| `src/frontend/platform/src/pages/DshLogin/dshLoginPage.test.tsx` | 跟随上游 `consumeLoginReturnTo()` → `readLoginReturn()` |
| 测试 | `src/backend/test/dsh/test_models_api.py`、`test_personal_plan_policy.py`、`test_personal_plan_switch_off.py`、`test_hosted_app_catalog.py`、`test_management_settings.py`，`src/backend/test/dev_toolkit/test_distribution_api.py`，`src/backend/test/user/test_personal_account_bootstrap_script.py`、`test_personal_account_registration.py`、`test_personal_plan_roles.py`，前端 `dshLaunch.test.ts` |
| 文档 | `docs/mychange/07-personal-account-unconfigured-hint.md`（未配置提示的判定条件）、`docs/mychange/11-personal-plan-groups.md`、`docs/mychange/README.md` |

## 为什么

上游把额度与可见性策略的主体从角色改成用户组后，二开的个人账号套餐（角色 + 菜单）必须同步建同名用户组并把策略挂在组上，否则个人账号注册会 fail-closed、套餐额度读不到。16149 的上游文案写死了毕昇 1.3.1，与三云Buddy 的版本号和品牌不符，改为不带版本号的提示。

## 与上游的耦合点及冲突处理

- 冲突 26 个文件，其中 `src/backend/bisheng/dsh/api/endpoints/models.py`、`dsh/domain/repositories/unified_policy.py`、`dsh/domain/schemas/unified_policy.py`、`src/frontend/platform/src/contexts/locationContext.tsx`、`src/frontend/platform/src/pages/DshLogin/dshLoginPage.test.tsx` 与二开逻辑相关：保留二开的 `models_unconfigured` 提示与 `readLoginReturn` 调用，接受上游的新字段与新结构。
- locales 冲突（`api_errors`、`shared`、`translation`）按「上游新增键保留、二开品牌文案保留」处理。
- `src/backend/test/department/test_management_directory_scope.py` 的冲突只取上游版本，二开 03 的修复已不需要（见该文件提交历史）。
- 以后合并上游时：保留注册时的 `group_id` fail-closed 校验、`sync_personal_plan_group_membership` 与 bootstrap 的 `_ensure_plan_groups`；上游若再调整策略主体，需要重新核对 `read_personal_plan_unconfigured` 的 `subject_type` 条件。

## 合并后的验证

```bash
cd src/backend && .venv/Scripts/python.exe <runner: 11 个相关测试文件>   # 1 failed, 117 passed
```

唯一失败是上游自带用例 `test/dsh/test_models_api.py::test_usage_selected_model_cannot_borrow_another_allowance`：`AttributeError: 'types.SimpleNamespace' object has no attribute 'monthly_token_limit'`（`models.py:248` 调 `apply_current_policy_limits(snapshot, policy, model_id=model_id)`，后者第 6 行读 `policy.monthly_token_limit`）。在上游树（`MERGE_HEAD` = `300c54d83`，独立 worktree）单跑同一用例得到同样的失败，说明与本次合并无关：上游选中模型时仍按共享额度投影，而用例的 stub 策略没有该字段、期望按模型投影（used 130 / limit 100）。本次未改上游这段逻辑。个人账号相关 7 个测试文件的明细见 `11-personal-plan-groups.md`。本次合并未新增前端构建产物改动。

## 已知限制

- 存量个人账号用户需要执行 `python -m scripts.personal_account_bootstrap --backfill-members`（或 dry-run 先看差异）才会有套餐用户组成员；未回填的用户 `read_personal_plan_unconfigured` 仍按未配置处理。
- 云端工作台指南（`dev_toolkit/guides/cloud-workbench-guide.md`）里的品牌文案与外部工具深链已替换为三云Buddy / `sanyunbuddy://`；指南里的内部标识（`.bisheng/`、`bisheng-app.yaml`、`bisheng_cloud_workbench`、`X-BiSheng-*`、`BISHENG_APP_*`、`bisheng skills`）按约定保留。
- `launch_url` 默认值改为 `sanyunbuddy://login`；已显式保存过 `bisheng://login` 的实例设置不会被覆盖，桌面端旧协议兼容分支仍可处理。
