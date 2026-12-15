# 03 · 成员编辑表单测试在无权限运行时环境下失败（服务端 bisheng）

> 记录 `Tenant Context Quality / admission-contract` 这个 CI job 在 `sanyun-main` 基线上就失败的那一个用例的修复。

- 仓库：`bisheng`（服务端）
- 分支：`fix/management-directory-scope-fga-context` → `sanyun-main`
- 上游基线：`main` @ `9c013fe46`（3.1.0），`sanyun-main` @ `bd5363343`
- 记录时间：2026-12-15

## 0. 一句话原则

**只给测试补上"权限权威"的答案，不动生产代码。** 生产里 `force_refresh` 的 fail-closed 语义是安全设计，不放宽。

## 1. 改了什么

| 文件 | 改动 |
|---|---|
| `src/backend/test/department/test_management_directory_scope.py:278-291` | `test_foreign_affiliation_form_cannot_apply_a_context_role` 增加一处 `monkeypatch`：`bisheng.permission.application.get_permission_relation_api` → `AsyncMock(return_value=SimpleNamespace(check=AsyncMock(return_value=False)))`，即"目标用户不是全局超管"。断言一个字未改。 |

未改：任何 `bisheng/` 生产代码、fixture、workflow。

## 2. 为什么

CI job `Tenant Context Quality / admission-contract`（`.github/workflows/tenant-context-quality.yml`，跑 9 个测试文件）在**不含本分支改动的 `sanyun-main` 基线上**同样是红的：

```
FAILED test/department/test_management_directory_scope.py::test_foreign_affiliation_form_cannot_apply_a_context_role
  bisheng.common.errcode.admin_scope.AdminScopeUnavailableError: A valid management tenant could not be determined
1 failed, 77 passed
```

链路：

1. 测试先 `delete(UserRole).where(UserRole.role_id == 1)`，把目标用户 77 的 AdminRole 绑定删掉。
2. `aget_member_edit_form` → `_require_editable_member_target`（`src/backend/bisheng/department/domain/services/department_service.py:130-136`）：`_ADMIN_ROLE_ID in role_ids` 为假，于是必须问权限权威 `_check_is_global_super(77, role_ids=…, force_refresh=True)`（`src/backend/bisheng/utils/http_middleware.py:281-353`）。
3. 测试环境没有注册 `permission_runtime` 上下文（`app_context.async_get_instance` 抛 `KeyError: "Context 'permission_runtime' not found"`），旧 RBAC 回退也说不是管理员 → `force_refresh and not is_super and qualification_error` → **按设计**抛 `AdminScopeUnavailableError`。

该 fail-closed 行为本身有专门覆盖：`src/backend/test/admin/test_current_super_qualification.py::test_unknown_qualification_rejects_without_replacing_positive_cache`。生产环境有权限运行时，FGA 对普通用户回答 `False`，不会抛错。

上游时间线（两者都在 `origin/main` 内，属上游自身问题）：测试与 workflow 来自 `e084a5732`（2026-11-14）；`force_refresh=True` 来自 `8610412a6`（2026-12-07）。

## 3. 上游耦合点与冲突处理

- 只改一个上游测试文件，耦合面极小。
- 上游若自己修了这个用例（给 fixture 注册运行时，或同样打桩），冲突时**以上游为准**，丢掉本文件的 `monkeypatch` 即可——它不改变任何断言。
- 上游若改动 `_require_editable_member_target` 的 `force_refresh` 语义，本改动同样可丢弃。
- **不要**为了让 CI 变绿去改生产守卫（去掉 `force_refresh`、或把"未知"当"非超管"），那是安全语义。

## 4. 合并后的验证

```bash
cd src/backend
uv sync --frozen
uv run pytest -q \
  test/admin/test_request_scope_registry.py \
  test/admin/test_request_scope_admission.py \
  test/admin/test_request_scope_bootstrap.py \
  test/admin/test_gateway_scope.py \
  test/permission/test_management_target_boundary.py \
  test/department/test_management_directory_scope.py \
  test/tenant/test_context_preflight.py \
  test/tenant/test_durable_task_scope.py \
  test/workflow/test_variable_tenant_boundary.py
```

预期：`78 passed`（修复前 `1 failed, 77 passed`）。

已实测（2026-12-15，Windows，CPython 3.11.15，`uv sync --frozen --python 3.11`）：

- 上述 9 文件：`78 passed`
- 单文件 `test/department/test_management_directory_scope.py`：修复前 `1 failed, 18 passed` → 修复后 `19 passed`
- `ruff format --check` + `ruff check`：通过

## 5. 已知限制

- 打桩只提供"目标用户不是全局超管"这一前提，不验证真实 FGA；真实判定由 `test/admin/test_current_super_qualification.py` 与 `test/permission/` 下的用例覆盖。
- 序号用 03：`02-personal-plan-roles.md` 由 PR #4 占用（尚未合入 `sanyun-main`）。若 PR #4 最终未合入，本文件改名为 `02-…`。
