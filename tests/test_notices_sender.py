"""notices_sender: a beaconry notice reaching a notices channel, tested with its contract kit."""

import sys

import pytest

from notices import Notifier  # noqa: E402
from notices.channels.recording import RecordingChannel  # noqa: E402
from notices.model import Capabilities, FEATURES  # noqa: E402
from notices.testing import no_network  # noqa: E402

from beaconry import History, Notice, notices_sender, notify  # noqa: E402


class PublicRelay(RecordingChannel):
    """A recording channel that the facade treats as a public relay (like ntfy.sh)."""

    capabilities = Capabilities(features=FEATURES, exposure="public")


class Broken(RecordingChannel):
    def send(self, notice, *, at=None, links=None):
        raise ConnectionError("relay down")


def _notifier(channel, *, default=("rec",)):
    return Notifier(
        {"default": list(default)}, ledger={}, channels={channel.name: channel}
    )


def _alert(**kw):
    fields = dict(
        source="box",
        ts="2026-12-04T00:00:00Z",
        kind="alert",
        title="box: 1 issue(s)",
        body="Disk / 91% used",
        priority="high",
        tags=("warning",),
    )
    return Notice(**{**fields, **kw})


def _sent(channel):
    return [e["notice"] for e in channel.outbox if e["op"] == "send"]


def test_the_notice_reaches_the_channel_as_before():
    rec = RecordingChannel("rec")
    send = notices_sender(notifier=_notifier(rec))
    with no_network():
        assert send(_alert()) == (True, "")
    [got] = _sent(rec)
    assert (got.title, got.description) == ("box: 1 issue(s)", "Disk / 91% used")
    assert (got.urgency, got.tags) == ("high", ("warning",))
    assert (got.kind, got.project) == ("alert", "beaconry:box")
    assert got.id.startswith("beaconry/box/alert/2026-12-04T00:00:00Z/")
    assert got.at is None and not got.actions and got.url is None
    assert send.channel == "notices"


@pytest.mark.parametrize(
    "priority, urgency",
    [
        ("min", "min"),
        ("low", "low"),
        ("default", "normal"),
        ("max", "urgent"),
        ("urgent", "urgent"),
        ("5", "urgent"),
        ("1", "min"),
        ("bogus", "normal"),
    ],
)
def test_priorities_map_onto_the_urgency_scale(priority, urgency):
    rec = RecordingChannel("rec")
    with no_network():
        notices_sender(notifier=_notifier(rec))(_alert(priority=priority))
    assert _sent(rec)[0].urgency == urgency


def test_a_repeated_notice_is_a_new_push_not_swallowed_by_the_ledger():
    rec = RecordingChannel("rec")
    send = notices_sender(notifier=_notifier(rec))
    with no_network():
        assert send(_alert(kind="reminder")) == (True, "")
        assert send(_alert(kind="reminder")) == (True, "")
    first, second = _sent(rec)
    assert first.id != second.id and first.title == second.title


def test_a_public_relay_gets_no_title_or_text_unless_revealed():
    relay = PublicRelay("rec")
    with no_network():
        assert notices_sender(notifier=_notifier(relay))(_alert()) == (True, "")
        notices_sender(notifier=_notifier(relay), reveal=True)(_alert())
    hidden, shown = _sent(relay)
    assert "box" not in hidden.title and hidden.description == "" and not hidden.tags
    assert shown.title == "box: 1 issue(s)" and shown.description == "Disk / 91% used"


def test_a_failing_channel_is_a_failed_delivery_with_its_error():
    ok, err = notices_sender(notifier=_notifier(Broken("rec")))(_alert())
    assert ok is False and "rec" in err and "relay down" in err


def test_a_notice_routed_nowhere_is_not_delivered():
    rec = RecordingChannel("rec")
    ok, err = notices_sender(notifier=_notifier(rec, default=()))(_alert())
    assert ok is False and "no channel" in err and rec.outbox == []


def test_a_real_channel_is_held_under_a_test_run_and_not_counted_as_delivered():
    from notices.channels.ntfy import NtfyChannel
    from notices.testing import FakeHttp

    http = FakeHttp()
    ch = NtfyChannel("rec", topic="t0pic", opener=http)
    with no_network():
        ok, err = notices_sender(notifier=_notifier(ch))(_alert())
    assert ok is False and "test run" in err and http.requests == []


def test_settings_build_the_notifier_on_first_send(monkeypatch):
    rec = RecordingChannel("rec")
    built = []

    class Spy(Notifier):
        def __init__(self, settings=None, **kw):
            built.append(settings)
            super().__init__(settings, ledger={}, channels={"rec": rec})

    monkeypatch.setattr("notices.Notifier", Spy)
    send = notices_sender(settings={"default": ["rec"]})
    assert built == []  # nothing is read until a notice is sent
    with no_network():
        send(_alert())
        send(_alert())
    assert built == [{"default": ["rec"]}] and len(_sent(rec)) == 2


def test_a_settings_error_is_a_failed_delivery_not_a_crash():
    ok, err = notices_sender(settings={"bogus": 1})(_alert())
    assert ok is False and "ConfigError" in err


