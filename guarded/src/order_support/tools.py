"""エージェントに渡すツール。user_id は引数に出さず、セッション state から読む。"""

from google.adk.tools.function_tool import FunctionTool
from google.adk.tools.tool_context import ToolContext

from .domain import InvalidTransitionError, Order, OrderNotFoundError, OrderStatus
from .repository import OrderRepository
from .results import ToolResult, error_result

USER_ID_KEY = "user_id"


def _to_dict(order: Order) -> ToolResult:
    # 所有者の ID は LLM に見せない
    return {
        "order_id": order.order_id,
        "item": order.item,
        "amount_yen": order.amount_yen,
        "status": order.status.value,
        "ordered_on": order.ordered_on.isoformat(),
    }


def _not_found(order_id: str) -> ToolResult:
    return error_result("order_not_found", f"注文 {order_id} は見つかりません。")


def _unauthenticated() -> ToolResult:
    return error_result("unauthenticated", "ログインを確認できないため、注文を扱えません。")


def _user_id(tool_context: ToolContext) -> str | None:
    value = tool_context.state.get(USER_ID_KEY)
    return value if isinstance(value, str) and value else None


def build_tools(repository: OrderRepository) -> list[FunctionTool]:
    def search_orders(
        tool_context: ToolContext,
        keyword: str | None = None,
        status: str | None = None,
        limit: int = 10,
    ) -> ToolResult:
        """ログイン中の利用者の注文を、新しい順に検索する。

        Args:
            keyword: 商品名または注文番号の一部。
            status: pending / paid / shipped / delivered / cancelled のどれか。
            limit: 最大件数。1〜20。
        """
        user_id = _user_id(tool_context)
        if user_id is None:
            return _unauthenticated()
        if status is not None and status not in list(OrderStatus):
            return error_result(
                "invalid_argument",
                f"status は {', '.join(OrderStatus)} のどれかで指定してください。",
            )
        orders = repository.search(
            user_id=user_id,
            keyword=keyword,
            status=OrderStatus(status) if status is not None else None,
            limit=limit,
        )
        return {"status": "success", "orders": [_to_dict(order) for order in orders]}

    def get_order(order_id: str, tool_context: ToolContext) -> ToolResult:
        """注文番号を指定して、ログイン中の利用者の注文を1件取得する。

        Args:
            order_id: 注文番号。例: A-1001
        """
        user_id = _user_id(tool_context)
        if user_id is None:
            return _unauthenticated()
        try:
            order = repository.get(user_id=user_id, order_id=order_id)
        except OrderNotFoundError:
            return _not_found(order_id)
        return {"status": "success", "order": _to_dict(order)}

    def cancel_order(order_id: str, tool_context: ToolContext) -> ToolResult:
        """注文をキャンセルする。発送前の注文だけが対象。実行前に利用者の承認が入る。

        Args:
            order_id: 注文番号。例: A-1001
        """
        user_id = _user_id(tool_context)
        if user_id is None:
            return _unauthenticated()
        try:
            order = repository.transition(
                user_id=user_id, order_id=order_id, target=OrderStatus.CANCELLED
            )
        except OrderNotFoundError:
            return _not_found(order_id)
        except InvalidTransitionError as error:
            return error_result(
                "invalid_transition",
                f"注文 {order_id} は {error.current.value} のため、キャンセルできません。"
                "キャンセルできるのは pending と paid の注文だけです。",
            )
        return {"status": "success", "order": _to_dict(order)}

    return [
        FunctionTool(search_orders),
        FunctionTool(get_order),
        FunctionTool(cancel_order, require_confirmation=True),
    ]
