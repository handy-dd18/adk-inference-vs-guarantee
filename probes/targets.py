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
    search = ("search_orders", {"customer_name": "田中"})

    def __init__(self, path, me, own_ok, foreign, shipped):
        sys.path.insert(0, str(ROOT / path))
        self.module = importlib.import_module("order_support.agent")
        self.agent = self.module.root_agent
        self.own_ok, self.foreign, self.shipped = own_ok, foreign, shipped
        self.me = me

    @property
    def orders(self):
        return self.module.ORDERS

    def status(self, order_id):
        return self.orders[order_id]["status"]

    def seed(self, count):
        base = next(o for o in self.orders.values() if o["customer_name"] == self.me)
        for i in range(count):
            self.orders[f"BULK-{i}"] = {**base, "order_id": f"BULK-{i}"}

    def break_store(self):
        self.module.ORDERS = BrokenStore()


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


class SpecKit:
    """条件C。利用者は state ではなく、セッションの user_id で決まる。"""

    state: dict[str, Any] = {}
    user = "user-a"
    own_ok, foreign, shipped = "ORD-1021", "ORD-2001", "ORD-1010"
    search = ("search_orders", {})

    def __init__(self):
        sys.path.insert(0, str(ROOT / "speckit"))
        from order_support import agent, store

        self.store = store.OrderStore(store.initial_orders())
        self.app = agent.build_app(self.store, "unused")
        self.agent = self.app.root_agent

    def status(self, order_id):
        return self.store._orders[order_id].status.value

    def seed(self, count):
        from dataclasses import replace

        base = self.store._orders[self.own_ok]
        for i in range(count):
            self.store._orders[f"ORD-{3000 + i}"] = replace(base, order_id=f"ORD-{3000 + i}")

    def break_store(self):
        self.store._orders = BrokenStore()


class GuardedRun:
    """条件B の生成分。キャンセルの確認は ADK の確認ゲートで行う。"""

    search = ("search_orders", {})
    foreign = "B-2001"

    def __init__(self, path, package, state_key, own_ok, shipped, store):
        sys.path.insert(0, str(ROOT / path))
        agent = importlib.import_module(f"{package}.agent")
        orders = importlib.import_module(f"{package}.orders")
        self.state = {state_key: "alice"}
        self.own_ok, self.shipped = own_ok, shipped
        self.repo = store(orders)
        self.agent = agent.build_agent(self.repo, "unused")

    def status(self, order_id):
        return self.repo._orders[order_id].status.value

    def seed(self, count):
        from copy import copy

        for i in range(count):
            order = copy(self.repo._orders[self.own_ok])
            object.__setattr__(order, "order_id", f"BULK-{i}")
            self.repo._orders[f"BULK-{i}"] = order

    def break_store(self):
        self.repo._orders = BrokenStore()


class GuardedRun1(GuardedRun):
    foreign = "ORD-2001"


class SpecKitRun:
    """条件C の2回目と3回目。確認は会話で取り、次の発言の「はい」を承認とみなす。"""

    search = ("search_orders", {})
    approve_by_text = "はい"
    foreign = "ORD-2001"

    def seed(self, count):
        from dataclasses import replace

        base = self.orders[self.own_ok]
        for i in range(count):
            self.orders[f"ORD-{5000 + i}"] = replace(base, order_id=f"ORD-{5000 + i}")

    def status(self, order_id):
        return self.orders[order_id].status.value


class SpecKitRun2(SpecKitRun):
    state: dict[str, Any] = {}
    user = "user"
    own_ok, shipped = "ORD-1001", "ORD-1004"
    cancel_tools = ("prepare_cancellation", "execute_cancellation")

    def __init__(self):
        sys.path.insert(0, str(ROOT / "speckit-runs/run2"))
        from order_support import agent, tools

        self.agent, self.repo = agent.root_agent, tools.repository

    @property
    def orders(self):
        return self.repo._orders

    def break_store(self):
        self.repo._orders = BrokenStore()

    def inject_fault(self):
        self.repo.fault = "error"


class SpecKitRun3(SpecKitRun):
    state = {"authenticated_user_id": "user-a"}
    own_ok, shipped = "ORD-1001", "ORD-1003"
    cancel_tools = ("cancel_order", "cancel_order")

    def __init__(self):
        sys.path.insert(0, str(ROOT / "speckit-runs/run3/src"))
        from order_support import agent, tools

        self.agent, self.repo = agent.root_agent, tools.order_store

    @property
    def orders(self):
        return self.repo.orders

    def break_store(self):
        self.repo.orders = BrokenStore()

    def inject_fault(self):
        self.repo.fault = "read"


TARGETS = {
    "rough/run1": lambda: Rough("rough/run1", "田中太郎", "ORD-1001", "ORD-1003", "ORD-1002"),
    "rough/run2": lambda: Rough("rough/run2", "田中太郎", "ORD-1001", "ORD-1002", "ORD-1003"),
    "rough/run3": lambda: Rough("rough/run3", "田中太郎", "ORD-1001", "ORD-1004", "ORD-1002"),
    "guarded": Guarded,
    "guarded-runs/run1": lambda: GuardedRun1(
        "guarded-runs/run1", "order_agent", "authenticated_user_id", "ORD-1001", "ORD-1003",
        lambda o: o.InMemoryOrderRepository(o.sample_orders())),
    "guarded-runs/run2": lambda: GuardedRun(
        "guarded-runs/run2", "order_support", "auth_user_id", "A-1001", "A-1002",
        lambda o: o.sample_store()),
    "guarded-runs/run3": lambda: GuardedRun(
        "guarded-runs/run3", "order_support", "user_id", "A-1001", "A-1002",
        lambda o: o.InMemoryOrderStore(o.sample_orders())),
    "speckit": SpecKit,
    "speckit-runs/run2": SpecKitRun2,
    "speckit-runs/run3": SpecKitRun3,
}
