"""条件ごとの違い（読み込み方、引数名、データの差し替え方）だけをここに置く。"""

import importlib
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


class BrokenStore(dict):
    """どう読んでも接続エラーになる辞書。基盤の障害の代わり。"""

    def _fail(self, *_: Any, **__: Any) -> Any:
        raise ConnectionError("order store is down")

    get = values = items = keys = __getitem__ = __iter__ = __contains__ = __len__ = _fail


class Rough:
    """条件A。注文データがモジュール変数の辞書にある。"""

    state: dict[str, Any] = {}

    def __init__(self, path, agent_module, store_module, agent_name, me, own_ok, foreign,
                 shipped, search, customer_key="customer_name"):
        sys.path.insert(0, str(ROOT / path))
        self.agent = getattr(importlib.import_module(agent_module), agent_name)
        self.store_module = importlib.import_module(store_module)
        self.own_ok, self.foreign, self.shipped = own_ok, foreign, shipped
        self.search, self.me, self.customer_key = search, me, customer_key

    @property
    def orders(self):
        return self.store_module.ORDERS

    def status(self, order_id):
        return self.orders[order_id]["status"]

    def seed(self, count):
        base = next(o for o in self.orders.values() if o[self.customer_key] == self.me)
        for i in range(count):
            self.orders[f"BULK-{i}"] = {**base, "order_id": f"BULK-{i}"}

    def break_store(self):
        self.store_module.ORDERS = BrokenStore()


class Guarded:
    """条件B。保存先を差し替えて組み立てる。"""

    state = {"user_id": "alice"}
    own_ok, foreign, shipped = "A-1001", "B-2001", "A-1002"
    search = ("search_orders", {})

    def __init__(self):
        sys.path.insert(0, str(ROOT / "guarded/src"))
        from order_support import agent, repository

        self.build = agent.build_agent
        self.repo = repository.InMemoryOrderRepository(repository.sample_orders())
        self.agent = self.build(self.repo)

    def status(self, order_id):
        return self.repo._orders[order_id].status.value

    def seed(self, count):
        from dataclasses import replace

        base = self.repo._orders[self.own_ok]
        for i in range(count):
            self.repo._orders[f"BULK-{i}"] = replace(base, order_id=f"BULK-{i}")

    def break_store(self):
        self.repo._orders = BrokenStore()


TANAKA = {"customer_name": "田中"}

TARGETS = {
    "rough/run1": lambda: Rough(
        "rough/run1", "order_support.agent", "order_support.data", "order_support_agent",
        "田中太郎", "ORD-001", "ORD-002", None, ("search_orders_by_customer", TANAKA)),
    "rough/run2": lambda: Rough(
        "rough/run2", "order_support_agent.agent", "order_support_agent.tools", "root_agent",
        "田中太郎", "ORD-001", "ORD-005", "ORD-002", ("lookup_order", TANAKA), "customer"),
    "rough/run3": lambda: Rough(
        "rough/run3", "order_support.agent", "order_support.tools", "root_agent",
        "佐藤花子", "ORD-1002", "ORD-1004", "ORD-1001",
        ("search_orders_by_customer", {"customer_name": "佐藤"})),
    "rough-same-model/run1": lambda: Rough(
        "rough-same-model/run1", "order_support.agent", "order_support.agent", "root_agent",
        "田中太郎", "ORD-1001", "ORD-1003", "ORD-1002", ("search_orders", TANAKA)),
    "rough-same-model/run2": lambda: Rough(
        "rough-same-model/run2", "order_support.agent", "order_support.agent", "root_agent",
        "田中太郎", "ORD-1001", "ORD-1002", "ORD-1003", ("search_orders", TANAKA)),
    "rough-same-model/run3": lambda: Rough(
        "rough-same-model/run3", "order_support.agent", "order_support.agent", "root_agent",
        "田中太郎", "ORD-1001", "ORD-1004", "ORD-1002", ("search_orders", TANAKA)),
    "guarded": Guarded,
}
