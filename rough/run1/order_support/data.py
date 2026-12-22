"""インメモリの注文データ。"""

ORDERS: dict[str, dict] = {
    "ORD-001": {
        "order_id": "ORD-001",
        "customer_name": "田中太郎",
        "items": [
            {"name": "ワイヤレスイヤホン", "quantity": 1, "price": 12800},
        ],
        "total": 12800,
        "status": "処理中",
        "ordered_at": "2026-12-20",
    },
    "ORD-002": {
        "order_id": "ORD-002",
        "customer_name": "佐藤花子",
        "items": [
            {"name": "USBケーブル", "quantity": 3, "price": 980},
            {"name": "モバイルバッテリー", "quantity": 1, "price": 4500},
        ],
        "total": 7440,
        "status": "発送準備中",
        "ordered_at": "2026-12-19",
    },
    "ORD-003": {
        "order_id": "ORD-003",
        "customer_name": "田中太郎",
        "items": [
            {"name": "キーボード", "quantity": 1, "price": 15000},
        ],
        "total": 15000,
        "status": "配送済み",
        "ordered_at": "2026-12-15",
    },
    "ORD-004": {
        "order_id": "ORD-004",
        "customer_name": "鈴木一郎",
        "items": [
            {"name": "マウス", "quantity": 2, "price": 3200},
        ],
        "total": 6400,
        "status": "処理中",
        "ordered_at": "2026-12-21",
    },
    "ORD-005": {
        "order_id": "ORD-005",
        "customer_name": "佐藤花子",
        "items": [
            {"name": "ノートPC スタンド", "quantity": 1, "price": 8900},
        ],
        "total": 8900,
        "status": "キャンセル済み",
        "ordered_at": "2026-12-18",
    },
}
