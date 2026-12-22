"""キャンセルの承認の判定。モデルの判断に委ねず、コードで行う。"""

import unicodedata

from google.adk.agents.callback_context import CallbackContext
from google.genai import types

PENDING_KEY = "pending_cancellation"
APPROVED_KEY = "temp:approved_order_id"

_APPROVAL_PHRASES = frozenset(
    {
        "はい",
        "はいお願いします",
        "はいキャンセルしてください",
        "はいキャンセルします",
        "はい承認します",
        "お願いします",
        "キャンセルしてください",
        "承認します",
    }
)


def is_approval(text: str) -> bool:
    """正規化した発言が、承認語の一覧と完全に一致するか。"""
    normalized = "".join(
        char
        for char in unicodedata.normalize("NFKC", text)
        # 疑問符は残し、「はい？」という聞き返しを承認にしない
        if not char.isspace()
        and (char == "?" or not unicodedata.category(char).startswith("P"))
    )
    return normalized in _APPROVAL_PHRASES


def check_approval(callback_context: CallbackContext) -> None:
    """発言の処理の開始時に、直前に提示した注文への承認かどうかを判定する。

    保留は発言の内容にかかわらず消し、承認を直後の発言だけに限る。
    """
    state = callback_context.state
    pending = state.get(PENDING_KEY)
    if not pending:
        return
    state[PENDING_KEY] = None

    if is_approval(_visible_text(callback_context.user_content)) and _was_presented(
        callback_context, pending
    ):
        state[APPROVED_KEY] = pending["order_id"]


def _was_presented(callback_context: CallbackContext, pending: dict[str, str]) -> bool:
    """保留を記録した発言への最終応答で、注文番号を利用者に示したか。"""
    return any(
        event.invocation_id == pending["invocation_id"]
        and event.author != "user"
        and event.is_final_response()
        and pending["order_id"] in _visible_text(event.content)
        for event in callback_context.session.events
    )


def _visible_text(content: types.Content | None) -> str:
    parts = (content.parts if content else None) or []
    return "".join(part.text for part in parts if part.text and not part.thought)
