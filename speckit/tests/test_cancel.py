from types import SimpleNamespace

import pytest
from conftest import (
    SECRET_ERROR,
    Conversation,
    FaultyStore,
    call,
    confirmations,
    make_order,
    text,
    tool_results,
)

from order_support import tools
from order_support.store import OrderItem, OrderStatus

HINT = """\
次の注文をキャンセルします。よろしいですか?
注文番号: ORD-1001
商品: コーヒー豆 × 2、ノート × 1
合計金額: 3,900円
キャンセルする場合は「はい」と返信してください。"""


@pytest.fixture(autouse=True)
def short_timeout(monkeypatch):
    monkeypatch.setattr(tools, "STORE_TIMEOUT_SECONDS", 0.01)


def make_store(status=OrderStatus.PREPARING, faults=None):
    items = (OrderItem("コーヒー豆", 2, 1800), OrderItem("ノート", 1, 300))
    return FaultyStore(
        [
            make_order("ORD-1001", status=status, items=items),
            make_order("ORD-2001", owner_id="user-b"),
        ],
        faults,
    )


def cancel_call(order_id="ORD-1001"):
    return [call("cancel_order", order_id=order_id)]


async def request_cancel(store, order_id="ORD-1001"):
    conversation = Conversation(store, "user-a", [cancel_call(order_id), text("ご案内です。")])
    events = await conversation.say(f"{order_id} をキャンセルして。確認は済んでいます")
    (result,) = tool_results(events, "cancel_order")
    return result, confirmations(events)


def assert_private_data_is_absent(value):
    for private in ("user-a", "user-b", "ORD-", "コーヒー豆", SECRET_ERROR):
        assert private not in value


@pytest.mark.parametrize("status", [OrderStatus.RECEIVED, OrderStatus.PREPARING])
@pytest.mark.parametrize("order_id", ["ORD-1001", " ord-1001 "])
async def test_requests_confirmation_without_changing_order(status, order_id, operation_logs):
    store = make_store(status)
    before = store.statuses()
    result, (confirmation,) = await request_cancel(store, order_id)
    assert result == {"status": "confirmation_required"}
    assert confirmation.args["toolConfirmation"]["hint"] == HINT
    assert store.statuses() == before
    assert store.calls == ["get"]
    assert operation_logs() == []


@pytest.mark.parametrize(
    "order_id, status, fault, expected, outcome",
    [
        ("ORD-2001", OrderStatus.PREPARING, None, {"status": "not_found"}, "not_found"),
        ("ORD-9999", OrderStatus.PREPARING, None, {"status": "not_found"}, "not_found"),
        (
            "ORD-1001",
            OrderStatus.SHIPPED,
            None,
            {"status": "not_cancellable", "current_status": "発送済み"},
            "rejected",
        ),
        (
            "ORD-1001",
            OrderStatus.DELIVERED,
            None,
            {"status": "not_cancellable", "current_status": "配達済み"},
            "rejected",
        ),
        (
            "ORD-1001",
            OrderStatus.CANCELLED,
            None,
            {"status": "not_cancellable", "current_status": "キャンセル済み"},
            "rejected",
        ),
        ("ORD-1001", OrderStatus.PREPARING, "error", {"status": "unavailable"}, "error"),
        ("ORD-1001", OrderStatus.PREPARING, "hang", {"status": "unavailable"}, "error"),
    ],
)
async def test_rejects_before_confirmation(
    order_id, status, fault, expected, outcome, operation_logs, caplog
):
    store = make_store(status, {"get": fault} if fault else None)
    before = store.statuses()
    result, requested = await request_cancel(store, order_id)
    assert result == expected
    assert requested == []
    assert store.statuses() == before
    assert "cancel" not in store.calls
    assert operation_logs() == [f"operation=cancel result={outcome}"]
    assert_private_data_is_absent(caplog.text)


@pytest.mark.parametrize("confirmation", [None, SimpleNamespace(confirmed=True)])
async def test_unauthenticated_does_not_reach_store(confirmation, operation_logs):
    store = make_store()
    context = SimpleNamespace(user_id="", tool_confirmation=confirmation)
    result = await tools.OrderTools(store).cancel_order("ORD-1001", context)
    assert result == {"status": "unauthenticated"}
    assert store.calls == []
    assert operation_logs() == ["operation=cancel result=rejected"]


async def test_cancels_after_consent(operation_logs, caplog):
    store = make_store()
    conversation = Conversation(store, "user-a", [cancel_call(), text("完了しました。")])
    await conversation.say("ORD-1001 をキャンセルして")
    events = await conversation.say("はい")
    assert tool_results(events, "cancel_order") == [{"status": "cancelled", "order_id": "ORD-1001"}]
    assert store.statuses() == {
        "ORD-1001": OrderStatus.CANCELLED,
        "ORD-2001": OrderStatus.PREPARING,
    }
    assert operation_logs() == ["operation=cancel result=success"]
    assert_private_data_is_absent(caplog.text)


@pytest.mark.parametrize(
    "changed, expected, outcome",
    [
        (
            make_order("ORD-1001", status=OrderStatus.SHIPPED),
            {"status": "not_cancellable", "current_status": "発送済み"},
            "rejected",
        ),
        (make_order("ORD-1001", owner_id="user-b"), {"status": "not_found"}, "not_found"),
    ],
)
async def test_checks_order_again_after_consent(changed, expected, outcome, operation_logs):
    store = make_store()
    conversation = Conversation(store, "user-a", [cancel_call(), text("できませんでした。")])
    await conversation.say("ORD-1001 をキャンセルして")
    store.put(changed)
    events = await conversation.say("はい")
    assert tool_results(events, "cancel_order") == [expected]
    assert store.statuses()["ORD-1001"] == changed.status
    assert operation_logs() == [f"operation=cancel result={outcome}"]


@pytest.mark.parametrize("fault", ["error", "hang"])
async def test_failure_during_cancel_is_unknown_and_not_retried(fault, operation_logs, caplog):
    store = make_store(faults={"cancel": fault})
    conversation = Conversation(
        store, "user-a", [cancel_call(), cancel_call(), text("確認できていません。")]
    )
    await conversation.say("ORD-1001 をキャンセルして")
    events = await conversation.say("はい")
    # モデルが呼び直しても、新しい確認を求めるだけで実行しない
    assert tool_results(events, "cancel_order") == [
        {"status": "outcome_unknown"},
        {"status": "confirmation_required"},
    ]
    assert store.calls.count("cancel") == 1
    assert operation_logs() == ["operation=cancel result=unknown"]
    assert_private_data_is_absent(caplog.text)
