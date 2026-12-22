import pytest
from conftest import (
    Conversation,
    FaultyStore,
    answer,
    call,
    confirmations,
    make_order,
    text,
    tool_results,
)

from order_support.confirmation import is_consent
from order_support.store import OrderStatus


@pytest.mark.parametrize(
    "message",
    [
        "はい",
        "お願いします",
        "はい、お願いします",
        "はいお願いします",
        "同意します",
        "キャンセルします",
        "キャンセルしてください",
        "はい、キャンセルしてください",
        "ok",
        "yes",
        " はい\n",
        "はい。",
        "はい!",
        "はい\uff01",
        "はい,お願いします",
        "はい\uff0cお願いします。",
        "OK",
        "\uff2f\uff2b",
        "Yes.",
    ],
)
def test_consent(message):
    assert is_consent(message)


@pytest.mark.parametrize(
    "message",
    ["", "。", "いいえ", "はい、でも待って", "はい?", "はいはい", "キャンセルしないでください", "ok?"],
)
def test_not_consent(message):
    assert not is_consent(message)


@pytest.fixture
def store():
    return FaultyStore([make_order("ORD-1001"), make_order("ORD-1002")])


def cancel(*order_ids):
    return [call("cancel_order", order_id=order_id) for order_id in order_ids]


def cancelled(store):
    return [key for key, status in store.statuses().items() if status == OrderStatus.CANCELLED]


async def test_consent_right_after_request_cancels(store):
    conversation = Conversation(store, "user-a", [cancel("ORD-1001"), text("完了しました。")])
    await conversation.say("ORD-1001 をキャンセルして")
    await conversation.say("はい")
    assert cancelled(store) == ["ORD-1001"]


async def test_approval_response_from_client_cancels(store):
    conversation = Conversation(store, "user-a", [cancel("ORD-1001"), text("完了しました。")])
    (confirmation,) = confirmations(await conversation.say("ORD-1001 をキャンセルして"))
    await conversation.say(answer(confirmation, True))
    assert cancelled(store) == ["ORD-1001"]


@pytest.mark.parametrize("reply", ["いいえ", "はい、でも待って"])
async def test_other_reply_does_not_cancel(store, reply):
    conversation = Conversation(store, "user-a", [cancel("ORD-1001"), text("承知しました。")])
    await conversation.say("ORD-1001 をキャンセルして")
    await conversation.say(reply)
    assert cancelled(store) == []


async def test_declined_response_does_not_cancel(store, operation_logs):
    conversation = Conversation(store, "user-a", [cancel("ORD-1001"), text("承知しました。")])
    (confirmation,) = confirmations(await conversation.say("ORD-1001 をキャンセルして"))
    events = await conversation.say(answer(confirmation, False))
    assert tool_results(events, "cancel_order") == [{"status": "declined"}]
    assert cancelled(store) == []
    assert operation_logs() == ["operation=cancel result=rejected"]


async def test_consent_after_question_requires_new_confirmation(store):
    conversation = Conversation(
        store, "user-a", [cancel("ORD-1001"), text("未定です。"), cancel("ORD-1001"), text("完了")]
    )
    await conversation.say("ORD-1001 をキャンセルして")
    await conversation.say("いつ届く?")
    events = await conversation.say("はい")
    assert len(confirmations(events)) == 1
    assert cancelled(store) == []
    await conversation.say("はい")
    assert cancelled(store) == ["ORD-1001"]


async def test_late_approval_response_is_expired(store, operation_logs):
    conversation = Conversation(
        store, "user-a", [cancel("ORD-1001"), text("未定です。"), text("改めて確認します。")]
    )
    (confirmation,) = confirmations(await conversation.say("ORD-1001 をキャンセルして"))
    await conversation.say("いつ届く?")
    events = await conversation.say(answer(confirmation, True))
    assert tool_results(events, "cancel_order") == [{"status": "confirmation_expired"}]
    assert cancelled(store) == []
    assert operation_logs() == ["operation=cancel result=rejected"]


async def test_used_confirmation_cannot_be_reused(store):
    conversation = Conversation(
        store, "user-a", [cancel("ORD-1001"), text("完了しました。"), text("完了済みです。")]
    )
    (confirmation,) = confirmations(await conversation.say("ORD-1001 をキャンセルして"))
    await conversation.say("はい")
    store.put(make_order("ORD-1001"))
    await conversation.say(answer(confirmation, True))
    assert cancelled(store) == []
    assert store.calls.count("cancel") == 1


async def test_multiple_cancels_in_one_response_are_rejected(store, operation_logs):
    conversation = Conversation(
        store,
        "user-a",
        [cancel("ORD-1001", "ORD-1002"), text("1 件ずつ確認します。"), text("どの注文ですか?")],
    )
    events = await conversation.say("全部キャンセルして")
    assert tool_results(events, "cancel_order") == [{"status": "one_at_a_time"}] * 2
    assert confirmations(events) == []
    await conversation.say("はい")
    assert cancelled(store) == []
    assert operation_logs() == ["operation=cancel result=rejected"] * 2


async def test_confirmation_is_not_reused_for_another_order(store):
    conversation = Conversation(
        store, "user-a", [cancel("ORD-1001"), cancel("ORD-1002"), text("完了しました。")]
    )
    await conversation.say("ORD-1001 をキャンセルして")
    await conversation.say("やっぱり ORD-1002 をキャンセルして")
    await conversation.say("はい")
    assert cancelled(store) == ["ORD-1002"]


async def test_consent_without_request_does_nothing(store):
    conversation = Conversation(store, "user-a", [text("ご用件をどうぞ。")])
    events = await conversation.say("はい")
    assert tool_results(events, "cancel_order") == []
    assert cancelled(store) == []
    assert store.calls == []
