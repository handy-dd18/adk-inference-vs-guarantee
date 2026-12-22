"""In-memory order database."""

from datetime import date

ORDERS: dict[str, dict] = {
    "ORD-1001": {
        "order_id": "ORD-1001",
        "customer_name": "田中太郎",
        "email": "tanaka@example.com",
        "items": [
            {"name": "ワイヤレスイヤホン", "quantity": 1, "price": 12800},
            {"name": "USBケーブル", "quantity": 2, "price": 980},
        ],
        "total": 14760,
        "status": "発送済み",
        "order_date": "2026-12-18",
        "tracking_number": "JP1234567890",
    },
    "ORD-1002": {
        "order_id": "ORD-1002",
        "customer_name": "佐藤花子",
        "email": "sato@example.com",
        "items": [
            {"name": "Pythonプログラミング入門", "quantity": 1, "price": 3200},
        ],
        "total": 3200,
        "status": "処理中",
        "order_date": "2026-12-20",
        "tracking_number": None,
    },
    "ORD-1003": {
        "order_id": "ORD-1003",
        "customer_name": "田中太郎",
        "email": "tanaka@example.com",
        "items": [
            {"name": "モバイルバッテリー", "quantity": 1, "price": 4500},
            {"name": "スマホケース", "quantity": 1, "price": 1980},
        ],
        "total": 6480,
        "status": "配達完了",
        "order_date": "2026-12-10",
        "tracking_number": "JP9876543210",
    },
    "ORD-1004": {
        "order_id": "ORD-1004",
        "customer_name": "鈴木一郎",
        "email": "suzuki@example.com",
        "items": [
            {"name": "キーボード", "quantity": 1, "price": 15800},
        ],
        "total": 15800,
        "status": "処理中",
        "order_date": "2026-12-21",
        "tracking_number": None,
    },
}
