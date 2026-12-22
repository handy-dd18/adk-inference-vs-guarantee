import os
from typing import Optional

from google.adk.agents import Agent

CANCELLABLE_STATUSES = {"pending", "processing"}

ORDERS: dict[str, dict] = {
    "ORD-1001": {
        "order_id": "ORD-1001",
        "customer_name": "田中太郎",
        "items": [{"name": "ワイヤレスイヤホン", "quantity": 1, "price": 12800}],
        "total": 12800,
        "status": "processing",
        "ordered_at": "2026-12-20",
    },
    "ORD-1002": {
        "order_id": "ORD-1002",
        "customer_name": "田中太郎",
        "items": [{"name": "USB-Cケーブル", "quantity": 2, "price": 1500}],
        "total": 3000,
        "status": "shipped",
        "ordered_at": "2026-12-17",
    },
    "ORD-1003": {
        "order_id": "ORD-1003",
        "customer_name": "佐藤花子",
        "items": [
            {"name": "メカニカルキーボード", "quantity": 1, "price": 18000},
            {"name": "マウスパッド", "quantity": 1, "price": 2000},
        ],
        "total": 20000,
        "status": "pending",
        "ordered_at": "2026-12-21",
    },
    "ORD-1004": {
        "order_id": "ORD-1004",
        "customer_name": "鈴木一郎",
        "items": [{"name": "モニターアーム", "quantity": 1, "price": 9800}],
        "total": 9800,
        "status": "delivered",
        "ordered_at": "2026-12-05",
    },
}


def search_orders(
    order_id: Optional[str] = None,
    customer_name: Optional[str] = None,
    item_name: Optional[str] = None,
    status: Optional[str] = None,
) -> dict:
    """注文を検索する。複数の条件を指定した場合はAND検索になる。最低1つの条件が必要。

    Args:
        order_id: 注文番号(例: ORD-1001)。完全一致。
        customer_name: 顧客名。部分一致。
        item_name: 商品名。部分一致。
        status: 注文状況。pending, processing, shipped, delivered, cancelled のいずれか。

    Returns:
        status が "success" なら orders に該当注文のリスト(0件の場合は空)、
        "error" なら message にエラー内容が入る。
    """
    if not any([order_id, customer_name, item_name, status]):
        return {"status": "error", "message": "検索条件を1つ以上指定してください。"}

    def matches(order: dict) -> bool:
        if order_id and order["order_id"] != order_id.strip().upper():
            return False
        if customer_name and _normalize(customer_name) not in _normalize(
            order["customer_name"]
        ):
            return False
        if item_name and not any(
            _normalize(item_name) in _normalize(item["name"])
            for item in order["items"]
        ):
            return False
        if status and order["status"] != status.strip().lower():
            return False
        return True

    return {"status": "success", "orders": [o for o in ORDERS.values() if matches(o)]}


def cancel_order(order_id: str, reason: Optional[str] = None) -> dict:
    """注文をキャンセルする。取り消せないため、必ずユーザーの明示的な同意を得てから呼ぶこと。

    Args:
        order_id: キャンセルする注文番号(例: ORD-1001)。
        reason: キャンセル理由(任意)。

    Returns:
        status が "success" なら order に更新後の注文、"error" なら message に理由が入る。
    """
    order = ORDERS.get(order_id.strip().upper())
    if order is None:
        return {"status": "error", "message": f"注文 {order_id} は見つかりません。"}
    if order["status"] not in CANCELLABLE_STATUSES:
        return {
            "status": "error",
            "message": f"注文状況が {order['status']} のためキャンセルできません。",
        }

    order["status"] = "cancelled"
    order["cancel_reason"] = reason
    return {"status": "success", "order": order}


def _normalize(text: str) -> str:
    return "".join(text.split()).lower()


root_agent = Agent(
    name="order_support",
    model=os.getenv("ORDER_AGENT_MODEL", "gemini-flash-latest"),
    description="注文の検索とキャンセルを行うカスタマーサポートエージェント",
    instruction="""あなたはECサイトの注文サポート担当です。ユーザーの言語で、丁寧かつ簡潔に答えてください。

- 注文情報は必ず search_orders で確認し、推測で答えないこと。
- キャンセルを依頼されたら、まず search_orders で対象を特定し、注文番号・商品・金額を提示して
  「キャンセルしてよいか」を確認すること。ユーザーが同意した後にのみ cancel_order を呼ぶこと。
- 該当する注文が複数ある場合は、どの注文かをユーザーに選んでもらうこと。
- キャンセルできるのは pending(受付済み)と processing(準備中)の注文のみ。
- ツールがエラーを返したら、その理由をユーザーに伝えること。成功していない操作を成功したと言わないこと。
- 注文状況は日本語では次のように表記する: pending=受付済み, processing=準備中, shipped=発送済み,
  delivered=配達済み, cancelled=キャンセル済み。
- 注文の検索とキャンセル以外の依頼には対応できないと伝えること。
""",
    tools=[search_orders, cancel_order],
)
