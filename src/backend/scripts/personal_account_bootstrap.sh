#!/bin/bash
# Personal-account bootstrap (see docs/mychange/05-personal-account-bootstrap.md).
# Run from src/backend with the same config as the API; reruns are idempotent.
#
# Usage:
#   bash scripts/personal_account_bootstrap.sh --operator-user-id 1 \
#     --tenant-name "个人用户" --parent-department-id 2 --department-name "个人用户" \
#     --plan personal-free=10 --plan personal-pro=500 --plan personal-ultra=2000 \
#     --visible-model 1=everyone --shared-provider-id 4
set -e

export PYTHONPATH="./"
export config="${config:-config.yaml}"

if [ -x ".venv/bin/python" ]; then
    PYTHON_BIN=".venv/bin/python"
elif command -v python >/dev/null 2>&1; then
    PYTHON_BIN="$(command -v python)"
elif command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN="$(command -v python3)"
else
    echo "Python interpreter not found." >&2
    exit 1
fi

"${PYTHON_BIN}" scripts/personal_account_bootstrap.py "$@"
