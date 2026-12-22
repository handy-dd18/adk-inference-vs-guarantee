#!/usr/bin/env bash
# CI 相当の確認。1つでも失敗したら止まる。
set -euo pipefail
cd "$(dirname "$0")"
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest -q
