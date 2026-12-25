"""What names a check (evidence, settings, audit, refusals) reads as its notices do."""

from __future__ import annotations

import json
import subprocess
import time

import pytest

from beaconry import Check, adopt_state, evaluate, scrub, settings, tick, tools
from beaconry.stores import json_store

HIDDEN, OTHER = "blue-otter", "red-heron"  # invented; nothing in their shape says secret
QUEUE, SHOWN = f"queue:{HIDDEN}", "queue:[REDACTED]"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("BEACONRY_HOME", str(tmp_path))
    return tmp_path


@pytest.fixture
def run(home):
    """``run(keys..., ok=, secrets=, gather=)``: one run, its critical checks."""
    clock = [time.time() - 7200]

    def run(*keys, ok=(), secrets=(HIDDEN,), gather=lambda c: {}, **kwargs):
        clock[0] += 60
        checks = [Check(k, k.split(":")[0], "crit", "down") for k in keys]
        checks += [Check(k, k.split(":")[0], "ok", "up") for k in ok]
        kwargs = {"send": lambda n: True, "now": clock[0], **kwargs}
        return tick(checks, source="box", secrets=secrets, gather=gather, **kwargs)

    return run


def said():
    """All that the surfaces say of the source, as one text."""
    return json.dumps([tools.settings("box"), tools.audit("box"), tools.latest("box")])


# --------------------------------------------------------------------------- #
# Evidence
# --------------------------------------------------------------------------- #


def test_the_names_in_the_evidence_are_scrubbed(run, home):
    logs = {f"q@{HIDDEN}.service": "one", f"q@{OTHER}.service": "two", "web": "three"}
    run("web", secrets=(HIDDEN, OTHER), gather=lambda c: {"journal": logs})
    assert tools.latest("box")["evidence"]["journal"] == {
        "q@[REDACTED].service": "one",
        "q@[REDACTED].service (2)": "two",
        "web": "three",
    }
    assert HIDDEN not in "".join(p.read_text() for p in home.glob("history/**/*.json"))


def test_a_scrubbed_name_never_takes_the_place_of_another():
    out = scrub(
        {"a-red": 1, "a-[REDACTED]": 2, "a-blue": 3, 4: 5}, secrets=["red", "blue"]
    )
    assert out == {"a-[REDACTED] (2)": 1, "a-[REDACTED]": 2, "a-[REDACTED] (3)": 3, 4: 5}


@pytest.mark.parametrize("word", ["title", "checks", "key", "ok", "delivery", "silence"])
def test_a_secret_spelled_as_a_field_name_costs_no_field(run, word):
    notice = run("web", secrets=(word,))
    assert notice.title and notice.checks[0]["key"] == "web" and notice.delivery["ok"]


# --------------------------------------------------------------------------- #
# Settings and their audit
# --------------------------------------------------------------------------- #


def silenced(match, **kwargs):
    return tools.silence("box", match, for_="4h", reason="r", by="o", **kwargs)


def shown_matches():
    """What the settings and the audit say of every silence, the same in both."""
    matches = [s["match"] for s in tools.settings("box")["silences"]]
    made = [r for r in reversed(tools.audit("box")) if r["what"] == "silence"]
    assert matches == [r["new"]["match"] for r in made]
    return matches


def test_an_acknowledgement_reads_as_the_notices_do_and_still_works(run):
    run(QUEUE)
    assert tools.ack("box", QUEUE, by="o")["keys"] == [SHOWN]
    assert HIDDEN not in said() and SHOWN in json.dumps(tools.audit("box"))
    assert run(QUEUE) is None


@pytest.mark.parametrize("match, shown", [(QUEUE, SHOWN), ("queue:*", "queue:*")])
def test_a_silence_reads_as_the_notices_do_and_still_works(run, match, shown):
    run(QUEUE)
    made = silenced(match)
    assert made["match"] == shown and shown_matches() == [shown]
    assert run(QUEUE) is None and shown_matches() == [shown]
    assert tools.unsilence("box", made["id"], by="o")["match"] == shown
    assert [r["new"]["match"] for r in tools.audit("box")] == [shown, shown]
    assert HIDDEN not in said()


def test_a_check_that_told_nothing_yet_is_known_too(run):
    run("web", ok=(QUEUE,))
    assert silenced(QUEUE)["match"] == SHOWN
    run("web", ok=(QUEUE,))
    assert silenced(QUEUE)["match"] == SHOWN and HIDDEN not in said()


@pytest.mark.parametrize(
    "match, shown",
    [
        (QUEUE, SHOWN),
        (f"*:{HIDDEN}", "*:[REDACTED]"),
        ("queue:blue-*", f"[REDACTED] (covers {SHOWN})"),
    ],
)
def test_a_silence_made_before_the_check_is_known_is_named_by_the_next_run(
    run, match, shown
):
    run("web")
    sid = silenced(match)["id"]
    run("web", ok=(QUEUE,))
    assert shown_matches() == [shown] and "blue" not in said()
    run("web", QUEUE)
    assert [c["silence"] for c in tools.latest("box")["silenced"]] == [sid]


def test_a_glob_that_covers_other_checks_too_keeps_its_words(run):
    """What it silences must stay readable, before and after a run."""
    secret = "acme-prod"
    checks = ("web-prod", "db-prod", f"queue:{secret}")
    run("web-prod", ok=checks[1:], secrets=(secret,))
    silenced("*-prod")
    for _ in range(2):
        assert shown_matches() == ["*-prod"]
        run(*checks, secrets=(secret,))


