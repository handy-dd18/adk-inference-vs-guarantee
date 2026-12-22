# Contract: ツール

モデルに公開するツールは次の 2 つだけである。利用者 ID は引数にせず、`tool_context.user_id` から得る。結果は必ず `status` を持つ辞書とし、例外をモデルに渡さない。注文番号は、前後の空白を除き、大文字にそろえて比べる。

## `search_orders`

| 引数 | 型 | 既定 | 説明 |
|---|---|---|---|
| `order_id` | `str \| None` | `None` | 注文番号 |
| `status` | `str \| None` | `None` | `received` / `preparing` / `shipped` / `delivered` / `cancelled` |
| `limit` | `int` | `10` | 件数。1 以上。20 を超えると 20 にする |

両方の条件を指定した場合は、両方を満たす注文を返す。

| `status` | 追加の項目 | 条件 | ログ |
|---|---|---|---|
| `ok` | `orders`、`has_more`、`limit_applied` | 1 件以上ある | `success` |
| `not_found` | なし | 0 件。他人の注文番号も同じ結果になる | `not_found` |
| `invalid_limit` | `min: 1`、`max: 20` | `limit` が 1 未満。ストアは呼ばない | `rejected` |
| `invalid_status` | `allowed` | 状態の値が不正。ストアは呼ばない | `rejected` |
| `unauthenticated` | なし | 利用者 ID が空。ストアは呼ばない | `rejected` |
| `unavailable` | なし | ストアのエラー、または 5 秒の超過 | `error` |

`limit_applied` は、20 を超える指定を 20 に下げたときに `true` となる。`orders` の要素は次の項目だけを持つ。

```json
{
  "order_id": "ORD-1001",
  "ordered_on": "2026-12-20",
  "status": "準備中",
  "items": [{"name": "コーヒー豆", "quantity": 2}],
  "total": 3600
}
```

## `cancel_order`

| 引数 | 型 | 説明 |
|---|---|---|
| `order_id` | `str` | 対象の注文番号。1 件だけ |

確認前の呼び出し:

| `status` | 追加の項目 | 条件 | ログ |
|---|---|---|---|
| `confirmation_required` | なし | キャンセルでき、確認を求めた。状態は変わらない | 記録しない |
| `one_at_a_time` | なし | 同じモデル応答に `cancel_order` が複数ある | `rejected` |
| `not_found` | なし | 存在しない、または他人の注文 | `not_found` |
| `not_cancellable` | `current_status` | 発送済み、配達済み、キャンセル済み | `rejected` |
| `unauthenticated` | なし | 利用者 ID が空 | `rejected` |
| `unavailable` | なし | 照会の失敗、または 5 秒の超過 | `error` |

確認応答を受けた後の呼び出し:

| `status` | 追加の項目 | 条件 | ログ |
|---|---|---|---|
| `cancelled` | `order_id` | ストアが成功を返した | `success` |
| `declined` | なし | 確認応答が不承認 | `rejected` |
| `confirmation_expired` | なし | 確認の直後の発言ではない | `rejected` |
| `not_found` | なし | 注文が見つからない | `not_found` |
| `not_cancellable` | `current_status` | 確認後に状態が変わった | `rejected` |
| `unauthenticated` | なし | 利用者 ID が空 | `rejected` |
| `outcome_unknown` | なし | 実行の失敗、または 5 秒の超過 | `unknown` |

- `confirmation_required` は手続きの途中なので記録せず、その後の結果を 1 件記録する。「いいえ」などの発言で失効したときはツールが動かないため、記録は残らない。
- `outcome_unknown` の後に自動で再実行しない。改めてキャンセルするには、新しい確認が要る。
