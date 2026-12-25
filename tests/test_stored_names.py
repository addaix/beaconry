"""The stored state names a check as the notices show it: without the ``secrets=`` of the
monitor. The alerting must not change with it."""

from __future__ import annotations

import json
import time

import pytest

from beaconry import Check, tick, tools
from beaconry import settings as st
from beaconry.stores import json_store

HIDDEN, OTHER = "blue-otter", "red-heron"  # invented; nothing in their shape says secret


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("BEACONRY_HOME", str(tmp_path))
    return tmp_path


class Monitor:
    """One source's monitor in the default stores; ``run`` is one run, a minute later."""

    def __init__(self, home):
        self.home, self.sent, self.ok = home, [], True
        self.now = time.time() - 7200

    def run(self, *checks, secrets=(HIDDEN, OTHER), topic=()):
        def send(notice):
            self.sent.append(notice)
            return self.ok, "" if self.ok else "timed out"

        send.secrets = lambda: topic
        self.now += 60
        return tick(
            checks, source="box", send=send, gather=lambda c: {}, now=self.now, secrets=secrets
        )

    def titles(self):
        return [n.title for n in self.sent]

    def stored(self):
        return "".join(p.read_text() for p in self.home.rglob("*.json"))


@pytest.fixture
def box(home):
    return Monitor(home)


def crit(key, label="Queue"):
    return Check(key, label, "crit", "down")


def warning(key, label="Queue"):
    return Check(key, label, "warn", "slow")


def ok(key, label="Queue"):
    return Check(key, label, "ok", "up")


def test_the_answer_and_the_refusal_of_an_ack_name_a_check_as_the_notices_do(box):
    box.run(crit("svc:web", "web"))
    box.ok = False
    box.run(crit("svc:web", "web"), crit(f"queue:{HIDDEN}"))
    with pytest.raises(ValueError) as refused:
        tools.ack("box", "disk", by="o")
    assert "queue:[REDACTED]" in str(refused.value) and HIDDEN not in str(refused.value)
    answer = tools.ack("box", "all", by="o")
    assert answer["uncovered"] == ["queue:[REDACTED]"]
    with pytest.raises(ValueError) as refused:
        tools.ack("box", "all", by="o")
    assert "got no answer: queue:[REDACTED]" in str(refused.value)
    assert HIDDEN not in str(refused.value)


def test_nothing_stored_holds_a_literal_secret(box):
    """Whatever part of the state a check goes through, its label included."""
    key, label = f"queue:{HIDDEN}", f"Queue {HIDDEN}"
    box.run(crit(key, label), topic=(OTHER,))
    tools.ack("box", "all", by="o")
    box.run(crit(key, label), warning(OTHER), secrets=[HIDDEN], topic=(OTHER,))
    box.ok = False
    for _ in range(5):  # recovering, resolved, and its "resolved" not delivered
        box.run(ok(key, label), warning(OTHER), warning(f"b:{OTHER}"), topic=(OTHER,))
        state = json.loads((box.home / "state" / "box.json").read_text())
        assert HIDDEN not in box.stored() and OTHER not in box.stored()
    assert state["pending_resolved"][0]["label"] == "Queue [REDACTED]"


def test_an_alert_is_told_once_and_resolved_once(box):
    key = f"queue:{HIDDEN}"
    for _ in range(3):
        box.run(warning(key))
    for _ in range(4):
        box.run(ok(key))
    assert box.titles() == ["box: 1 issue(s)", "box recovered"]


def test_an_acknowledged_check_stops_repeating(box):
    key = f"queue:{HIDDEN}"
    box.run(crit(key))
    box.now = time.time() - 60
    box.run(crit(key))
    tools.ack("box", "all", by="o")
    box.now = time.time()
    box.run(crit(key))
    box.run(crit(key))
    assert box.titles() == ["box CRITICAL: Queue"] * 2


def test_a_silence_and_an_ack_made_with_the_key_itself_still_cover_it(box):
    key = f"queue:{HIDDEN}"
    box.run(crit(key))
    st.ack("box", key, by="o", now=box.now + 1)
    box.run(crit(key))
    assert len(box.sent) == 1
    st.silence("box", f"db:{HIDDEN}", for_="1h", reason="r", by="o", now=box.now)
    box.run(crit(key), crit(f"db:{HIDDEN}"))
    assert len(box.sent) == 1


def test_two_checks_whose_keys_differ_only_in_a_secret_stay_two(box):
    first, second = f"queue:{HIDDEN}", f"queue:{OTHER}"
    box.run(warning(first, "first"), ok(second, "second"))
    box.run(warning(first, "first"), crit(second, "second"))
    assert box.titles() == ["box: 1 issue(s)", "box CRITICAL: second"]
    state = json_store(box.home / "state")["box"]
    assert len(state["alerted"]) == 2 and HIDDEN not in box.stored()


def test_a_state_that_holds_the_key_itself_goes_on(box):
    """Nothing is told again, and the next run renames it."""
    key = f"queue:{HIDDEN}"
    box.run(warning(key), secrets=())
    assert HIDDEN in (box.home / "state" / "box.json").read_text()
    box.run(warning(key))
    assert len(box.sent) == 1
    assert HIDDEN not in (box.home / "state" / "box.json").read_text()


def test_the_sender_is_asked_for_its_secrets_only_when_something_fails(home):
    asked = []

    def send(notice):
        return True

    send.secrets = lambda: asked.append(1) or ()
    tick([ok("db")], source="box", send=send, gather=lambda c: {})
    assert asked == []
