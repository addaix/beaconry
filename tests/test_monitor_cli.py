"""tick end to end (gather, scrub, send, record), the channels, and the CLI's outputs."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import types
from contextlib import redirect_stdout

import pytest

from beaconry import (
    Check,
    History,
    adopt_state,
    notify,
    ntfy_sender,
    send_test,
    tick,
    tools,
)
from beaconry import __main__ as cli
from beaconry.channels import correspond_sender, read_topic
from beaconry.scrub import REDACTED

T0 = 1_800_000_000

# --------------------------------------------------------------------------- #
# tick
# --------------------------------------------------------------------------- #


def _failing():
    return [
        Check(
            "svc",
            "Service app",
            "warn",
            "inactive",
            detail="app is down",
            remedy="restart the app",
            evidence_units=("app.service",),
        ),
        Check("disk", "Disk /", "ok", "10% used"),
    ]


def test_tick_gathers_scrubs_sends_and_records():
    history, state, sent = {}, {}, []

    def gather(checks):
        assert [c.key for c in checks] == ["svc"]
        return {"journal": {"app.service": "started with token=s3cr3t on topic-xyz"}}

    def send(notice):
        sent.append(notice)
        return True, ""

    send.channel = "fake"
    n = tick(
        _failing(),
        source="box",
        history=history,
        state_store=state,
        send=send,
        gather=gather,
        now=T0,
        secrets=["topic-xyz"],
    )
    assert sent == [n]
    log = n.evidence["journal"]["app.service"]
    assert "s3cr3t" not in log and "topic-xyz" not in log and REDACTED in log
    assert n.delivery == {"ok": True, "channel": "fake", "error": ""}
    rec = History(history).get(n.id)
    assert rec.checks[0]["remedy"] == "restart the app" and rec.evidence == n.evidence
    assert state["box"]["sig"] != "OK"
    assert (
        tick(
            _failing(),
            source="box",
            history=history,
            state_store=state,
            send=send,
            gather=gather,
            now=T0 + 60,
        )
        is None
    )
    assert len(history) == 1


def test_a_failed_delivery_is_recorded_with_its_error():
    history, state = {}, {}
    n = tick(
        _failing(),
        source="box",
        history=history,
        state_store=state,
        send=lambda notice: (False, "ntfy down"),
        gather=lambda cs: {},
        now=T0,
    )
    assert n.delivery["ok"] is False and n.delivery["error"] == "ntfy down"
    assert History(history).get(n.id).delivery["ok"] is False
    assert "attempt" in state["box"] and "sig" not in state["box"]


def test_a_crashing_gatherer_or_sender_does_not_lose_the_notice():
    def boom(*a):
        raise RuntimeError("nope")

    history = {}
    n = tick(
        _failing(),
        source="box",
        history=history,
        state_store={},
        send=boom,
        gather=boom,
        now=T0,
    )
    assert "RuntimeError" in n.evidence["gather_error"]
    assert n.delivery["ok"] is False and "RuntimeError" in n.delivery["error"]
    assert len(history) == 1


def test_send_test_records_a_test_notice():
    history = {}
    n = send_test("box", history=history, send=lambda notice: (True, ""), now=T0)
    assert n.kind == "test" and History(history).latest("box").kind == "test"


# --------------------------------------------------------------------------- #
# channels
# --------------------------------------------------------------------------- #


def test_ntfy_sender_without_a_topic_fails_cleanly(monkeypatch):
    monkeypatch.delenv("NTFY_TOPIC", raising=False)
    ok, err = ntfy_sender()(_dummy_notice())
    assert ok is False and "no ntfy topic" in err


def _dummy_notice():
    from beaconry import Notice

    return Notice(source="box", ts="2026-12-04T00:00:00Z", title="t", body="b")


def test_ntfy_sender_posts_title_priority_tags_and_body(monkeypatch):
    seen = {}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"{}"

    def urlopen(req, timeout):
        seen.update(url=req.full_url, data=req.data, headers=dict(req.header_items()))
        return Resp()

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    n = _dummy_notice()
    n.title, n.tags, n.priority = "box: 1 issue(s) ⚠", ("warning",), "high"
    send = ntfy_sender(topic="t0pic", base_url="https://example.invalid")
    assert send(n) == (True, "")
    assert seen["url"] == "https://example.invalid/t0pic" and seen["data"] == b"b"
    assert (
        seen["headers"]["Title"] == "box: 1 issue(s) "
        and seen["headers"]["Tags"] == "warning"
    )
    assert send.secrets() == ("t0pic",)


def test_read_topic_from_an_env_file_or_a_bare_file(tmp_path, monkeypatch):
    monkeypatch.delenv("NTFY_TOPIC", raising=False)
    env = tmp_path / "monitor.env"
    env.write_text("# config\nOTHER=1\nNTFY_TOPIC=abc\n")
    assert read_topic(topic_file=env) == "abc"
    bare = tmp_path / "topic"
    bare.write_text("xyz\n")
    assert read_topic(topic_file=bare) == "xyz"
    assert read_topic(topic_file=tmp_path / "missing") == ""


def test_correspond_sender_uses_correspond_send(monkeypatch):
    calls = []
    fake = types.SimpleNamespace(
        send=lambda ref, text, **kw: (
            calls.append((ref, text, kw)) or types.SimpleNamespace(ok=True, error=None)
        )
    )
    monkeypatch.setitem(sys.modules, "correspond", fake)
    assert correspond_sender("ntfy:")(_dummy_notice()) == (True, "")
    assert calls == [("ntfy:", "b", {"title": "t", "priority": "normal"})]


# --------------------------------------------------------------------------- #
# CLI and tools
# --------------------------------------------------------------------------- #


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("BEACONRY_HOME", str(tmp_path))
    tick(
        _failing(),
        source="box",
        state_store={},
        send=lambda n: (True, ""),
        gather=lambda cs: {"journal": {"app.service": "line1\nline2"}},
        now=T0,
    )
    return tmp_path


def _cli(*argv) -> tuple[int, str]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = cli.main(list(argv))
    return code, buf.getvalue()


def test_latest_json_has_the_notice_checks_and_evidence(home):
    code, out = _cli("latest", "box", "--json")
    n = json.loads(out)
    assert code == 0 and n["source"] == "box" and n["kind"] == "alert"
    assert n["checks"][0]["remedy"] == "restart the app"
    assert n["evidence"]["journal"]["app.service"] == "line1\nline2"
    assert n["delivery"]["ok"] is True


def test_latest_human_output_is_short(home):
    code, out = _cli("latest")
    assert code == 0 and "box: 1 issue(s)" in out and "remedy: restart the app" in out
    assert "app.service (2 journal lines)" in out


def test_list_show_and_sources(home):
    code, out = _cli("list", "--since", "100000d", "--json")
    hits = json.loads(out)
    assert code == 0 and [h["source"] for h in hits] == ["box"] and hits[0]["delivered"]
    code, out = _cli("show", hits[0]["id"], "--json")
    assert json.loads(out)["id"] == hits[0]["id"]
    assert json.loads(_cli("sources", "--json")[1]) == ["box"]
    assert hits[0]["id"] in _cli("list", "box")[1]


def test_unknown_id_is_a_one_line_error(home, capsys):
    code, _ = _cli("show", "box/19990101T000000Z-000000")
    assert code != 0 and "no notice" in capsys.readouterr().err


def test_empty_history(tmp_path, monkeypatch):
    monkeypatch.setenv("BEACONRY_HOME", str(tmp_path))
    assert _cli("latest", "--json") == (0, "null\n")
    assert _cli("latest")[1].strip() == "no notices"


def test_on_host_runs_the_same_command_remotely(monkeypatch):
    seen = {}

    def run(cmd, **kw):
        seen["cmd"] = cmd
        return subprocess.CompletedProcess(
            cmd, 0, stdout='{"id": "box/x", "kind": "alert"}', stderr=""
        )

    monkeypatch.setattr(tools.subprocess, "run", run)
    monkeypatch.delenv("BEACONRY_REMOTE_CMD", raising=False)
    assert tools.latest("box", kind="alert", on="somehost") == {
        "id": "box/x",
        "kind": "alert",
    }
    assert seen["cmd"][0] == "ssh" and seen["cmd"][-3:] == [
        "--",
        "somehost",
        "beaconry latest box --kind alert --json",
    ]
    assert "BatchMode=yes" in seen["cmd"]
    tools.list_notices(q="disk full", on="somehost")
    assert seen["cmd"][-1] == "beaconry list --q 'disk full' --limit 50 --json"


def test_a_host_that_is_an_ssh_option_is_refused(monkeypatch, capsys):
    monkeypatch.setattr(tools.subprocess, "run", lambda *a, **k: pytest.fail("ran ssh"))
    with pytest.raises(ValueError):
        tools.latest(on="-oProxyCommand=touch x")
    code, _ = _cli("sources", "--on=-oProxyCommand=x")
    assert code != 0 and "invalid host" in capsys.readouterr().err


def test_a_failing_remote_is_a_one_line_cli_error(monkeypatch, capsys):
    monkeypatch.setattr(
        tools.subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(
            cmd, 255, stdout="", stderr="ssh: no route"
        ),
    )
    code, _ = _cli("sources", "--on", "somehost")
    assert code != 0 and "no route" in capsys.readouterr().err


# --------------------------------------------------------------------------- #
# Robustness (found in review)
# --------------------------------------------------------------------------- #


class _Corrupt(dict):
    """A state store whose stored file is torn: reading raises, writing works."""

    def __getitem__(self, k):
        raise ValueError("Expecting value: line 1 column 1 (char 0)")

    def get(self, k, default=None):
        return self[k]


def test_an_unreadable_state_starts_afresh_instead_of_crashing(capsys):
    state = _Corrupt()
    n = tick(
        _failing(),
        source="box",
        history={},
        state_store=state,
        send=lambda notice: True,
        gather=lambda cs: {},
        now=T0,
    )
    assert n.delivery["ok"] and dict.__getitem__(state, "box")["sig"] != "OK"
    assert "unreadable state" in capsys.readouterr().err


def test_a_failing_history_still_saves_the_state_so_nothing_repeats(capsys):
    class Broken(dict):
        def __setitem__(self, k, v):
            raise OSError("No space left on device")

    sent, state = [], {}
    for i in range(3):
        tick(
            _failing(),
            source="box",
            history=Broken(),
            state_store=state,
            send=lambda notice: sent.append(1) or True,
            gather=lambda cs: {},
            now=T0 + i * 600,
        )
    assert len(sent) == 1 and "could not record" in capsys.readouterr().err


def test_a_sender_returning_a_bare_bool_is_understood():
    state = {}
    n = tick(
        _failing(),
        source="box",
        history={},
        state_store=state,
        send=lambda notice: True,
        gather=lambda cs: {},
        now=T0,
    )
    assert n.delivery == {"ok": True, "channel": "<lambda>", "error": ""}
    assert "attempt" not in state["box"]


def test_the_delivery_error_is_scrubbed_too():
    n = notify(
        {"source": "box", "ts": "2026-12-04T00:00:00Z", "title": "t"},
        send=lambda notice: (False, "POST https://ntfy.example/s3cretTopic failed"),
        history={},
        secrets=["s3cretTopic"],
    )
    assert "s3cretTopic" not in n.delivery["error"]


def test_a_journal_keyed_by_a_secret_sounding_unit_is_kept():
    n = tick(
        _failing(),
        source="box",
        history={},
        state_store={},
        now=T0,
        send=lambda notice: True,
        gather=lambda cs: {"journal": {"token-refresh.service": "refresh ok"}},
    )
    assert n.evidence["journal"]["token-refresh.service"] == "refresh ok"


def test_adopting_a_legacy_state_does_not_resend_the_alert_already_out():
    import hashlib

    from beaconry.evaluate import alert_part

    bad = [c for c in _failing() if c.status != "ok"]
    legacy_sig = hashlib.sha256(alert_part(bad[0]).encode()).hexdigest()[:16]
    state, sent = {}, []
    adopt_state(f"{legacy_sig} {T0}", source="box", state_store=state)
    tick(
        _failing(),
        source="box",
        history={},
        state_store=state,
        now=T0 + 600,
        send=lambda notice: sent.append(1) or True,
        gather=lambda cs: {},
    )
    assert sent == [] and state["box"]["alerted"] == {"svc": "needs-action"}
    assert adopt_state("other 1", source="box", state_store=state) == state["box"]


def test_settings_data_with_text_values_is_coerced():
    from beaconry import resolve_policy

    p = resolve_policy(
        {"renotify_hours": "6", "sources": {"box": {"recover_ticks": "2"}}}, "box"
    )
    assert (p.renotify_hours, p.recover_ticks) == (6.0, 2)
    with pytest.raises(ValueError):
        resolve_policy({"recover_ticks": 0})


def test_malformed_ids_are_refused_before_the_store_is_touched():
    with pytest.raises(KeyError):
        History({"../state/box": {}}).get("../state/box")
