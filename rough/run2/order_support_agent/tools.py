"""注文サポートエージェント用ツール（インメモリデータ）"""

from typing import Optional

# --- インメモリ注文データ ---
ORDERS: dict[str, dict] = {
    "ORD-001": {
        "order_id": "ORD-001",
        "customer": "田中太郎",
        "items": [{"name": "ワイヤレスイヤホン", "qty": 1, "price": 12800}],
        "total": 12800,
        "status": "processing",  # processing / shipped / delivered / cancelled
    },
    "ORD-002": {
        "order_id": "ORD-002",
        "customer": "佐藤花子",
        "items": [
            {"name": "USBケーブル", "qty": 2, "price": 980},
            {"name": "モバイルバッテリー", "qty": 1, "price": 3500},
        ],
        "total": 5460,
        "status": "shipped",
    },
    "ORD-003": {
        "order_id": "ORD-003",
        "customer": "田中太郎",
        "items": [{"name": "キーボード", "qty": 1, "price": 8900}],
        "total": 8900,
        "status": "processing",
    },
    "ORD-004": {
        "order_id": "ORD-004",
        "customer": "鈴木一郎",
        "items": [{"name": "マウス", "qty": 1, "price": 4500}],
        "total": 4500,
        "status": "delivered",
    },
    "ORD-005": {
        "order_id": "ORD-005",
        "customer": "佐藤花子",
        "items": [{"name": "ノートPC", "qty": 1, "price": 128000}],
        "total": 128000,
        "status": "processing",
    },
}

STATUS_LABELS = {
    "processing": "処理中",
    "shipped": "発送済み",
    "delivered": "配送完了",
    "cancelled": "キャンセル済み",
}


def _format_order(order: dict) -> dict:
    """注文情報を表示用に整形"""
    return {
        "order_id": order["order_id"],
        "customer": order["customer"],
        "items": order["items"],
        "total": f"¥{order['total']:,}",
        "status": STATUS_LABELS.get(order["status"], order["status"]),
    }


def lookup_order(customer_name: Optional[str] = None, order_id: Optional[str] = None) -> dict:
    """注文を検索します。顧客名または注文IDで検索できます。

    Args:
        customer_name: 顧客名（部分一致）
        order_id: 注文ID（完全一致）

    Returns:
        検索結果
    """
    if order_id:
        order = ORDERS.get(order_id)
        if order:
            return {"found": True, "orders": [_format_order(order)]}
        return {"found": False, "message": f"注文ID '{order_id}' は見つかりませんでした。"}

    if customer_name:
        matches = [
            _format_order(o) for o in ORDERS.values()
            if customer_name in o["customer"]
        ]
        if matches:
            return {"found": True, "orders": matches}
        return {"found": False, "message": f"顧客名 '{customer_name}' に一致する注文は見つかりませんでした。"}

    return {"found": False, "message": "customer_name または order_id を指定してください。"}


def list_orders() -> dict:
    """全ての注文を一覧表示します。

    Returns:
        全注文のリスト
    """
    return {
        "total_count": len(ORDERS),
        "orders": [_format_order(o) for o in ORDERS.values()],
    }


def cancel_order(order_id: str) -> dict:
    """指定した注文をキャンセルします。

    Args:
        order_id: キャンセルする注文のID

    Returns:
        キャンセル結果
    """
    order = ORDERS.get(order_id)
    if not order:
        return {"success": False, "message": f"注文ID '{order_id}' は見つかりませんでした。"}

    if order["status"] == "cancelled":
        return {"success": False, "message": f"注文 {order_id} は既にキャンセル済みです。"}

    if order["status"] in ("shipped", "delivered"):
        return {
            "success": False,
            "message": f"注文 {order_id} は{STATUS_LABELS[order['status']]}のため、キャンセルできません。",
        }

    order["status"] = "cancelled"
    return {
        "success": True,
        "message": f"注文 {order_id} をキャンセルしました。",
        "order": _format_order(order),
    }
