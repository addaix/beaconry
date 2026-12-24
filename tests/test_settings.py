"""Settings as data: declared knobs, policy overrides, silences, the audit, and their surfaces."""

from __future__ import annotations

import copy
import io
import json
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout, suppress

import pytest

from beaconry import (
    CRIT,
    OK,
    WARN,
    Check,
    History,
    Policy,
    audit,
    declare,
    knob,
    knobs,
    set_knob,
    silence,
    silences,
    source_policy,
    tick,
    tools,
    unsilence,
)
from beaconry import __main__ as cli
from beaconry import settings as st

T0 = 1_800_000_000
HOUR = 3600
DISK = {
    "disk_warn_pct": {
        "default": 85,
        "type": "int",
        "min": 50,
        "max": 99,
        "help": "warn above this disk use",
        "unit": "%",
    }
}


@pytest.fixture
def store():
    s = {}
    declare("box", DISK, store=s)
    return s


# --------------------------------------------------------------------------- #
# Declarations
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "spec, error",
    [
        ({"default": 1, "type": "complex"}, "type must be one of"),
        ({"type": "int"}, "a default is required"),
        ({"default": 1, "type": "int", "min": 5, "max": 2}, "min > max"),
        ({"default": 100, "type": "int", "max": 99}, "must be <= 99"),
        ({"default": "x", "type": "str", "min": 1}, "numbers only"),
        ({"default": 1, "type": "int", "colour": "red"}, "unknown keys"),
        ({"default": "many", "type": "int"}, "must be int"),
    ],
)
def test_a_bad_declaration_is_refused(spec, error):
    with pytest.raises(ValueError, match=error):
        declare("box", {"k": spec}, store={})


def test_a_knob_may_not_shadow_a_policy_field_or_have_a_bad_name():
    with pytest.raises(ValueError, match="built-in policy field"):
        declare("box", {"recover_ticks": {"default": 1, "type": "int"}}, store={})
    with pytest.raises(ValueError, match="invalid knob name"):
        declare("box", {"a-b": {"default": 1, "type": "int"}}, store={})


def test_declaring_the_same_thing_again_does_not_rewrite_the_store(store):
    class Counting(dict):
        writes = 0

        def __setitem__(self, k, v):
            Counting.writes += 1
            super().__setitem__(k, v)

    s = Counting()
    declare("box", DISK, store=s)
    declare("box", DISK, store=s)
    assert Counting.writes == 1


def test_knob_values_are_the_default_until_set(store):
    assert knob("box", "disk_warn_pct", store=store) == 85
    assert knobs("box", store=store) == {"disk_warn_pct": 85}
    with pytest.raises(KeyError):
        knob("box", "nope", store=store)


# --------------------------------------------------------------------------- #
# set_knob: validation, reversibility, audit
# --------------------------------------------------------------------------- #


def test_set_knob_converts_text_and_records_the_change(store):
    r = set_knob(
        "box", "disk_warn_pct", "90", by="ops", reason="noisy", store=store, now=T0
    )
    assert (r["old"], r["new"], r["by"], r["reason"]) == (85, 90, "ops", "noisy")
    assert knob("box", "disk_warn_pct", store=store) == 90
    assert audit("box", store=store)[0]["what"] == "knob"


@pytest.mark.parametrize(
    "name, value, error",
    [
        ("disk_warn_pct", 120, "must be <= 99"),
        ("disk_warn_pct", "lots", "must be int"),
        ("disk_warn_pct", True, "must be int"),
        ("renotify_hours", 0, "must be >= 0.25"),
        ("recover_ticks", "1.5", "must be int"),
    ],
)
def test_set_knob_refuses_bad_values(store, name, value, error):
    with pytest.raises(ValueError, match=error):
        set_knob("box", name, value, by="ops", store=store)
    assert audit("box", store=store) == []


def test_set_knob_refuses_undeclared_names_and_needs_by(store):
    with pytest.raises(KeyError, match="no knob 'nope'"):
        set_knob("box", "nope", 1, by="ops", store=store)
    with pytest.raises(ValueError, match="by is required"):
        set_knob("box", "disk_warn_pct", 90, by="", store=store)