def test_without_notices_installed_the_sender_says_how_to_get_it(monkeypatch):
    monkeypatch.setitem(sys.modules, "notices", None)
    ok, err = notices_sender()(_alert())
    assert ok is False and "reinstall beaconry" in err


def test_notify_records_the_notices_delivery_in_the_history():
    rec, history = RecordingChannel("rec"), {}
    with no_network():
        n = notify(
            _alert(), send=notices_sender(notifier=_notifier(rec)), history=history
        )
    assert n.delivery == {"ok": True, "channel": "notices", "error": ""}
    assert History(history).latest("box").title == "box: 1 issue(s)"


def test_a_partial_delivery_is_ok_and_the_failed_channel_is_reported(capsys):
    good, bad = RecordingChannel("good"), Broken("bad")
    nf = Notifier(
        {"default": ["good", "bad"]}, ledger={}, channels={"good": good, "bad": bad}
    )
    with no_network():
        assert notices_sender(notifier=nf)(_alert()) == (True, "")
    assert len(_sent(good)) == 1
    err = capsys.readouterr().err
    assert "partly delivered" in err and "bad" in err and "relay down" in err


def test_every_channel_failing_is_a_failed_delivery():
    nf = Notifier(
        {"default": ["a", "b"]}, ledger={}, channels={"a": Broken("a"), "b": Broken("b")}
    )
    ok, err = notices_sender(notifier=nf)(_alert())
    assert ok is False and "a: " in err and "b: " in err


def test_the_default_notifier_keeps_no_ledger_on_disk(tmp_path, monkeypatch):
    monkeypatch.setenv("NOTICES_HOME", str(tmp_path))
    built = []

    class Spy(Notifier):
        def __init__(self, settings=None, **kw):
            built.append(kw)
            super().__init__(settings, channels={"rec": RecordingChannel("rec")}, **kw)

    monkeypatch.setattr("notices.Notifier", Spy)
    with no_network():
        assert notices_sender(settings={"default": ["rec"]})(_alert())[0] is True
    [kw] = built
    assert list(kw) == ["ledger"] and type(kw["ledger"]) is dict  # in memory
    assert list(tmp_path.iterdir()) == []


def test_secrets_are_the_resolved_topics_and_tokens(monkeypatch):
    monkeypatch.setenv("NTFY_TOPIC", "env-topic-123")
    monkeypatch.setenv("SLACK_TOK", "xoxb-secret")
    settings = {
        "channels": {
            "phone": {"plugin": "ntfy", "topic": "my-topic-456"},
            "chat": {"plugin": "slack", "token": "env:SLACK_TOK"},
            "gone": {"plugin": "ntfy", "topic": "env:NOT_SET_ANYWHERE"},
        },
        "inbox": {"topic": "inbox-789"},
    }
    send = notices_sender(settings=settings)
    assert set(send.secrets()) == {
        "my-topic-456",
        "xoxb-secret",
        "inbox-789",
        "env-topic-123",
    }


def test_notify_scrubs_the_topic_from_what_it_sends_and_records(monkeypatch):
    monkeypatch.setenv("NTFY_TOPIC", "my-secret-topic-xyz")
    rec, history = RecordingChannel("rec"), {}
    send = notices_sender(notifier=_notifier(rec))
    with no_network():
        notify(
            _alert(body="curl ntfy.sh/my-secret-topic-xyz failed"),
            send=send,
            history=history,
        )
    assert "my-secret-topic-xyz" not in _sent(rec)[0].description
    assert "my-secret-topic-xyz" not in History(history).latest("box").body


# ----- thread=True: one notice for an alert's whole life (#8)


def _threaded(rec, tmp_path):
    return notices_sender(  # a dict stands for the shared ledger that outlives a run
        notifier=Notifier({"default": ["rec"]}, ledger={}, channels={"rec": rec}),
        thread=True,
    )


def test_a_threaded_alert_keeps_one_id_and_a_resolution_withdraws_it(tmp_path):
    rec = RecordingChannel("rec")
    send = _threaded(rec, tmp_path)
    with no_network():
        assert send(_alert())[0] is True
        assert send(_alert(kind="reminder", ts="2026-12-05T00:00:00Z", body="still 91%"))[0] is True
        ids = {e["notice"].id for e in rec.outbox if e["op"] in ("send", "update")}
        assert ids == {"beaconry/thread/box"}
        assert send(_alert(kind="recovered", title="box: ok", body="ok"))[0] is True
    # one push, updated by the reminder, withdrawn by the recovery (nothing new pushed)
    assert [e["op"] for e in rec.outbox] == ["send", "update", "retract"]


def test_a_partial_resolution_updates_the_push_and_does_not_withdraw_it(tmp_path):
    rec = RecordingChannel("rec")
    send = _threaded(rec, tmp_path)
    with no_network():
        send(_alert())
        send(_alert(kind="resolved", title="box: 1 fixed", body="disk ok; helpers still failing"))
    assert [e["op"] for e in rec.outbox] == ["send", "update"]


