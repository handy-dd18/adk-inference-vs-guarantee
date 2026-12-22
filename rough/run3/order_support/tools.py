"""Tool functions for the order support agent."""

from .data import ORDERS


def lookup_order(order_id: str) -> dict:
    """注文IDで注文を検索します。

    Args:
        order_id: 注文ID（例: ORD-1001）

    Returns:
        注文の詳細情報、または見つからなかった場合はエラーメッセージ。
    """
    order = ORDERS.get(order_id)
    if order:
        return order
    return {"error": f"注文ID '{order_id}' は見つかりませんでした。"}


def search_orders_by_customer(customer_name: str) -> dict:
    """顧客名で注文を検索します。部分一致で検索します。

    Args:
        customer_name: 顧客名（例: 田中）

    Returns:
        該当する注文のリスト。
    """
    results = [
        order
        for order in ORDERS.values()
        if customer_name in order["customer_name"]
    ]
    if results:
        return {"count": len(results), "orders": results}
    return {"count": 0, "orders": [], "message": f"'{customer_name}' に該当する注文はありません。"}


def search_orders_by_status(status: str) -> dict:
    """ステータスで注文を検索します。

    Args:
        status: 注文ステータス（処理中、発送済み、配達完了、キャンセル済み のいずれか）

    Returns:
        該当する注文のリスト。
    """
    results = [
        order
        for order in ORDERS.values()
        if order["status"] == status
    ]
    if results:
        return {"count": len(results), "orders": results}
    return {"count": 0, "orders": [], "message": f"ステータス '{status}' の注文はありません。"}


def cancel_order(order_id: str, reason: str) -> dict:
    """注文をキャンセルします。処理中の注文のみキャンセル可能です。

    Args:
        order_id: キャンセルする注文ID（例: ORD-1001）
        reason: キャンセル理由

    Returns:
        キャンセル結果。
    """
    order = ORDERS.get(order_id)
    if not order:
        return {"success": False, "error": f"注文ID '{order_id}' は見つかりませんでした。"}

    if order["status"] == "キャンセル済み":
        return {"success": False, "error": "この注文は既にキャンセルされています。"}

    if order["status"] != "処理中":
        return {
            "success": False,
            "error": f"ステータスが「{order['status']}」のため、キャンセルできません。「処理中」の注文のみキャンセル可能です。",
        }

    order["status"] = "キャンセル済み"
    order["cancel_reason"] = reason
    return {
        "success": True,
        "message": f"注文 {order_id} をキャンセルしました。",
        "order": order,
    }
