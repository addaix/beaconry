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


def test_a_quiet_run_asks_the_sender_only_while_the_settings_name_a_check(run, capsys):
    asked = []

    def send(notice):
        return True

    def quiet():
        asked.clear()
        run("disk", send=send, secrets=())
        return len(asked)

    send.secrets = lambda: asked.append(1) or ()
    run("disk", send=send, secrets=())
    tools.ack("box", "all", by="o")
    assert quiet() == 0
    silenced(QUEUE)
    assert quiet() == 1 and shown_matches() == [QUEUE]
    send.secrets = lambda: 1 / 0  # one that cannot say costs no word
    quiet()
    send.secrets = lambda: (HIDDEN,)  # and what it learns later counts
    quiet()
    assert shown_matches() == [SHOWN] and capsys.readouterr().err == ""


def test_names_that_cannot_be_kept_stop_nothing_and_are_kept_later(
    run, monkeypatch, capsys
):
    def broken(*args, **kwargs):
        raise OSError(f"no write for {QUEUE}")

    run("web")
    silenced(QUEUE)
    with monkeypatch.context() as m:
        m.setattr(settings, "keep_names", broken)
        assert run("web", "disk").delivery["ok"]
        tools.ack("box", "all", by="o")
        for _ in range(3):
            assert run("web", "disk") is None
    err = capsys.readouterr().err
    assert err.count("could not keep the shown names of 'box'") == 1 and HIDDEN not in err
    assert run("web", "disk") is None
    assert shown_matches() == [SHOWN]


@pytest.mark.parametrize("key", ["file:\udcff", 5])
def test_a_key_that_cannot_be_kept_repeats_no_alert(run, key):
    sent, kwargs = [], {"state_store": {}}
    for _ in range(3):
        checks = [Check("web", "Web", "warn", "down"), Check(key, "Odd", "ok", "up")]
        tick(checks, source="box", send=lambda n: sent.append(n) or True, **kwargs)
    assert len(sent) == 1


def test_a_scrubber_that_fails_for_once_hides_no_name_for_good(run):
    def failing(obj, *, secrets=()):
        raise RuntimeError

    run("disk")
    tools.ack("box", "all", by="o")
    silenced("web")
    run("disk", scrub=failing)
    run("disk")
    assert shown_matches() == ["web"]
    assert tools.ack("box", "disk", by="o")["keys"] == ["disk"]


def test_a_name_in_use_is_kept_among_many(run, monkeypatch):
    monkeypatch.setattr(settings, "_NAMES_KEPT", 3)
    run(QUEUE)
    silenced(QUEUE)
    for n in range(3):
        run("web", ok=[f"job:{n}:{k}:{HIDDEN}" for k in range(5)])
        assert shown_matches() == [SHOWN]
    assert len(settings.shown_names("box")) == 1 + 5 + 3


def test_unreadable_names_hide_all_names_and_stop_nothing(run, home, capsys):
    run(QUEUE)
    [path] = (home / "settings" / "_shown").glob("*.json")
    path.write_text("{")
    made = silenced("web")
    assert made["match"] == "[REDACTED]" and made["id"].startswith("s-")
    assert tools.ack("box", "all", by="o")["keys"] == ["all"]
    with pytest.raises(ValueError, match="nothing to acknowledge") as refused:
        tools.ack("box", "disk", by="o")
    assert HIDDEN not in str(refused.value) + said() + capsys.readouterr().err
    assert tools.unsilence("box", made["id"], by="o")["match"] == "[REDACTED]"
    kept = settings.silences("box", active_only=False)
    assert [s["match"] for s in kept] == ["web"]
    assert [v["source"] for v in tools.settings()] == ["box"]


def test_a_reason_names_checks_as_the_notices_do(run):
    run(QUEUE)
    record = tools.set_knob("box", "recover_ticks", 3, by=QUEUE, reason=f"{QUEUE} flaps")
    assert (record["reason"], record["by"]) == (f"{SHOWN} flaps", SHOWN)
    assert record["new"] == 3
    silenced("web*")
    assert tools.audit("box")[1] == {**record, "ts": tools.audit("box")[1]["ts"]}
    assert HIDDEN not in said()


def test_a_silence_is_not_ended_by_its_key_nor_the_key_repeated(run):
    run(QUEUE)
    silenced(QUEUE)
    with pytest.raises(KeyError) as refused:
        tools.unsilence("box", QUEUE, by="o")
    assert "by its id" in str(refused.value) and HIDDEN not in str(refused.value)
    with pytest.raises(KeyError, match="no notice") as unknown:
        tools.show(QUEUE)
    assert HIDDEN not in str(unknown.value)


@pytest.mark.parametrize("key, shown", [(QUEUE, SHOWN), ("web", "web")])
def test_unreadable_names_are_written_again(run, home, capsys, key, shown):
    run(QUEUE)
    [path] = (home / "settings" / "_shown").glob("*.json")
    path.write_text("{")
    run(key)
    assert silenced(key)["match"] == shown
    assert capsys.readouterr().err == ""


def test_names_that_cannot_be_read_for_once_are_not_forgotten(
    run, home, monkeypatch, capsys
):
    mail = f"mail:{HIDDEN}"
    run(QUEUE, ok=(mail,))
    silenced(QUEUE)

    def no_read(*args):
        raise OSError("too many open files")

    for _ in range(3):
        with monkeypatch.context() as m:
            m.setattr(settings, "_read_names", no_read)
            run(QUEUE)
    run(QUEUE, ok=(f"job:{HIDDEN}",))
    assert mail in settings.shown_names("box")
    assert shown_matches() == [SHOWN] and capsys.readouterr().err == ""


def test_a_run_that_knows_not_all_secrets_leaves_a_broken_record(run, home):
    run(QUEUE)
    while run(ok=("web",)):  # until a run is quiet
        pass
    [path] = (home / "settings" / "_shown").glob("*.json")
    path.write_text("{")
    assert run(ok=("web",)) is None and path.read_text() == "{"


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
