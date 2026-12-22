"""ツールの戻り値の形と、エラーの記録。"""

import logging
from typing import Any

from opentelemetry import trace

logger = logging.getLogger("order_support")

ToolResult = dict[str, Any]


def error_result(
    error_type: str, message: str, *, cause: BaseException | None = None
) -> ToolResult:
    """構造化エラーを作り、現在の span とログにも残す。

    例外の中身は trace とログだけに出し、LLM には渡さない。
    """
    span = trace.get_current_span()
    span.set_attribute("order_support.error_type", error_type)
    if cause is not None:
        span.record_exception(cause)
    span.set_status(trace.StatusCode.ERROR, error_type)
    logger.warning("tool error: %s", error_type, exc_info=cause)
    return {"status": "error", "error_type": error_type, "message": message}
