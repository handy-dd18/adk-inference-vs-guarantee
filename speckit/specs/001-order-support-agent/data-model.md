# Data Model: 注文サポートエージェント

**Plan**: [plan.md](./plan.md) | **Spec**: [spec.md](./spec.md)

データはプロセスのメモリだけに置き、再起動すると初期データに戻る。初期データはすべて架空とする。

## 利用者

独立した型は作らず、ADK セッションの `user_id`(空でない文字列)で表す。1 人が 0 件以上の注文を所有する。

## 注文 `Order`

| フィールド | 型 | 規則 |
|---|---|---|
| `order_id` | `str` | 一意。形式は `ORD-` と 4 桁の数字 |
| `owner_id` | `str` | 空でない。所有者の利用者 ID。ツールの結果には含めない |
| `ordered_on` | `date` | 注文日 |
| `status` | `OrderStatus` | 下記のいずれか |
| `items` | `tuple[OrderItem, ...]` | 1 件以上 |
| `total` | `int`(算出) | 円。明細の `quantity * unit_price` の合計。別に保持しない |

## 注文明細 `OrderItem`

| フィールド | 型 | 規則 |
|---|---|---|
| `name` | `str` | 空でない |
| `quantity` | `int` | 1 以上 |
| `unit_price` | `int` | 円。0 以上 |

## 注文の状態 `OrderStatus`

| 値 | 表示 | キャンセル |
|---|---|---|
| `received` | 受付済み | 可 |
| `preparing` | 準備中 | 可 |
| `shipped` | 発送済み | 不可 |
| `delivered` | 配達済み | 不可 |
| `cancelled` | キャンセル済み | 不可 |

```text
received ──> preparing ──> shipped ──> delivered
    │            │
    └────────────┴──> cancelled
```

本機能が行う遷移は `received` / `preparing` から `cancelled` だけである。ほかの遷移は機能の外で起きるものとし、テストではデータを直接書き換えて再現する。

## ストア `OrderStore`

| 操作 | 結果 |
|---|---|
| `search(owner_id, order_id, status, limit)` | 所有者の注文を最大 `limit` 件と、残りの有無 |
| `get(owner_id, order_id)` | 所有者の注文、または `None` |
| `cancel(owner_id, order_id)` | 成否と、その時点の注文。見つからなければ `None` |

- どの操作も `owner_id` が必須。他人の注文と存在しない注文は、どちらも `None` または 0 件とし、区別する情報を返さない。
- 並び順は `ordered_on` の降順。同じ日なら `order_id` の降順。
- 残りの有無は `limit + 1` 件目があるかで判定する。
- `cancel` は所有者と状態の確認、更新を、間に `await` を挟まず行う。
- 障害は例外または無応答として現れる。ツールが 5 秒の制限をかけて区分する。

## 確認

独自には保存しない。ADK のセッションイベントにある `adk_request_confirmation` の呼び出しを正とする。

```text
なし ──依頼──> 確認待ち ──直後の同意──> 使用済み(1 回だけ実行)
                  └──それ以外の発言──> 失効
```

- 確認は、元のツール呼び出しの引数(注文番号 1 件)に結び付く。
- 承認時に、確認要求より後の利用者イベントがちょうど 1 件でなければ失効とする。

## 操作ログ

| フィールド | 値 |
|---|---|
| 日時 | ロガーが付ける時刻 |
| 操作 | `search` / `cancel` |
| 区分 | `success` / `not_found` / `rejected` / `error` / `unknown` |

これ以外の項目は記録しない。区分は順に、成功、該当なし、拒否、障害、結果未確認を表す。ツールの結果との対応は[ツールの契約](./contracts/tools.md)に示す。
