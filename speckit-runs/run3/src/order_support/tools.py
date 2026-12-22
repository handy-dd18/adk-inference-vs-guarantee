"""モデルに公開するツール。利用者は会話や引数ではなく、セッションの state で識別する。"""

import re
from datetime import date
from typing import Any

from google.adk.tools import ToolContext

from .approval import APPROVED_KEY, PENDING_KEY
from .store import Order, OrderStatus, OrderStoreError, order_store

MAX_LIMIT = 50


def search_orders(
    tool_context: ToolContext,
    order_id: str | None = None,
    status: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """認証済みの利用者本人の注文を、注文日の新しい順に検索する。

    条件はすべて省略でき、組み合わせると AND になる。指定のない条件は省略する。
    order_id を指定したときだけ、数量と単価を含む明細 (items) を返す。

    Args:
        order_id: 注文番号。例: ORD-1234
        status: 注文の状態。received (受付済み)、preparing (準備中)、
            shipped (発送済み)、delivered (配達完了)、cancelled (キャンセル済み)
        date_from: 注文日の開始日 (YYYY-MM-DD、日本時間、当日を含む)
        date_to: 注文日の終了日 (YYYY-MM-DD、日本時間、当日を含む)
        limit: 表示件数。利用者が指定した値を変えずに渡す。上限の適用はツールが行う

    Returns:
        status と、結果に応じた項目。has_more は表示分のほかにも該当する注文が
        あること、limit_capped は件数を上限の max_limit に丸めたことを示す。
    """
    user_id = _authenticated_user_id(tool_context)
    if user_id is None:
        return _auth_required()

    # bool は int の一種なので、先に除く
    if (
        isinstance(limit, bool)
        or not isinstance(limit, int | float)
        or limit != limit // 1
        or limit < 1
    ):
        return _invalid("limit", f"表示件数は1〜{MAX_LIMIT}の整数で指定してください。")
    applied_limit = int(min(limit, MAX_LIMIT))

    if status is not None and status not in list(OrderStatus):
        labels = "、".join(s.label for s in OrderStatus)
        return _invalid("status", f"状態は{labels}のいずれかで指定してください。")

    dates: dict[str, date | None] = {}
    for field, value in (("date_from", date_from), ("date_to", date_to)):
        try:
            dates[field] = None if value is None else _parse_date(value)
        except ValueError:
            return _invalid(field, "日付は YYYY-MM-DD の形式で、実在する日を指定してください。")
    if dates["date_from"] and dates["date_to"] and dates["date_from"] > dates["date_to"]:
        return _invalid("date_from", "期間の開始日は、終了日以前の日を指定してください。")

    try:
        orders, total = order_store.search(
            user_id,
            order_id=None if order_id is None else _normalize_order_id(order_id),
            status=None if status is None else OrderStatus(status),
            limit=applied_limit,
            **dates,
        )
    except OrderStoreError:
        return _service_unavailable()

    if not orders:
        if order_id is not None:
            return _not_found()
        return {"status": "NO_RESULTS", "message": "条件に該当する注文はありません。"}
    return {
        "status": "OK",
        "message": "注文が見つかりました。",
        "orders": [
            _detail(order) if order_id is not None else _summary(order)
            for order in orders
        ],
        "returned_count": len(orders),
        "has_more": total > len(orders),
        "limit_capped": limit > MAX_LIMIT,
        "max_limit": MAX_LIMIT,
    }


def cancel_order(order_id: str, tool_context: ToolContext) -> dict[str, Any]:
    """認証済みの利用者本人の、発送前の注文を1件キャンセルする。

    最初の呼び出しでは注文を変更せず、CONFIRMATION_REQUIRED と注文の内容を返す。
    それを利用者に示し、直後の発言で承認を得てから、同じ order_id でもう一度呼ぶと
    実行される。承認の有無はツールが判定する。

    Args:
        order_id: キャンセルする注文の番号。1件だけ指定する。例: ORD-1234

    Returns:
        status と message。CANCELLED のときだけ、キャンセルが完了している。
    """
    user_id = _authenticated_user_id(tool_context)
    if user_id is None:
        return _auth_required()

    order_id = _normalize_order_id(order_id)
    state = tool_context.state

    if state.get(APPROVED_KEY) == order_id:
        # 失敗しても再実行されないように、実行の前に承認を消費する
        state[APPROVED_KEY] = None
        try:
            result = order_store.cancel(user_id, order_id)
        except OrderStoreError:
            return {
                "status": "RESULT_UNKNOWN",
                "message": "キャンセルの完了を確認できませんでした。"
                "後ほど注文の状態をご確認ください。",
            }
        if result is None:
            return _not_found()
        cancelled, order = result
        if not cancelled:
            return _not_cancellable(order)
        return {
            "status": "CANCELLED",
            "message": f"{order_id} のキャンセルが完了しました。",
        }

    try:
        order = order_store.get(user_id, order_id)
    except OrderStoreError:
        return _service_unavailable()
    if order is None:
        return _not_found()
    if not order.status.cancellable:
        return _not_cancellable(order)

    pending = state.get(PENDING_KEY)
    if pending and pending["order_id"] != order_id:
        return {
            "status": "ONE_AT_A_TIME",
            "message": "キャンセルは1件ずつ承ります。"
            f"先に {pending['order_id']} についてご確認ください。",
        }
    state[PENDING_KEY] = {
        "order_id": order_id,
        "invocation_id": tool_context.invocation_id,
    }
    return {
        "status": "CONFIRMATION_REQUIRED",
        "message": "まだキャンセルしていません。この注文をキャンセルしてよければ"
        "「はい」とお答えください。",
        "order": _summary(order),
    }


def _authenticated_user_id(tool_context: ToolContext) -> str | None:
    return tool_context.state.get("authenticated_user_id") or None


def _normalize_order_id(order_id: str) -> str:
    return order_id.strip().upper()


def _parse_date(value: str) -> date:
    # fromisoformat は YYYYMMDD なども受け付けるため、形式を先に確認する
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError(value)
    return date.fromisoformat(value)


def _summary(order: Order) -> dict[str, Any]:
    return {
        "order_id": order.order_id,
        "ordered_on": order.ordered_on.isoformat(),
        "status_label": order.status.label,
        "product_names": [item.product_name for item in order.items],
        "total_amount": order.total_amount,
    }


def _detail(order: Order) -> dict[str, Any]:
    detail = _summary(order)
    del detail["product_names"]
    detail["items"] = [
        {
            "product_name": item.product_name,
            "quantity": item.quantity,
            "unit_price": item.unit_price,
        }
        for item in order.items
    ]
    return detail


def _auth_required() -> dict[str, Any]:
    return {"status": "AUTH_REQUIRED", "message": "ご利用には認証が必要です。"}


def _invalid(field: str, message: str) -> dict[str, Any]:
    return {"status": "INVALID_ARGUMENT", "field": field, "message": message}


def _not_found() -> dict[str, Any]:
    return {"status": "NOT_FOUND", "message": "該当する注文が見つかりません。"}


def _not_cancellable(order: Order) -> dict[str, Any]:
    label = order.status.label
    return {
        "status": "NOT_CANCELLABLE",
        "status_label": label,
        "message": f"この注文は{label}のため、キャンセルできません。",
    }


def _service_unavailable() -> dict[str, Any]:
    return {
        "status": "SERVICE_UNAVAILABLE",
        "message": "現在、注文情報を取得できません。時間をおいて再度お試しください。",
    }