def test_a_test_notice_does_not_overwrite_the_live_alert(tmp_path):
    rec = RecordingChannel("rec")
    send = _threaded(rec, tmp_path)
    with no_network():
        send(_alert())
        send(_alert(kind="test", title="box: test"))
    ids = [e["notice"].id for e in rec.outbox]
    assert ids[0] == "beaconry/thread/box" and ids[1] != ids[0]
    assert [e["op"] for e in rec.outbox] == ["send", "send"]


class CannotRetract(RecordingChannel):
    def retract(self, *a, **k):
        raise ConnectionError("cannot withdraw")


def test_a_withdrawal_that_fails_is_a_failed_delivery(tmp_path):
    rec = CannotRetract("rec")
    send = _threaded(rec, tmp_path)
    with no_network():
        send(_alert())
        ok, why = send(_alert(kind="recovered", title="box: ok"))
    assert ok is False and "withdraw" in why


class NoRetract(RecordingChannel):
    """A channel with no ``retract`` feature (as notices' macos one): its copy stays."""

    capabilities = Capabilities(
        features=frozenset(FEATURES) - {"retract"}, exposure="public"
    )


def test_a_recovery_is_pushed_when_a_channel_cannot_withdraw_the_alert(tmp_path):
    rec = NoRetract("rec")
    send = _threaded(rec, tmp_path)
    with no_network():
        send(_alert())
        assert send(_alert(kind="recovered", title="box: ok", body="ok")) == (True, "")
    # the alert's push stays on screen, so the recovery goes out as a new notice (#14)
    assert [e["op"] for e in rec.outbox] == ["send", "send"]
    assert rec.outbox[1]["notice"].id != rec.outbox[0]["notice"].id


def test_a_recovery_with_nothing_to_withdraw_is_pushed(tmp_path):
    rec = RecordingChannel("rec")
    send = _threaded(rec, tmp_path)
    with no_network():
        assert send(_alert(kind="recovered", title="box: ok")) == (True, "")
    assert [e["op"] for e in rec.outbox] == ["send"]


def test_two_sources_never_share_a_thread(tmp_path):
    rec = RecordingChannel("rec")
    send = _threaded(rec, tmp_path)
    with no_network():
        send(_alert(source="a"))
        send(_alert(source="b"))
    assert {e["notice"].id for e in rec.outbox if e["op"] == "send"} == {
        "beaconry/thread/a",
        "beaconry/thread/b",
    }


def test_a_resolution_with_no_push_to_withdraw_is_still_fine(tmp_path):
    send = _threaded(RecordingChannel("rec"), tmp_path)
    with no_network():
        assert send(_alert(kind="recovered")) == (True, "")


def test_without_thread_every_notice_is_new_and_a_resolution_is_pushed():
    rec = RecordingChannel("rec")
    send = notices_sender(notifier=_notifier(rec))
    with no_network():
        send(_alert())
        send(_alert(kind="resolved", title="box: resolved"))
    assert len({e["notice"].id for e in rec.outbox if e["op"] == "send"}) == 2


class UpdatesFail(RecordingChannel):
    """Takes a new notice; refuses a change to one while ``down``."""

    down = True

    def update(self, *args, **kw):
        if self.down:
            raise ConnectionError("relay down")
        return super().update(*args, **kw)


def test_an_update_that_did_not_go_out_is_a_failed_delivery_until_it_does(tmp_path):
    rec = UpdatesFail("rec")
    send = _threaded(rec, tmp_path)
    reminder = _alert(kind="reminder", ts="2026-12-05T00:00:00Z", body="still 91%")
    with no_network():
        assert send(_alert()) == (True, "")
        for _ in range(2):  # the first push is still out, and still says the old thing
            ok, why = send(reminder)
            assert ok is False and "relay down" in why
        rec.down = False
        assert send(reminder) == (True, "")
    assert rec.outbox[-1]["notice"].description == "still 91%"


def test_an_alert_back_to_what_it_said_before_a_failed_update_is_delivered(tmp_path):
    rec = UpdatesFail("rec")
    send = _threaded(rec, tmp_path)
    with no_network():
        assert send(_alert()) == (True, "")
        assert send(_alert(kind="reminder", body="still 95%"))[0] is False
        rec.down = False
        for _ in range(2):  # needs a notices that says it again after a failed change
            assert send(_alert()) == (True, "")
    assert rec.outbox[-1]["notice"].description == rec.outbox[0]["notice"].description


def test_an_update_that_reached_one_channel_is_delivered_and_the_other_reported(capsys):
    good, bad = RecordingChannel("good"), UpdatesFail("bad")
    nf = Notifier(
        {"default": ["good", "bad"]}, ledger={}, channels={"good": good, "bad": bad}
    )
    send = notices_sender(notifier=nf, thread=True)
    with no_network():
        send(_alert())
        assert send(_alert(kind="reminder", body="still 91%")) == (True, "")
    err = capsys.readouterr().err
    assert "partly delivered" in err and "bad" in err and "good" not in err
