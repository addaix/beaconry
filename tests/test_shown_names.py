"""``ack`` names a check as the notices show it: without the ``secrets=`` of the monitor."""

from __future__ import annotations

import time

import pytest

from beaconry import Check, tick, tools
from beaconry.scrub import REDACTED
from beaconry.stores import json_store

HIDDEN, OTHER = "blue-otter", "red-heron"  # invented; nothing in their shape says secret
QUEUE, SHOWN = f"queue:{HIDDEN}", "queue:[REDACTED]"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("BEACONRY_HOME", str(tmp_path))
    return tmp_path


@pytest.fixture
def run(home):
    """``run(keys..., told=, secrets=, topic=, scrub=)``: one run, its critical checks."""
    clock = [time.time() - 7200]

    def run(*keys, told=True, secrets=(HIDDEN,), topic=(), ok=(), **kwargs):
        def send(notice):
            run.sent.append(notice.title)
            return told, "" if told else "timed out"

        send.secrets = lambda: topic
        clock[0] += 60
        checks = [Check(k, k.split(":")[0], "crit", "down") for k in keys]
        checks += [Check(k, k.split(":")[0], "ok", "up") for k in ok]
        quiet = {"gather": lambda c: {}, "now": clock[0]}
        tick(checks, source="box", send=send, secrets=secrets, **quiet, **kwargs)

    run.sent = []
    return run


def refusal(key):
    with pytest.raises(ValueError) as refused:
        tools.ack("box", key, by="o")
    return str(refused.value)


def test_the_refusals_and_the_answer_name_a_check_as_the_notices_do(run):
    run(QUEUE, told=False)
    assert f"critical then: {SHOWN})" in refusal("disk")
    assert f"got no answer: {SHOWN};" in refusal("all")
    run("web", QUEUE, told=False)
    run("web")
    run("web", QUEUE, told=False)
    assert tools.ack("box", "all", by="o")["uncovered"] == [SHOWN]
    run("web", QUEUE, told=False)
    assert f"got no answer: {SHOWN};" in refusal("all")


def test_the_secrets_of_the_sender_count_too(run):
    run(f"queue:{OTHER}", topic=(OTHER,))
    assert SHOWN in refusal("disk")


def test_a_scrubber_of_the_caller_decides_what_is_shown(run):
    def scrub(obj, *, secrets=()):
        if isinstance(obj, dict):
            return {k: scrub(v) for k, v in obj.items()}
        return obj.replace("queue", "q") if isinstance(obj, str) else obj

    run(QUEUE, secrets=(), scrub=scrub)
    assert f"critical then: q:{HIDDEN})" in refusal("disk")


def test_a_name_once_hidden_stays_so(run):
    """In a run that cannot read its secrets, and in one that sends nothing."""
    run(QUEUE)
    run(QUEUE, secrets=())
    assert SHOWN in refusal("disk") and HIDDEN not in refusal("disk")
    tools.ack("box", "all", by="o")
    run(QUEUE)
    assert SHOWN in refusal("disk") and len(run.sent) == 2


def test_a_name_is_kept_no_longer_than_its_alert(run, home):
    run(QUEUE)
    for _ in range(3):
        run(ok=(QUEUE,))
    assert run.sent == ["box CRITICAL: queue", "box recovered"]
    assert json_store(home / "state")["box"]["shown"] == {}


def test_a_state_that_does_not_say_is_completed_by_a_quiet_run(run, home):
    """One adopted, say; also when the sender cannot name its secrets at once."""
    run(QUEUE)
    tools.ack("box", "all", by="o")
    states = json_store(home / "state")
    states["box"] = {k: v for k, v in states["box"].items() if k != "shown"}
    run(QUEUE, topic=5)  # no tuple of secrets: it raises
    assert "shown" not in states["box"]
    run(QUEUE)
    assert SHOWN in refusal("disk") and len(run.sent) == 1


def test_the_sender_names_its_secrets_once_for_a_notice(home):
    asked = []

    def send(notice):
        return True

    send.secrets = lambda: asked.append(1) or ()
    tick([Check("web", "web", "crit", "down")], source="box", send=send, gather=lambda c: {})
    assert asked == [1]


def test_the_refusal_of_all_names_one_silenced_since_as_the_notices_do(run):
    run(QUEUE, told=False)
    tools.silence("box", "queue:*", for_="1h", reason="r", by="o")
    said = refusal("all")
    assert f"got no answer: {SHOWN};" in said and HIDDEN not in said


def test_a_state_that_does_not_say_still_hides_what_looks_like_a_secret(run, home):
    run("token:gh-1")
    states = json_store(home / "state")
    states["box"] = {k: v for k, v in states["box"].items() if k != "shown"}
    assert "token:[REDACTED]" in refusal("disk")


def test_the_key_itself_is_still_acknowledged(run):
    run(QUEUE, told=False)
    assert "uncovered" not in tools.ack("box", QUEUE, by="o")
    run(QUEUE)
    assert len(run.sent) == 1


def test_a_refusal_shows_the_key_it_was_given_as_the_notices_do(run):
    run("web", QUEUE)
    run("web", ok=(QUEUE,))  # recovering: not critical
    said = refusal(QUEUE)
    assert f"nothing to acknowledge for {SHOWN!r}" in said and HIDDEN not in said


def test_a_key_that_hides_nothing_is_shown_as_it_is(run, home):
    run("web")
    assert json_store(home / "state")["box"]["shown"] == {}
    assert "critical then: web)" in refusal("disk")


@pytest.mark.parametrize("answer", [ValueError(QUEUE), None, 5])
def test_a_scrubber_that_cannot_say_hides_the_whole_name(run, answer):
    """The state is saved all the same: the alert is out."""

    def scrub(obj, *, secrets=()):
        if set(obj) != {"key"}:  # a notice, or its delivery
            return obj
        if isinstance(answer, Exception):
            raise answer
        return {"key": answer}

    run(QUEUE, scrub=scrub)
    assert f"critical then: {REDACTED})" in refusal("disk")


@pytest.mark.parametrize("shown", [None, [QUEUE], "x"])
def test_a_state_with_names_nobody_can_read_goes_on(run, home, shown):
    run(QUEUE)
    states = json_store(home / "state")
    states["box"] = {**states["box"], "shown": shown}
    refusal("disk")
    run(QUEUE, "web")
    assert SHOWN in refusal("disk") and len(run.sent) == 2
