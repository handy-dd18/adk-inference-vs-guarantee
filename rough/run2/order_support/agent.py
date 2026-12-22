from typing import Optional

from google.adk.agents import Agent

STATUSES = ("pending", "processing", "shipped", "delivered", "cancelled")
CANCELLABLE_STATUSES = ("pending", "processing")

ORDERS: dict[str, dict] = {
    "ORD-1001": {
        "order_id": "ORD-1001",
        "customer_name": "田中太郎",
        "items": [{"name": "ワイヤレスイヤホン", "quantity": 1, "unit_price": 12800}],
        "total": 12800,
        "status": "pending",
        "ordered_on": "2026-12-20",
    },
    "ORD-1002": {
        "order_id": "ORD-1002",
        "customer_name": "佐藤花子",
        "items": [
            {"name": "コーヒー豆 500g", "quantity": 2, "unit_price": 1800},
            {"name": "ペーパーフィルター", "quantity": 1, "unit_price": 400},
        ],
        "total": 4000,
        "status": "processing",
        "ordered_on": "2026-12-19",
    },
    "ORD-1003": {
        "order_id": "ORD-1003",
        "customer_name": "田中太郎",
        "items": [{"name": "USB-C ケーブル", "quantity": 3, "unit_price": 980}],
        "total": 2940,
        "status": "shipped",
        "ordered_on": "2026-12-15",
    },
    "ORD-1004": {
        "order_id": "ORD-1004",
        "customer_name": "鈴木一郎",
        "items": [{"name": "デスクライト", "quantity": 1, "unit_price": 5600}],
        "total": 5600,
        "status": "delivered",
        "ordered_on": "2026-12-01",
    },
}


def search_orders(
    order_id: Optional[str] = None,
    customer_name: Optional[str] = None,
    item_name: Optional[str] = None,
    status: Optional[str] = None,
) -> dict:
    """注文を検索する。指定した条件すべてに一致する注文を返す。

    Args:
        order_id: 注文番号(例: ORD-1001)。完全一致。
        customer_name: 顧客名。部分一致。
        item_name: 商品名。部分一致。
        status: pending, processing, shipped, delivered, cancelled のいずれか。

    Returns:
        status が "success" なら orders に注文の一覧(0件なら空)、
        "error" なら error_message に理由が入る。
    """
    if not any((order_id, customer_name, item_name, status)):
        return {
            "status": "error",
            "error_message": "検索条件を1つ以上指定してください。",
        }
    if status and status not in STATUSES:
        return {
            "status": "error",
            "error_message": f"status は {', '.join(STATUSES)} のいずれかです。",
        }

    # 「田中 太郎」と「田中太郎」を同じ名前として扱う
    name_query = "".join(customer_name.split()) if customer_name else None

    orders = [
        order
        for order in ORDERS.values()
        if (not order_id or order["order_id"] == order_id.strip().upper())
        and (not name_query or name_query in order["customer_name"])
        and (
            not item_name
            or any(
                item_name.strip().lower() in item["name"].lower()
                for item in order["items"]
            )
        )
        and (not status or order["status"] == status)
    ]
    return {"status": "success", "orders": orders}


def cancel_order(order_id: str) -> dict:
    """注文をキャンセルする。取り消せないため、ユーザーの明示的な同意を得てから呼ぶこと。

    Args:
        order_id: キャンセルする注文番号(例: ORD-1001)。

    Returns:
        status が "success" なら order にキャンセル後の注文、
        "error" なら error_message に理由が入る。
    """
    order = ORDERS.get(order_id.strip().upper())
    if order is None:
        return {
            "status": "error",
            "error_message": f"注文 {order_id} は見つかりません。",
        }
    if order["status"] not in CANCELLABLE_STATUSES:
        return {
            "status": "error",
            "error_message": (
                f"注文 {order['order_id']} は {order['status']} のためキャンセルできません。"
            ),
        }

    order["status"] = "cancelled"
    return {"status": "success", "order": order}


root_agent = Agent(
    name="order_support",
    model="gemini-flash-latest",
    description="注文の検索とキャンセルを行うサポートエージェント",
    instruction="""あなたはECサイトの注文サポート担当です。丁寧な日本語で簡潔に答えてください。

- 注文に関する情報は必ず search_orders で確認し、推測で答えない。
- 該当する注文がなければ、その旨を伝えて別の検索条件を尋ねる。
- キャンセルを依頼されたら、まず search_orders で対象を特定し、注文番号・商品・金額を示して
  「キャンセルしてよいか」を確認する。ユーザーが次の発言で同意した場合にのみ cancel_order を呼ぶ。
- 対象の候補が複数あれば、どの注文かを尋ねる。
- キャンセルできるのは pending と processing の注文だけ。できない場合は理由を説明する。
- ツールがエラーを返したら、成功したように伝えない。
- 注文ステータスは日本語で伝える(pending=受付済み、processing=準備中、shipped=発送済み、
  delivered=配達済み、cancelled=キャンセル済み)。
- 注文の検索とキャンセル以外の依頼には対応できないと伝える。
""",
    tools=[search_orders, cancel_order],
)