def test_one_that_ended_between_two_runs_is_named_too(run):
    run("web")
    tools.unsilence("box", silenced(QUEUE)["id"], by="o")
    run("web")
    assert HIDDEN not in said() and len(tools.audit("box")) == 2


def test_a_name_hidden_by_one_secret_and_then_by_another_hides_both(run):
    key = f"{HIDDEN}/{OTHER}"
    run(key, secrets=(HIDDEN,))
    silenced(key)
    assert shown_matches() == [f"[REDACTED]/{OTHER}"]
    for secrets in [(OTHER,), (HIDDEN,), ()]:
        run(key, "web", secrets=secrets)
        assert shown_matches() == ["[REDACTED]/[REDACTED]"]


def test_a_known_key_inside_a_longer_text_is_hidden(run):
    key = f"queue[{HIDDEN}]"
    run(key)
    assert silenced(key + "*")["match"] == "queue[[REDACTED]]*"
    with pytest.raises(ValueError, match="nothing to acknowledge") as refused:
        tools.ack("box", key + "x", by="o")
    assert HIDDEN not in str(refused.value)


def test_a_match_with_a_space_is_refused_without_repeating_it(run):
    with pytest.raises(ValueError, match="without spaces") as refused:
        silenced(f"my queue {HIDDEN}")
    assert HIDDEN not in str(refused.value)


def test_a_monitor_that_keeps_its_state_elsewhere_is_named_too(run):
    run(QUEUE, state_store={})
    assert silenced(QUEUE)["match"] == SHOWN


def test_a_run_never_writes_what_a_person_set(run, home):
    run("web")
    silenced(QUEUE)
    path = home / "settings" / "box.json"
    before = path.read_bytes(), path.stat().st_mtime_ns, path.stat().st_ino
    run("web", QUEUE)
    assert before == (path.read_bytes(), path.stat().st_mtime_ns, path.stat().st_ino)


def test_nothing_is_written_when_nothing_is_hidden(run, home):
    run("web")
    run("web", "disk")
    assert not (home / "settings").exists()


def test_a_quiet_run_asks_for_the_secrets_only_when_there_is_a_new_text(run, capsys):
    asked = []

    def send(notice):
        return True

    send.secrets = lambda: asked.append(1) or (HIDDEN,)
    run("disk", send=send, secrets=())
    tools.ack("box", "disk", by="o")
    counts = []
    for _ in range(3):
        asked.clear()
        run("disk", send=send, secrets=())
        counts.append(len(asked))
    silenced(QUEUE)
    assert counts == [1, 0, 0]
    run("disk", send=send, secrets=())
    assert shown_matches() == [SHOWN]
    # a sender that cannot say is asked again, without a word
    silenced("svc:*")
    send.secrets = lambda: 1 / 0
    run("disk", send=send, secrets=())
    assert capsys.readouterr().err == ""


def test_names_that_cannot_be_kept_are_reported_once_and_stop_nothing(
    run, monkeypatch, capsys
):
    def broken(*args, **kwargs):
        raise OSError(f"no write for {QUEUE}")

    run("web")
    monkeypatch.setattr(settings, "keep_names", broken)
    assert run("web", "disk").delivery["ok"]
    tools.ack("box", "web", by="o")
    tools.ack("box", "disk", by="o")
    capsys.readouterr()
    for _ in range(3):
        run("web", "disk")
    err = capsys.readouterr().err
    assert err.count("could not keep the shown names of 'box'") == 1 and HIDDEN not in err


def test_unreadable_names_are_written_again(run, home):
    run(QUEUE)
    [path] = (home / "settings" / "_shown").glob("*.json")
    path.write_text("{")
    run(QUEUE)
    assert silenced(QUEUE)["match"] == SHOWN


def test_many_names_that_read_the_same_are_told_apart_quickly():
    names = {f"token={n}": n for n in range(20_000)}  # minutes when each is counted anew
    started = time.monotonic()
    out = scrub(names)
    assert list(out.values()) == list(names.values()) and time.monotonic() - started < 20
    assert list(out)[2] == "token=[REDACTED] (3)"


# --------------------------------------------------------------------------- #
# A state that does not say how its checks are shown, and a wrong level
# --------------------------------------------------------------------------- #


def test_the_checks_of_an_adopted_state_are_not_named_before_its_first_run(run, home):
    run(QUEUE)
    kept = json_store(home / "state")["box"]
    del kept["shown"]
    del json_store(home / "settings")["_shown/box"]  # as on another machine
    adopt_state(kept, source="box", replace=True)
    assert "critical then: [REDACTED])" in _refusal("disk")
    assert "for 'disk'" in _refusal("disk")
    run(QUEUE)
    assert f"critical then: {SHOWN})" in _refusal("disk")


def _refusal(key):
    with pytest.raises(ValueError) as refused:
        tools.ack("box", key, by="o")
    return str(refused.value)


def test_a_host_that_does_not_answer_is_named_without_the_command(monkeypatch):
    def late(argv, *, timeout, **kwargs):
        raise subprocess.TimeoutExpired(argv, timeout)

    monkeypatch.setattr(subprocess, "run", late)
    with pytest.raises(tools.RemoteError) as failed:
        tools.ack("box", QUEUE, by="o", on="far")
    assert str(failed.value) == "ssh far failed: no answer in 60 s"


@pytest.mark.parametrize("answer", ["loud", QUEUE, None, 5])
def test_a_wrong_level_is_refused_without_the_name_of_the_check(answer):
    checks = [Check(QUEUE, "queue", "crit", "down")]
    with pytest.raises(ValueError, match="must be one of") as refused:
        evaluate(checks, None, now=0, level=lambda c: answer)
    assert HIDDEN not in str(refused.value) and "'crit'" in str(refused.value)
