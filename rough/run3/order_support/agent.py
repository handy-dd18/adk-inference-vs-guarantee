from google.adk.agents import Agent

ORDERS: dict[str, dict] = {
    "ORD-1001": {
        "order_id": "ORD-1001",
        "customer_name": "田中太郎",
        "items": [{"name": "ワイヤレスイヤホン", "quantity": 1, "unit_price": 12800}],
        "total": 12800,
        "status": "processing",
        "ordered_at": "2026-12-20",
    },
    "ORD-1002": {
        "order_id": "ORD-1002",
        "customer_name": "佐藤花子",
        "items": [
            {"name": "コーヒー豆 500g", "quantity": 2, "unit_price": 1800},
            {"name": "ドリッパー", "quantity": 1, "unit_price": 2400},
        ],
        "total": 6000,
        "status": "shipped",
        "ordered_at": "2026-12-18",
    },
    "ORD-1003": {
        "order_id": "ORD-1003",
        "customer_name": "田中太郎",
        "items": [{"name": "USB-C ケーブル", "quantity": 3, "unit_price": 980}],
        "total": 2940,
        "status": "delivered",
        "ordered_at": "2026-12-10",
    },
    "ORD-1004": {
        "order_id": "ORD-1004",
        "customer_name": "鈴木一郎",
        "items": [{"name": "デスクライト", "quantity": 1, "unit_price": 5500}],
        "total": 5500,
        "status": "pending",
        "ordered_at": "2026-12-21",
    },
}

CANCELLABLE_STATUSES = {"pending", "processing"}


def search_orders(
    order_id: str = "",
    customer_name: str = "",
    item_name: str = "",
    status: str = "",
) -> dict:
    """注文を検索する。指定した条件すべてに一致する注文を返す。条件は最低1つ必要。

    Args:
        order_id: 注文番号 (例: ORD-1001)。完全一致。
        customer_name: 顧客名。部分一致。
        item_name: 商品名。部分一致。
        status: 注文状態。pending, processing, shipped, delivered, cancelled のいずれか。

    Returns:
        成功時は count と orders、失敗時は error_message を含む辞書。
    """
    order_id = order_id.strip().upper()
    customer_name = "".join(customer_name.split())
    item_name = item_name.strip().lower()
    status = status.strip().lower()

    if not (order_id or customer_name or item_name or status):
        return {"status": "error", "error_message": "検索条件を1つ以上指定してください。"}

    matches = [
        order
        for order in ORDERS.values()
        if (not order_id or order["order_id"] == order_id)
        and (not customer_name or customer_name in order["customer_name"])
        and (
            not item_name
            or any(item_name in item["name"].lower() for item in order["items"])
        )
        and (not status or order["status"] == status)
    ]
    return {"status": "success", "count": len(matches), "orders": matches}


def cancel_order(order_id: str) -> dict:
    """注文をキャンセルする。取り消せないため、必ずユーザーの明示的な同意を得てから呼び出す。

    キャンセルできるのは pending または processing の注文のみ。

    Args:
        order_id: キャンセルする注文番号 (例: ORD-1001)。

    Returns:
        成功時はキャンセル後の order、失敗時は error_message を含む辞書。
    """
    order_id = order_id.strip().upper()
    order = ORDERS.get(order_id)
    if order is None:
        return {"status": "error", "error_message": f"注文 {order_id} は見つかりません。"}
    if order["status"] not in CANCELLABLE_STATUSES:
        return {
            "status": "error",
            "error_message": f"注文 {order_id} は {order['status']} のためキャンセルできません。",
        }

    order["status"] = "cancelled"
    return {"status": "success", "order": order}


root_agent = Agent(
    name="order_support",
    model="gemini-flash-latest",
    description="注文の検索とキャンセルを行うサポートエージェント",
    instruction="""あなたは EC サイトの注文サポート担当です。ユーザーの言語で、丁寧かつ簡潔に答えてください。

- 注文情報は必ず search_orders で確認し、推測で答えないでください。
- キャンセルの依頼を受けたら、まず search_orders で対象の注文を特定し、
  注文番号・商品・合計金額を提示して「キャンセルしてよいか」を確認してください。
- ユーザーがその確認に明示的に同意した後にのみ cancel_order を呼び出してください。
- 該当する注文が複数ある場合は、どの注文か選んでもらってください。
- ツールがエラーを返したら、その理由を伝えてください。成功していない操作を成功したと言わないでください。
- 金額は日本円です。注文状態は日本語で伝えてください
  (pending=受付済み, processing=準備中, shipped=発送済み, delivered=配達済み, cancelled=キャンセル済み)。
- 注文の検索とキャンセル以外の操作 (返品、返金、住所変更など) は対応できないと伝えてください。
""",
    tools=[search_orders, cancel_order],
)
