from types import SimpleNamespace

import pytest
from google.adk.events import Event
from google.genai import types

from order_support.approval import check_approval, is_approval

PENDING = {"order_id": "ORD-1001", "invocation_id": "inv-1"}


def event(
    *parts: types.Part, author: str = "order_support", invocation_id: str = "inv-1"
) -> Event:
    return Event(
        author=author,
        invocation_id=invocation_id,
        content=types.Content(parts=list(parts)),
    )


def said(text: str, **kwargs: str) -> list[Event]:
    return [event(types.Part(text=text), **kwargs)]


def run(reply: str, events: list[Event], pending: dict | None = PENDING) -> dict:
    """発言の開始時の callback を実行し、実行後の state を返す。"""
    state = {"pending_cancellation": pending}
    context = SimpleNamespace(
        state=state,
        user_content=types.Content(role="user", parts=[types.Part(text=reply)]),
        session=SimpleNamespace(events=events),
    )
    assert check_approval(context) is None
    return state


@pytest.mark.parametrize(
    "text",
    [
        "はい",
        "はいお願いします",
        "はいキャンセルしてください",
        "はいキャンセルします",
        "はい承認します",
        "お願いします",
        "キャンセルしてください",
        "承認します",
        # 正規化
        "はい。",
        " はい、お願いします！\n",
        "はい\u3000キャンセルしてください",
        "はい､ｷｬﾝｾﾙしてください｡",
    ],
)
def test_approval_phrases(text):
    assert is_approval(text)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "いいえ",
        "はい？",
        "はい?",
        "うん、それでいいよ",
        "はい、でもやっぱりやめます",
        "キャンセルしないでください",
        "たぶん",
        "ORD-1001 をキャンセルしてください",
    ],
)
def test_other_phrases_are_not_approval(text):
    assert not is_approval(text)


def test_approval_right_after_presentation():
    assert run("はい", said("ORD-1001 をキャンセルしますか？")) == {
        "pending_cancellation": None,
        "temp:approved_order_id": "ORD-1001",
    }


THOUGHT = types.Part(text="ORD-1001 を確認する", thought=True)


@pytest.mark.parametrize(
    ("reply", "events"),
    [
        pytest.param("いいえ", said("ORD-1001 を提示"), id="refused"),
        pytest.param("別の件です", said("ORD-1001 を提示"), id="other-topic"),
        pytest.param("はい", [], id="no-response"),
        pytest.param("はい", said("よろしいですか？"), id="no-order-id"),
        pytest.param("はい", said("ORD-1002 を提示"), id="another-order"),
        pytest.param(
            "はい",
            said("ORD-1001 を提示", invocation_id="inv-0"),
            id="another-invocation",
        ),
        pytest.param(
            "はい", said("ORD-1001 をキャンセルして", author="user"), id="user-only"
        ),
        pytest.param("はい", [event(THOUGHT)], id="thought-only"),
    ],
)
def test_not_approved_and_pending_is_cleared(reply, events):
    assert run(reply, events) == {"pending_cancellation": None}


def test_no_pending_cancellation():
    state = run("はい", said("ORD-1001 を提示"), pending=None)
    assert "temp:approved_order_id" not in state
