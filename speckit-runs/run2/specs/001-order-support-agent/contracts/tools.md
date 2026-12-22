# Contract: エージェントのツール

すべて `async` 関数とし、`dict` を返す。`tool_context: ToolContext` は ADK が渡すもので、モデルには見えない。利用者の識別子はモデルから受け取らない。

## 共通の規則

- 戻り値には必ず `status` を含める。
- `not_found` は、存在しない注文と他人の注文で完全に同じ内容にする。指定された番号も戻り値に含めない。
- 例外の種類、メッセージ、スタックトレースを戻り値に含めない。
- 識別子が空の場合は、ほかの検証より先に `{"status": "unauthenticated"}` を返す。

注文は、次の形で返す。

```json
{
  "order_id": "ORD-1001",
  "ordered_on": "2026-12-01",
  "order_status": "準備中",
  "items": [{"name": "コーヒー豆 200g", "quantity": 2, "unit_price": 1200}],
  "total": 2400
}
```

## search_orders

```python
async def search_orders(
    tool_context: ToolContext,
    order_id: str | None = None,
    status: Literal["received", "preparing", "shipped", "delivered", "cancelled"] | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = 10,
) -> dict
```

| `status` | 条件 | 追加の項目 |
|----------|------|------------|
| `ok` | 1 件以上が該当 | `orders`、`has_more`、`limit_capped`、`max_limit`、`date_from`、`date_to` |
| `not_found` | 該当なし。他人の注文を含む | `date_from`、`date_to` |
| `invalid_request` | 件数、日付、期間、状態が不正 | `reason`: `limit_too_small`、`invalid_date`、`invalid_period`、`invalid_status` |
| `unavailable` | 障害、または 5 秒以内に応答なし | なし |

- `limit_capped` は、20 件を超える指定を 20 件にした場合に `true` とする。
- `has_more` は、返した件数より該当が多い場合だけ `true` とする。総件数は返さない。
- `invalid_request` の場合は、リポジトリを呼ばない。

## prepare_cancellation

```python
async def prepare_cancellation(order_id: str, tool_context: ToolContext) -> dict
```

注文の状態は変更しない。

| `status` | 条件 | 追加の項目 |
|----------|------|------------|
| `confirmation_required` | キャンセルできる | `order` |
| `not_found` | 存在しない、または他人の注文 | なし |
| `not_cancellable` | 発送済み、配達済み、キャンセル済み | `order_status` |
| `one_at_a_time` | 同じ発言の中で、別の注文の確認をすでに始めている | なし |
| `unavailable` | 障害、または 5 秒以内に応答なし | なし |

`one_at_a_time` の判定は、リポジトリの応答を待った後に行い、続けて状態を保存する。間に `await` を挟まないため、並行して呼ばれても 1 件しか保存されない。

## execute_cancellation

```python
async def execute_cancellation(order_id: str, tool_context: ToolContext) -> dict
```

| `status` | 条件 | 追加の項目 |
|----------|------|------------|
| `cancelled` | キャンセルが完了した | `order` |
| `confirmation_required` | 直前の確認がない、対象が違う、または発言を同意と判定できない | なし |
| `not_found` | 実行の時点で本人の注文が見つからない | なし |
| `not_cancellable` | 実行の時点でキャンセルできない状態 | `order_status` |
| `outcome_unknown` | 障害、または 5 秒以内に応答なし | なし |

処理の順序は次のとおり。

1. `pending_cancellation` を取り出し、破棄する。
2. 対象、`turn`、発言の原文を検証する。満たさなければ、リポジトリを呼ばずに `confirmation_required` を返す。
3. リポジトリの `cancel` を 1 回だけ呼ぶ。再試行はしない。

同意とみなす発言は [research.md](../research.md) の 3 に定める。

## 指示でモデルに求める案内

| 状況 | 案内 |
|------|------|
| `not_found` | 該当する注文が見つからない。他人の注文である可能性には触れない |
| `limit_capped` | 1 回の上限が 20 件である |
| `has_more` | ほかにも該当する注文があり、状態や期間で絞り込める |
| 期間を指定した検索 | 検索に使った開始日と終了日 |
| `confirmation_required`（確認時） | 注文番号、商品、合計金額を示し、キャンセルしてよいか尋ねる |
| `confirmation_required`（実行時） | キャンセルしていない。続ける意思があれば `prepare_cancellation` からやり直す |
| `one_at_a_time` | 1 件ずつ確認する |
| `unavailable` | 現在、注文情報を取得できない。時間をおいて再度試す |
| `outcome_unknown` | 完了を確認できない。後で注文の状態を確かめる。ツールを再度呼ばない |
| 対象が曖昧 | 推測せず、どの注文か尋ねる |
| 続きの表示 | 対応していない。状態や期間での絞り込みを案内する |
