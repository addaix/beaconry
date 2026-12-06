"""Failure paths of the evidence gatherer and the MCP entry point.

Nothing here runs ``journalctl`` or starts a server: ``subprocess.run`` and the server
builder are replaced.
"""

from __future__ import annotations

import subprocess
import sys
from types import SimpleNamespace

import pytest

from beaconry import evidence, mcp


@pytest.fixture
def linux_with_journalctl(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(evidence.shutil, "which", lambda name: "/usr/bin/journalctl")


def test_no_journal_off_linux(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert evidence.journal("x.service") is None


def test_no_journal_without_journalctl(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(evidence.shutil, "which", lambda name: None)
    assert evidence.journal("x.service") is None


def test_journal_asks_for_the_unit_and_returns_its_text(linux_with_journalctl, monkeypatch):
    seen = {}

    def run(cmd, **kwargs):
        seen["cmd"], seen["kwargs"] = cmd, kwargs
        return SimpleNamespace(returncode=0, stdout="line one\n", stderr="")

    monkeypatch.setattr(evidence.subprocess, "run", run)
    assert evidence.journal("x.service", lines=7, since="1 hour ago", timeout=3) == "line one\n"
    assert seen["cmd"][:3] == ["journalctl", "-u", "x.service"]
    assert seen["cmd"][seen["cmd"].index("-n") + 1] == "7"
    assert seen["cmd"][seen["cmd"].index("--since") + 1] == "1 hour ago"
    assert seen["kwargs"]["timeout"] == 3


def test_journal_reports_a_nonzero_exit(linux_with_journalctl, monkeypatch):
    monkeypatch.setattr(
        evidence.subprocess,
        "run",
        lambda cmd, **kw: SimpleNamespace(returncode=1, stdout="", stderr=" no such unit \n"),
    )
    assert evidence.journal("x.service") == "(journalctl exited 1: no such unit)"


@pytest.mark.parametrize("error", [OSError("gone"), subprocess.TimeoutExpired("journalctl", 1)])
def test_journal_reports_a_failed_call_without_raising(linux_with_journalctl, monkeypatch, error):
    def run(cmd, **kwargs):
        raise error

    monkeypatch.setattr(evidence.subprocess, "run", run)
    assert evidence.journal("x.service") == f"(journalctl failed: {type(error).__name__})"


def test_gather_default_reads_each_named_unit_once(monkeypatch):
    asked = []
    monkeypatch.setattr(
        evidence, "journal", lambda unit, **kw: asked.append(unit) or f"log of {unit}"
    )
    checks = [
        {"key": "a", "label": "a", "status": "crit", "evidence_units": ["u1", "u2"]},
        {"key": "b", "label": "b", "status": "crit", "evidence_units": ["u2", "u3"]},
    ]
    assert evidence.gather_default(checks) == {
        "journal": {"u1": "log of u1", "u2": "log of u2", "u3": "log of u3"}
    }
    assert asked == ["u1", "u2", "u3"]


def test_gather_default_is_empty_when_nothing_can_be_read(monkeypatch):
    monkeypatch.setattr(evidence, "journal", lambda unit, **kw: None)
    assert evidence.gather_default([{"key": "a", "label": "a", "status": "crit", "evidence_units": ["u"]}]) == {}
    assert evidence.gather_default([{"key": "a", "label": "a", "status": "crit"}]) == {}


def test_mcp_refuses_unknown_arguments():
    with pytest.raises(SystemExit) as stop:
        mcp.main(["--read-onl"])
    assert "unknown arguments ['--read-onl']" in str(stop.value)


def test_mcp_says_how_to_install_the_extra(monkeypatch):
    def missing(**kwargs):
        raise ImportError("py2mcp")

    monkeypatch.setattr(mcp, "mk_server", missing)
    with pytest.raises(SystemExit) as stop:
        mcp.main([])
    assert "beaconry[mcp]" in str(stop.value)


@pytest.mark.parametrize("argv, read_only", [([], False), (["--read-only"], True)])
def test_mcp_serves_what_the_flag_allows(monkeypatch, argv, read_only):
    built, ran = {}, []

    class Server:
        def run(self):
            ran.append(True)

    def mk_server(**kwargs):
        built.update(kwargs)
        return Server()

    monkeypatch.setattr(mcp, "mk_server", mk_server)
    mcp.main(argv)
    assert built == {"read_only": read_only} and ran == [True]