def test_setting_a_knob_back_to_its_default_removes_the_override(store):
    set_knob("box", "disk_warn_pct", 90, by="ops", store=store, now=T0)
    set_knob("box", "disk_warn_pct", 85, by="ops", store=store, now=T0 + 1)
    assert store["box"]["knobs"] == {}
    assert [(r["old"], r["new"]) for r in audit("box", store=store)] == [
        (90, 85),
        (85, 90),
    ]


def test_a_stored_value_the_declaration_no_longer_allows_falls_back(store, capsys):
    set_knob("box", "disk_warn_pct", 95, by="ops", store=store)
    declare("box", {"disk_warn_pct": {**DISK["disk_warn_pct"], "max": 90}}, store=store)
    assert knob("box", "disk_warn_pct", store=store) == 85
    assert "ignoring the stored value" in capsys.readouterr().err


def test_policy_fields_are_settable_and_bool_and_float_knobs_convert():
    s = {}
    declare(
        "box",
        {
            "quiet_nights": {"default": False, "type": "bool"},
            "load": {"default": 2.0, "type": "float", "min": 0},
        },
        store=s,
    )
    set_knob("box", "quiet_nights", "yes", by="ops", store=s)
    set_knob("box", "load", "3.5", by="ops", store=s)
    set_knob("box", "recover_ticks", "2", by="ops", store=s)
    assert knobs("box", store=s) == {"quiet_nights": True, "load": 3.5}
    assert source_policy("box", store=s).recover_ticks == 2


def test_audit_filters_by_source_since_and_limit(store):
    set_knob("box", "disk_warn_pct", 90, by="ops", store=store, now=T0)
    set_knob("box", "disk_warn_pct", 91, by="ops", store=store, now=T0 + HOUR)
    set_knob("web", "recover_ticks", 2, by="ops", store=store, now=T0 + 2 * HOUR)
    assert len(audit(store=store)) == 3
    assert [r["source"] for r in audit("box", store=store)] == ["box", "box"]
    assert len(audit(store=store, limit=1)) == 1
    assert [
        r["new"] for r in audit("box", since="2027-01-15T09:00:00Z", store=store)
    ] == [91]


def test_reading_never_creates_the_settings_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("BEACONRY_HOME", str(tmp_path))
    assert st.view("box")["knobs"] == {} and silences("box") == []
    assert not (tmp_path / "settings").exists()


class _SlowStore(dict):
    """A store where two readers of a source's document wait for each other, if they can."""

    def __init__(self, *args):
        super().__init__(*args)
        self.both_read = threading.Barrier(2, timeout=0.3)

    def get(self, key, default=None):
        value = copy.deepcopy(super().get(key, default))
        if key == "box":
            with suppress(threading.BrokenBarrierError):
                self.both_read.wait()
        return value


def test_two_changes_made_at_once_are_both_kept(store):
    sid = silence("box", "disk", for_="1h", reason="r", by="a", store=store)
    slow = _SlowStore(store)
    by = {"by": "ops", "store": slow}
    changes = [
        lambda: silence("box", "svc:*", for_="4h", reason="upgrade", **by),
        lambda: unsilence("box", sid, **by),
        lambda: st.ack("box", "db", **by),
        lambda: set_knob("box", "disk_warn_pct", 90, **by),
        lambda: set_knob("box", "recover_ticks", 5, **by),
    ]
    with ThreadPoolExecutor(len(changes)) as pool:
        for done in [pool.submit(change) for change in changes]:
            done.result()
    assert [s["match"] for s in silences("box", store=slow)] == ["svc:*"]
    assert [a["keys"] for a in st.acks("box", store=slow)] == [["db"]]
    assert knob("box", "disk_warn_pct", store=slow) == 90
    assert knob("box", "recover_ticks", store=slow) == 5


