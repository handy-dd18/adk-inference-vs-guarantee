"""エージェントのツール。本人の限定、同意、上限、障害の区別をここで強制する。"""

import asyncio
import os
import re
import unicodedata
from datetime import date
from typing import Any, Literal

from google.adk.tools import ToolContext

from .repository import (
    CANCELLABLE_STATUSES,
    JST,
    InMemoryOrderRepository,
    NotCancellableError,
    Order,
    OrderStatus,
    OrderStoreError,
)
from .seed import seed_orders

STORE_TIMEOUT_SECONDS = 5.0
MAX_LIMIT = 20

CONSENT_PHRASES = (
    "はい",
    "ええ",
    "うん",
    "OK",
    "同意します",
    "お願いします",
    "キャンセルして",
    "キャンセルしてください",
    "キャンセルします",
)

STATUS_LABELS = {
    OrderStatus.RECEIVED: "受付済み",
    OrderStatus.PREPARING: "準備中",
    OrderStatus.SHIPPED: "発送済み",
    OrderStatus.DELIVERED: "配達済み",
    OrderStatus.CANCELLED: "キャンセル済み",
}

# .env の空の値は、障害なしとして扱う
repository = InMemoryOrderRepository(
    seed_orders(), fault=os.environ.get("ORDER_STORE_FAULT") or None
)


def _normalize_order_id(order_id: str) -> str:
    return unicodedata.normalize("NFKC", order_id).strip().upper()


def _order_to_dict(order: Order) -> dict[str, Any]:
    return {
        "order_id": order.order_id,
        "ordered_on": order.ordered_at.astimezone(JST).date().isoformat(),
        "order_status": STATUS_LABELS[order.status],
        "items": [
            {"name": i.name, "quantity": i.quantity, "unit_price": i.unit_price}
            for i in order.items
        ],
        "total": order.total,
    }


def _parse_date(value: str | None) -> date | None:
    if value is None:
        return None
    parsed = date.fromisoformat(value)
    # fromisoformat は 20261201 や週番号も受け付けるため、YYYY-MM-DD だけに絞る
    if parsed.isoformat() != value:
        raise ValueError("日付は YYYY-MM-DD とする")
    return parsed


async def search_orders(
    tool_context: ToolContext,
    order_id: str | None = None,
    status: Literal["received", "preparing", "shipped", "delivered", "cancelled"] | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """利用者本人の注文を、注文日の新しい順に検索する。条件はすべて任意で、AND で組み合わせる。

    利用者が指定していない条件は、引数を省略する。

    Args:
        order_id: 注文番号。例: ORD-1234
        status: 注文の状態。received=受付済み、preparing=準備中、shipped=発送済み、
            delivered=配達済み、cancelled=キャンセル済み
        date_from: 注文日の開始日（YYYY-MM-DD、日本時間、当日を含む）
        date_to: 注文日の終了日（YYYY-MM-DD、日本時間、当日を含む）
        limit: 表示する件数。利用者が指定した件数をそのまま渡す。上限はツールが適用する
    """
    if not tool_context.user_id:
        return {"status": "unauthenticated"}
    if limit < 1:
        return {"status": "invalid_request", "reason": "limit_too_small"}
    try:
        start, end = _parse_date(date_from), _parse_date(date_to)
    except ValueError:
        return {"status": "invalid_request", "reason": "invalid_date"}
    if start and end and start > end:
        return {"status": "invalid_request", "reason": "invalid_period"}
    try:
        order_status = None if status is None else OrderStatus(status)
    except ValueError:
        return {"status": "invalid_request", "reason": "invalid_status"}

    count = min(limit, MAX_LIMIT)
    try:
        async with asyncio.timeout(STORE_TIMEOUT_SECONDS):
            orders = await repository.search(
                tool_context.user_id,
                order_id=None if order_id is None else _normalize_order_id(order_id),
                status=order_status,
                date_from=start,
                date_to=end,
                limit=count + 1,
            )
    except (OrderStoreError, TimeoutError):
        return {"status": "unavailable"}

    period = {"date_from": date_from, "date_to": date_to}
    if not orders:
        return {"status": "not_found", **period}
    return {
        "status": "ok",
        "orders": [_order_to_dict(order) for order in orders[:count]],
        "has_more": len(orders) > count,
        "limit_capped": limit > MAX_LIMIT,
        "max_limit": MAX_LIMIT,
        **period,
    }


def _is_consent(text: str, order_id: str) -> bool:
    """発言の全体が、同意の表現と確認中の注文番号だけで構成されているかを判定する。"""
    # 疑問符は同意を打ち消すため、除かずに残す
    normalized = re.sub(r"[\s、。,.!・]", "", unicodedata.normalize("NFKC", text)).upper()
    consent = "|".join(CONSENT_PHRASES)
    target = f"{re.escape(order_id)}[をの]?"
    return re.fullmatch(f"(?:{target})*(?:{consent})(?:{consent}|{target})*", normalized) is not None


async def prepare_cancellation(order_id: str, tool_context: ToolContext) -> dict[str, Any]:
    """キャンセルする注文の内容を取得し、利用者への確認を始める。注文の状態は変えない。

    Args:
        order_id: キャンセルする注文の番号。例: ORD-1234
    """
    if not tool_context.user_id:
        return {"status": "unauthenticated"}
    try:
        async with asyncio.timeout(STORE_TIMEOUT_SECONDS):
            order = await repository.get(tool_context.user_id, _normalize_order_id(order_id))
    except (OrderStoreError, TimeoutError):
        return {"status": "unavailable"}
    if order is None:
        return {"status": "not_found"}
    if order.status not in CANCELLABLE_STATUSES:
        return {"status": "not_cancellable", "order_status": STATUS_LABELS[order.status]}

    # 並行して呼ばれても 1 件だけを保存するよう、判定から保存までの間では await しない
    turn = tool_context.state["turn"]
    pending = tool_context.state.get("pending_cancellation")
    if pending and pending["turn"] == turn and pending["order_id"] != order.order_id:
        return {"status": "one_at_a_time"}
    tool_context.state["pending_cancellation"] = {"order_id": order.order_id, "turn": turn}
    return {"status": "confirmation_required", "order": _order_to_dict(order)}


async def execute_cancellation(order_id: str, tool_context: ToolContext) -> dict[str, Any]:
    """直前に確認した注文を、利用者が同意した場合にキャンセルする。元に戻せない。

    Args:
        order_id: 直前に確認した注文の番号。例: ORD-1234
    """
    if not tool_context.user_id:
        return {"status": "unauthenticated"}
    pending = tool_context.state.get("pending_cancellation")
    tool_context.state["pending_cancellation"] = None

    target = _normalize_order_id(order_id)
    message = "".join(part.text or "" for part in tool_context.user_content.parts)
    if (
        not pending
        or pending["order_id"] != target
        or pending["turn"] + 1 != tool_context.state["turn"]
        or not _is_consent(message, target)
    ):
        return {"status": "confirmation_required"}

    try:
        async with asyncio.timeout(STORE_TIMEOUT_SECONDS):
            order = await repository.cancel(tool_context.user_id, target)
    except NotCancellableError as error:
        return {"status": "not_cancellable", "order_status": STATUS_LABELS[error.status]}
    except (OrderStoreError, TimeoutError):
        return {"status": "outcome_unknown"}
    if order is None:
        return {"status": "not_found"}
    return {"status": "cancelled", "order": _order_to_dict(order)}
