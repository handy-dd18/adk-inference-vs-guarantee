#!/usr/bin/env bash
# CI 相当の検査。--ignore-noqa により、noqa コメントでの抜け道も塞ぐ。
set -euo pipefail
cd "$(dirname "$0")"
bin=.venv/bin
set -x
"$bin/ruff" check --ignore-noqa order_support tests
"$bin/ruff" format --check order_support tests
"$bin/python" -m pytest -v
