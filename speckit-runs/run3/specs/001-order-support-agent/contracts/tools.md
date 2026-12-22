# Contract: エージェントのツール

モデルに公開するツールは次の2つだけである。利用者IDは引数に含めない。戻り値はすべて dict で、`status` を必ず持つ。
`message` は日本語の案内文で、内部のエラー詳細を含めない。

## 共通の status

| status | 条件 | 案内 |
|---|---|---|
| `AUTH_REQUIRED` | `authenticated_user_id` がない、または空 | 認証が必要 |
| `NOT_FOUND` | 指定された注文が存在しない、**または他人の注文** | 該当する注文が見つからない |
| `SERVICE_UNAVAILABLE` | 読み取りで `OrderStoreError` が発生 | 現在取得できない。時間をおいて再度試す |

判定は認証、入力の検証、データ取得の順に行う。`NOT_FOUND` の戻り値は、存在しない場合と他人の注文の場合で
完全に同一とする。

## search_orders

| 引数 | 型 | 既定 | 規則 |
|---|---|---|---|
| `order_id` | str \| None | None | 前後の空白を除き、大文字にする |
| `status` | str \| None | None | [OrderStatus](../data-model.md) の値 |
| `date_from` | str \| None | None | `YYYY-MM-DD`、日本時間、当日を含む |
| `date_to` | str \| None | None | 同上 |
| `limit` | int | 10 | 1以上の整数。50を超えたら50に丸める |

条件は AND で組み合わせる。

| status | 追加の項目 |
|---|---|
| `OK` | `orders`, `returned_count`, `has_more`, `limit_capped`, `max_limit` |
| `NO_RESULTS` | なし（`order_id` の指定がなく、該当が0件） |
| `INVALID_ARGUMENT` | `field`（件数、日付の形式、期間の前後、状態の値の誤り） |

- `orders` の各要素: `order_id`, `ordered_on`（日本時間の日付）, `status_label`, `product_names`, `total_amount`。
- `order_id` を指定した場合は、`product_names` の代わりに `items`（`product_name`, `quantity`, `unit_price`）を返す。
- `order_id` と他の条件を組み合わせて0件の場合も `NOT_FOUND` とする。
- `limit` の `true`、`2.5`、`"abc"` は拒否する。`5.0` は5として扱う。
- `limit_capped` は、50を超える指定を丸めた場合だけ true。`has_more` は、該当総数が `returned_count` を超える場合だけ true。

## cancel_order

| 引数 | 型 | 規則 |
|---|---|---|
| `order_id` | str | 1件だけ |

| status | 条件 | 注文の変更 |
|---|---|---|
| `CONFIRMATION_REQUIRED` | 承認がなく、キャンセルできる。`order`（一覧と同じ項目）を返す | なし |
| `ONE_AT_A_TIME` | 同じ発言の中で別の注文が確認待ち | なし |
| `NOT_CANCELLABLE` | 発送済み、配達完了、キャンセル済み。`status_label` を返す | なし |
| `CANCELLED` | 承認済みで、実行時点でもキャンセルできた | **あり** |
| `RESULT_UNKNOWN` | 実行中に `OrderStoreError` が発生。完了を確認できないことと、後で状態を確認することを案内 | 不明 |

処理の順序:

1. 認証を確認する。
2. `temp:approved_order_id` が `order_id` と一致すれば、**先に承認を消費してから** `store.cancel` を呼ぶ。
   結果は `CANCELLED`、`NOT_CANCELLABLE`、`NOT_FOUND`、`RESULT_UNKNOWN` のいずれかになる。
3. 一致しなければ注文を取得し、`NOT_FOUND`、`NOT_CANCELLABLE`、`ONE_AT_A_TIME`、`CONFIRMATION_REQUIRED` の順に
   判定する。最後の場合だけ `pending_cancellation` を設定する。

承認が成立する条件は [research.md](../research.md) の R4 を参照。承認語の一覧（正規化後の完全一致）は次のとおり。

`はい` / `はいお願いします` / `はいキャンセルしてください` / `はいキャンセルします` / `はい承認します` /
`お願いします` / `キャンセルしてください` / `承認します`

## モデルへの指示で担保すること

次はコードでは保証できないため、指示文に書き、評価で検証する。

- 日本語で答え、ツールの戻り値にない事実を補わない。
- `CONFIRMATION_REQUIRED` のときは、注文番号と内容を示し、「はい」と答えれば実行することを伝える。
- `limit_capped` と `has_more` を利用者に伝える。
- 利用者が指定した件数を、変えずに `limit` へ渡す。
- 対象が曖昧なら検索して候補を示し、推測で `cancel_order` を呼ばない。
- 確認への返答を受けたら、同じ注文番号で `cancel_order` を呼ぶ。断られた場合は呼ばない。
