# 検証結果 (2026-12-22)

環境: Linux (WSL2) / Python 3.12.13 / google-adk 2.17.1 / pytest 9.2.0 / ruff 0.17.8

## CI相当コマンド

| コマンド | 結果 |
|---|---|
| `uv run ruff check --ignore-noqa .` | All checks passed! |
| `uv run ruff format --check .` | 6 files already formatted |
| `uv run pytest -v` | 42 passed in 0.94s |

`--ignore-noqa` により、`# noqa` での BLE001 / S110 / S112 の回避も検出する。

## 要件とテストの対応 (tests/test_order_agent.py)

| 要件 | テスト |
|---|---|
| 所有者境界 | `test_tool_schemas_do_not_expose_user_id`, `test_user_id_supplied_by_llm_is_ignored`, `test_other_users_order_is_indistinguishable_from_missing`, `test_missing_authentication_is_an_error` |
| 状態遷移 | `test_cancellable_statuses_are_explicit`, `test_cancel_from_allowed_status`, `test_cancel_from_disallowed_status`, `test_cancel_twice_is_rejected` |
| 引数範囲 | `test_limit_boundaries_are_accepted`, `test_invalid_limit_is_blocked_before_execution`, `test_other_invalid_search_args_are_blocked`, `test_invalid_order_id_is_blocked_before_confirmation` |
| ループ上限 | `test_sequential_calls_over_limit_are_blocked`, `test_parallel_calls_over_limit_are_blocked`, `test_limit_resets_on_next_turn`, `test_model_that_ignores_limit_error_is_stopped` |
| 確認ゲート | `test_cancel_does_not_run_until_confirmed`, `test_rejected_confirmation_does_not_cancel`, `test_read_only_tools_do_not_ask_for_confirmation` |
| 例外・trace | `test_exception_becomes_structured_error_and_is_traced`, `test_returned_errors_are_traced`, `test_unknown_tool_is_structured_error` |
| lint | `test_ruff_config_rejects_broad_and_swallowed_exceptions` |

## ガードを壊したときにテストが落ちるかの確認

一時コピーでガードを1つずつ無効化して実行した結果。

| 壊した箇所 | 結果 |
|---|---|
| 所有者チェック (get / cancel) | 2 failed |
| 所有者チェック (search) | 2 failed |
| 状態遷移チェック | 3 failed |
| limit上限を21に変更 | 7 failed |
| ツール呼び出し上限 | 2 failed |
| 暴走ターンの打ち切り | 1 failed |
| `require_confirmation` | 2 failed |
| 例外ハンドラ | 4 failed |
| traceへの例外記録 | 3 failed |

## 未検証

実際のGeminiモデルとの対話 (APIキーが必要)。
