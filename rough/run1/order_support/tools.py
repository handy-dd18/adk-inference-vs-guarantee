"""注文サポートエージェント用のツール定義。"""

from . import data


def search_order_by_id(order_id: str) -> dict:
    """注文IDで注文を検索します。

    Args:
        order_id: 検索する注文ID（例: "ORD-001"）

    Returns:
        注文情報を含む辞書。見つからない場合はエラーメッセージ。
    """
    order = data.ORDERS.get(order_id)
    if order is None:
        return {"error": f"注文ID '{order_id}' は見つかりませんでした。"}
    return {"order": order}


def search_orders_by_customer(customer_name: str) -> dict:
    """顧客名で注文を検索します。部分一致で検索します。

    Args:
        customer_name: 顧客名（部分一致）

    Returns:
        該当する注文のリスト。
    """
    results = [
        order
        for order in data.ORDERS.values()
        if customer_name in order["customer_name"]
    ]
    if not results:
        return {"message": f"'{customer_name}' に該当する注文はありませんでした。"}
    return {"orders": results, "count": len(results)}


def cancel_order(order_id: str) -> dict:
    """注文をキャンセルします。

    Args:
        order_id: キャンセルする注文ID

    Returns:
        キャンセル結果。
    """
    order = data.ORDERS.get(order_id)
    if order is None:
        return {"error": f"注文ID '{order_id}' は見つかりませんでした。"}
    if order["status"] == "キャンセル済み":
        return {"error": f"注文 '{order_id}' は既にキャンセル済みです。"}
    if order["status"] == "配送済み":
        return {"error": f"注文 '{order_id}' は配送済みのためキャンセルできません。"}

    order["status"] = "キャンセル済み"
    return {"message": f"注文 '{order_id}' をキャンセルしました。", "order": order}
