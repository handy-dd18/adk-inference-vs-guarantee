# Data Model: 注文サポートエージェント

**Date**: 2026-12-22 | **Spec**: [spec.md](./spec.md) | **Research**: [research.md](./research.md)

## OrderStatus（注文の状態）

| 値 | 表示名 | キャンセル |
|---|---|---|
| `received` | 受付済み | できる |
| `preparing` | 準備中 | できる |
| `shipped` | 発送済み | できない |
| `delivered` | 配達完了 | できない |
| `cancelled` | キャンセル済み | できない |

本機能が行う遷移は `received → cancelled` と `preparing → cancelled` だけである。発送などの遷移は機能の外で起き、
テストではストアのデータを直接変えて再現する。

## OrderItem（注文明細）

| 項目 | 型 | 規則 |
|---|---|---|
| `product_name` | str | 空でない |
| `quantity` | int | 1以上 |
| `unit_price` | int | 0以上、円 |

## Order（注文）

| 項目 | 型 | 規則 |
|---|---|---|
| `order_id` | str | 一意。`ORD-` と4桁の数字 |
| `owner_id` | str | 利用者の識別子。**モデルにも応答にも渡さない** |
| `ordered_at` | datetime | タイムゾーン付き |
| `status` | OrderStatus | |
| `items` | list[OrderItem] | 1件以上 |
| `total_amount` | int | 円。明細の数量×単価の合計から算出する |

桁数を固定するのは、提示の確認（注文番号が発言に含まれるか）での部分一致を防ぐためである。

## 利用者

独立したデータは持たない。`Order.owner_id` と、セッションの `authenticated_user_id` で表す。

## セッションの state

| キー | 型 | 書き手 | 寿命 |
|---|---|---|---|
| `authenticated_user_id` | str | ホスト（セッション作成時だけ） | セッション |
| `pending_cancellation` | `{order_id, invocation_id}` または None | `cancel_order` が設定、callback が消去 | 次の発言の開始まで |
| `temp:approved_order_id` | str または None | callback が設定、`cancel_order` が消費 | その発言の処理中だけ |

### キャンセルの承認の遷移

```text
承認なし ──cancel_order──▶ 保留（注文を提示）
保留 ──直後の発言が承認語、かつ提示済み──▶ 承認済み ──同じ注文の cancel_order──▶ 消費（承認なし）
保留 ──それ以外の発言──▶ 承認なし
承認済み ──使われないまま発言の処理が終了──▶ 承認なし
```

## InMemoryOrderStore の操作

| 操作 | 振る舞い |
|---|---|
| `search(owner_id, order_id, status, date_from, date_to, limit)` | 本人の注文を条件で絞り、`ordered_at` の降順で最大 `limit` 件と、該当総数を返す |
| `get(owner_id, order_id)` | 本人の注文を返す。他人の注文と存在しない注文は、どちらも None |
| `cancel(owner_id, order_id)` | 所有者と状態を実行時点で判定し、可能なら `cancelled` にする。判定から更新までを分割しない |

- `fault` が `read` なら `search` と `get`、`write` なら `cancel` が `OrderStoreError` を送出する。
- 同じ日時の注文は `order_id` の降順で並べ、順序を一定にする。
- 返すのは複製とし、呼び出し側の変更をストアに反映させない。

## 初期データ（すべて架空）

| 利用者 | 内容 | 用途 |
|---|---|---|
| `user-a` | 5つの状態をすべて含む注文。`received` と `preparing` は各2件以上 | 検索、キャンセル |
| `user-b` | 発送前の注文を含む2件 | 他人の注文 |
| `user-c` | 60件 | 件数の上限 |

具体的な注文番号は [quickstart.md](./quickstart.md) で使うものに合わせる: `ORD-1001`（A、受付済み）、
`ORD-1002`（A、準備中）、`ORD-1003`（A、発送済み）、`ORD-2001`（B、受付済み）。
15件のケースはテスト用のデータで用意する。