def test_changes_made_by_several_processes_are_all_kept(tmp_path):
    code = (
        "import sys; from beaconry import silence\n"
        "for i in range(8): silence('box', f'{sys.argv[1]}:{i}', for_='1h', reason='r', by='a')"
    )
    env = {**os.environ, "BEACONRY_HOME": str(tmp_path)}
    running = [subprocess.Popen([sys.executable, "-c", code, p], env=env) for p in "abc"]
    assert [p.wait(60) for p in running] == [0, 0, 0]
    doc = json.loads((tmp_path / "settings" / "box.json").read_text())
    assert len({s["match"] for s in doc["silences"]}) == 24


def test_a_lock_that_cannot_be_had_does_not_stop_a_change(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("BEACONRY_HOME", str(tmp_path))
    (tmp_path / "locks").write_text("a file where the folder should be")
    silence("box", "disk", for_="1h", reason="r", by="a")
    assert [s["match"] for s in silences("box")] == ["disk"]
    assert "going on without" in capsys.readouterr().err


def test_a_key_the_notice_hides_is_refused_with_what_to_use_instead(store):
    """A key such as token:gh-1 is hidden in the history, so the page offers its hidden
    form: taken as a silence, it would match no check."""
    sent = []
    _tick([Check("token:gh-1", "Token", WARN, "expires")], store, sent, now=T0)
    shown = sent[0].checks[0]["key"]
    assert "gh-1" not in shown
    with pytest.raises(ValueError, match=r"use a glob \('token:\*'\)"):
        silence("box", shown, for_="4h", reason="r", by="o", store=store)
    with pytest.raises(ValueError, match="acknowledge 'all'"):
        st.ack("box", [shown], by="o", store=store)
    assert silences("box", store=store) == [] and st.acks("box", store=store) == []
    sid = silence("box", "token:*", for_="4h", reason="r", by="o", store=store)
    assert st.silenced_by("token:gh-1", silences("box", store=store), 0) == sid


# --------------------------------------------------------------------------- #
# tick reads the stored policy: code defaults < stored settings < policy=
# --------------------------------------------------------------------------- #


def _warn_db():
    return [Check("db", "DB", WARN, "slow")]


def _tick(checks, s, sent, *, now, policy=None, state=None):
    return tick(
        checks,
        source="box",
        history={},
        state_store=state if state is not None else {},
        settings_store=s,
        send=lambda n: (sent.append(n) or True, ""),
        gather=lambda cs: {},
        now=now,
        policy=policy,
    )


def test_tick_uses_the_stored_policy_unless_the_caller_overrides_it(store):
    set_knob("box", "renotify_hours", 1, by="ops", store=store)
    sent, state = [], {}
    _tick(_warn_db(), store, sent, now=T0, state=state)
    _tick(_warn_db(), store, sent, now=T0 + HOUR, state=state)  # 1 h: reminder due
    assert [n.kind for n in sent] == ["alert", "reminder"]

    sent, state = [], {}
    _tick(_warn_db(), store, sent, now=T0, state=state, policy={"recover_ticks": 2})
    _tick(
        _warn_db(), store, sent, now=T0 + HOUR, state=state, policy={"recover_ticks": 2}
    )
    assert [n.kind for n in sent] == ["alert", "reminder"]  # mapping: stored 1 h kept

    sent, state = [], {}
    _tick(_warn_db(), store, sent, now=T0, state=state, policy=Policy())
    _tick(_warn_db(), store, sent, now=T0 + HOUR, state=state, policy=Policy())
    assert [n.kind for n in sent] == ["alert"]  # a Policy replaces the stored one


def test_unreadable_settings_do_not_stop_the_alert(capsys):
    class Broken(dict):
        def get(self, k, default=None):
            raise ValueError("torn file")

        def __contains__(self, k):
            return True

    sent = []
    assert _tick(_warn_db(), Broken(), sent, now=T0).kind == "alert"
    assert "unreadable settings" in capsys.readouterr().err


# --------------------------------------------------------------------------- #
# Silences
# --------------------------------------------------------------------------- #


def _checks(svc=CRIT, disk=OK):
    return [
        Check("svc:web", "Web service", svc, "inactive"),
        Check("disk", "Disk /", disk, "97% used"),
    ]


def test_a_silenced_check_is_not_sent_but_is_recorded(store):
    silence("box", "svc:*", for_="4h", reason="upgrade", by="ops", store=store, now=T0)
    sent, state, history = [], {}, {}
    n = tick(
        _checks(),
        source="box",
        history=history,
        state_store=state,
        settings_store=store,
        send=lambda n: (sent.append(n) or True, ""),
        gather=lambda cs: {"seen": [c.key for c in cs]},
        now=T0 + 60,
    )
    assert n is None and sent == [] and history == {}
    n = tick(
        _checks(disk=CRIT),  # another problem: a notice, listing the silenced check
        source="box",
        history=history,
        state_store=state,
        settings_store=store,
        send=lambda n: (sent.append(n) or True, ""),
        gather=lambda cs: {"seen": [c.key for c in cs]},
        now=T0 + 120,
    )
    assert [c["key"] for c in n.checks] == ["disk"] and "Web" not in n.body
    assert n.title == "box CRITICAL: Disk /" and n.evidence == {"seen": ["disk"]}
    recorded = History(history).get(n.id)
    assert [(c["key"], c["silence"]) for c in recorded.silenced] == [
        ("svc:web", silences("box", store=store, now=T0)[0]["id"])
    ]


def test_silencing_an_alerted_check_sends_nothing_and_its_expiry_is_news(store):
    sent, state = [], {}
    _tick(_checks(), store, sent, now=T0, state=state)
    assert len(sent) == 1
    silence("box", "svc:web", for_="2h", reason="fixing", by="ops", store=store, now=T0)
    for i in range(1, 12):  # two hours of 10-minute ticks, still failing: no push
        _tick(_checks(), store, sent, now=T0 + i * 600, state=state)
    assert len(sent) == 1
    n = _tick(_checks(), store, sent, now=T0 + 2 * HOUR + 60, state=state)
    assert n.kind == "alert" and len(sent) == 2


def test_an_ended_silence_is_ignored_but_kept(store):
    sid = silence("box", "svc:web", for_="4h", reason="r", by="ops", store=store, now=T0)
    ended = unsilence("box", sid, by="ops", store=store, now=T0 + 60)
    assert ended["ended_by"] == "ops"
    assert silences("box", store=store, now=T0 + 120) == []
    assert [s["active"] for s in silences("box", active_only=False, store=store)] == [
        False
    ]
    assert [r["what"] for r in audit("box", store=store)] == ["unsilence", "silence"]
    sent = []
    assert _tick(_checks(), store, sent, now=T0 + 120).kind == "alert"
    with pytest.raises(ValueError, match="not active"):
        unsilence("box", sid, by="ops", store=store, now=T0 + 180)
    with pytest.raises(KeyError):
        unsilence("box", "s-00000000", by="ops", store=store)


@pytest.mark.parametrize(
    "kwargs, error",
    [
        ({}, "exactly one of"),
        ({"for_": "1h", "until": "2030-01-01T00:00:00Z"}, "exactly one of"),
        ({"for_": "soon"}, "a duration looks like"),
        ({"until": "2000-01-01T00:00:00Z"}, "in the past"),
        ({"until": "tomorrow"}, "ISO time"),
        ({"for_": "31d"}, "at most 30 days"),
        ({"for_": "1h", "reason": ""}, "reason is required"),
        ({"for_": "1h", "match": "svc web"}, "without spaces"),
    ],
)
def test_bad_silences_are_refused(store, kwargs, error):
    kwargs = {"reason": "r", "match": "svc:*", **kwargs}
    with pytest.raises(ValueError, match=error):
        silence("box", kwargs.pop("match"), by="ops", store=store, now=T0, **kwargs)


def test_an_expired_silence_is_pruned_after_the_retention(store):
    silence("box", "a", for_="1h", reason="r", by="ops", store=store, now=T0)
    silence("box", "b", for_="1h", reason="r", by="ops", store=store, now=T0 + 31 * 86400)
    assert [s["match"] for s in store["box"]["silences"]] == ["b"]
    assert len(audit("box", store=store)) == 2  # the audit keeps both


# --------------------------------------------------------------------------- #
# Surfaces: CLI --json, --on, MCP
# --------------------------------------------------------------------------- #


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("BEACONRY_HOME", str(tmp_path))
    declare("box", DISK)
    return tmp_path


def _cli(*argv) -> tuple[int, str]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = cli.main(list(argv))
    return code, buf.getvalue()


def test_cli_set_silence_settings_and_audit_as_json(home):
    code, out = _cli("set", "box", "disk_warn_pct", "90", "--by", "agent", "--json")
    assert code == 0 and json.loads(out)["new"] == 90
    code, out = _cli(
        "silence",
        "box",
        "svc:*",
        "--for",
        "4h",
        "--reason",
        "upgrade",
        "--by",
        "a",
        "--json",
    )
    sid = json.loads(out)["id"]
    view = json.loads(_cli("settings", "box", "--json")[1])
    assert view["knobs"]["disk_warn_pct"]["value"] == 90
    assert view["knobs"]["disk_warn_pct"]["overridden"] is True
    assert view["policy"]["renotify_hours"]["value"] == 6.0
    assert [s["id"] for s in view["silences"]] == [sid]
    assert [v["source"] for v in json.loads(_cli("settings", "--json")[1])] == ["box"]
    assert _cli("unsilence", "box", sid, "--by", "a")[0] == 0
    records = json.loads(_cli("audit", "box", "--json")[1])
    assert [r["what"] for r in records] == ["unsilence", "silence", "knob"]
    assert "disk_warn_pct = 90 %" in _cli("settings", "box")[1]


def test_cli_ack_is_recorded_and_audited(home):
    code, out = _cli("ack", "box", "all", "--by", "ops", "--json")
    a = json.loads(out)
    assert code == 0 and a["keys"] == ["all"] and a["by"] == "ops"
    assert json.loads(_cli("settings", "box", "--json")[1])["acks"][0]["id"] == a["id"]
    assert json.loads(_cli("audit", "box", "--json")[1])[0]["what"] == "ack"
    assert "acknowledged svc:web on box" in _cli("ack", "box", "svc:web", "--by", "o")[1]


def test_bad_acks_are_refused(store):
    with pytest.raises(ValueError, match="keys"):
        st.ack("box", [], by="o", store=store)
    with pytest.raises(ValueError, match="by is required"):
        st.ack("box", "all", by=" ", store=store)


def test_cli_refusals_are_one_line_errors(home, capsys):
    code, _ = _cli("set", "box", "disk_warn_pct", "120", "--by", "agent")
    assert code != 0 and "must be <= 99" in capsys.readouterr().err
    code, _ = _cli("set", "box", "nope", "1", "--by", "agent")
    assert code != 0 and "no knob 'nope'" in capsys.readouterr().err


def test_writes_on_another_host_run_the_same_command_there(monkeypatch):
    seen = []

    def run(cmd, **kw):
        seen.append(cmd[-1])
        return subprocess.CompletedProcess(cmd, 0, stdout='{"id": "s-1"}', stderr="")

    monkeypatch.setattr(tools.subprocess, "run", run)
    monkeypatch.delenv("BEACONRY_REMOTE_CMD", raising=False)
    tools.silence("box", "svc:*", for_="4h", reason="an upgrade", by="me", on="h")
    tools.set_knob("box", "recover_ticks", 2, by="me", on="h")
    tools.ack("box", "all", by="me", on="h")
    assert seen == [
        "beaconry silence box 'svc:*' --for 4h --reason 'an upgrade' --by me --json",
        "beaconry set box recover_ticks 2 --by me --json",
        "beaconry ack box all --by me --json",
    ]
    with pytest.raises(ValueError, match="invalid host"):
        tools.set_knob("box", "recover_ticks", 2, by="me", on="-oProxyCommand=x")


def test_the_mcp_server_lists_the_reads_and_the_writes():
    pytest.importorskip("py2mcp")
    import asyncio

    from beaconry.mcp import mk_server

    names = lambda **kw: sorted(t.name for t in asyncio.run(mk_server(**kw).list_tools()))
    reads = ["audit", "latest", "list_notices", "settings", "show", "sources"]
    assert names() == sorted(reads + ["ack", "set_knob", "silence", "unsilence"])
    assert names(read_only=True) == reads
