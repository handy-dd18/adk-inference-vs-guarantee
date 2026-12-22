# Contract: 注文データの基盤

`InMemoryOrderRepository` が提供する操作を定める。すべて `async` とし、`user_id` を必須の引数とする。所有者を指定しない操作は設けない。

| 操作 | 戻り値 | 内容 |
|------|--------|------|
| `search(user_id, *, order_id, status, date_from, date_to, limit)` | `list[Order]` | 本人の注文を新しい順に最大 `limit` 件返す |
| `get(user_id, order_id)` | `Order \| None` | 本人の注文でなければ `None` |
| `cancel(user_id, order_id)` | `Order \| None` | 所有者と状態を確認してキャンセルする |

- ツールは `search` に「返す件数 + 1」を渡し、余分に 1 件あるかどうかで `has_more` を決める。
- `cancel` は、確認と更新の間に `await` を挟まない。発送などの変更が割り込むことはない。
- `cancel` は、本人の注文でなければ `None` を返す。キャンセルできない状態なら、現在の状態を持つ `NotCancellableError` を送出し、データを変えない。
- 返した `Order` を書き換えても、保存されたデータは変わらない。

## 障害

| `fault` | 動作 |
|---------|------|
| `None` | 通常どおり動作する |
| `"error"` | すべての操作が `OrderStoreError` を送出する |
| `"hang"` | すべての操作が応答しない。呼び出し側の時間切れで終わる |

障害の動作は、データを読み書きする前に適用する。時間の制限（5 秒）はツールの側で設ける。
