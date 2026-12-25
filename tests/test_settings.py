"""Settings as data: declared knobs, policy overrides, silences, the audit, and their surfaces."""

from __future__ import annotations

import copy
import errno
import io
import json
import os
import re
import resource
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout, suppress

import pytest

from beaconry import (
    CRIT,
    adopt_state,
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
from beaconry import stores
from beaconry.stores import beaconry_home, default_store, json_store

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


def _process(code: str, home, *args) -> subprocess.Popen:
    """A Python process on ``home``, returned once it said something."""
    p = subprocess.Popen(
        [sys.executable, "-c", code, *args],
        env={**os.environ, "BEACONRY_HOME": str(home)},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert p.stdout.readline()
    return p


def test_changes_made_by_several_processes_are_all_kept(tmp_path):
    code = """
import sys
from beaconry import set_knob, silence
print("ready", flush=True)
sys.stdin.readline()
for i in range(25):
    silence("box", f"{sys.argv[1]}:{i}", for_="1h", reason="r", by="a")
    set_knob("box", "recover_ticks", 10 * int(sys.argv[1]) + i % 9 + 2, by="a")
"""
    running = [_process(code, tmp_path, p) for p in "123"]
    for p in running:  # all are loaded: start them together
        p.stdin.write("go\n")
        p.stdin.flush()
    assert [p.wait(60) for p in running] == [0, 0, 0]
    doc = json.loads((tmp_path / "settings" / "box.json").read_text())
    assert len({s["match"] for s in doc["silences"]}) == 75
    records = audit("box", limit=None, store=json_store(tmp_path / "settings"))[::-1]
    knobs_set = [r for r in records if r["what"] == "policy"]
    assert [r["old"] for r in knobs_set[1:]] == [r["new"] for r in knobs_set[:-1]]


def test_a_read_during_a_write_gives_the_old_value_or_the_new(tmp_path):
    code = """
import sys
from beaconry.stores import default_store
store = default_store("settings")
values = [{"policy": {"recover_ticks": n}, "fill": [n] * 50_000} for n in (5, 6)]
store["box"] = values[0]
print("ready", flush=True)
while True:
    store["box"] = values[0]
    store["box"] = values[1]
"""
    writer = _process(code, tmp_path)
    store, seen = json_store(tmp_path / "settings"), []
    deadline = time.monotonic() + 30
    try:
        while len(seen) < 200 or (set(seen) != {5, 6} and time.monotonic() < deadline):
            seen.append(source_policy("box", store=store).recover_ticks)
            assert writer.poll() is None
    finally:
        writer.kill()
        writer.communicate()
    assert set(seen) == {5, 6}


def test_a_write_that_fails_half_way_keeps_the_old_value(tmp_path, monkeypatch):
    store = json_store(tmp_path)
    store["box"] = {"n": 1}

    def full_disk(*args):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "replace", full_disk)
    with pytest.raises(OSError, match="No space left"):
        store["box"] = {"n": 2}
    assert dict(store) == {"box": {"n": 1}}
    assert [p.name for p in tmp_path.iterdir()] == ["box.json"]


def test_an_alert_is_not_repeated_when_there_is_no_room_for_a_second_copy(
    home, monkeypatch
):
    def full_disk(*args):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "replace", full_disk)
    sent, checks = [], [Check("disk", "Disk", "warn", "99%")]
    for _ in range(3):
        tick(checks, source="box", send=lambda n: sent.append(n) or True, history={})
    assert len(sent) == 1


def test_a_read_of_the_state_during_a_write_gives_the_old_or_the_new(tmp_path):
    code = """
from beaconry.stores import default_store
store = default_store("state")
values = [{"checked": n, "fill": [n] * 50_000} for n in (5, 6)]
store["box"] = values[0]
print("ready", flush=True)
while True:
    store["box"] = values[1]
    store["box"] = values[0]
"""
    writer = _process(code, tmp_path)
    store, seen = json_store(tmp_path / "state"), []
    deadline = time.monotonic() + 30
    try:
        while len(seen) < 200 or (set(seen) != {5, 6} and time.monotonic() < deadline):
            seen.append(store["box"]["checked"])  # half a file is no JSON
            assert writer.poll() is None
    finally:
        writer.kill()
        writer.communicate()
    assert set(seen) == {5, 6}


def _plain_store(path):
    return json_store(path, atomic=False)


def _refuse_to_replace(monkeypatch, code):
    def refuse(*args):
        raise OSError(code, os.strerror(code))

    monkeypatch.setattr(os, "replace", refuse)


@pytest.mark.parametrize("code", [errno.ENOSPC, errno.EDQUOT])
def test_only_the_state_is_written_in_place_when_there_is_no_room(home, monkeypatch, code):
    for kind in ("state", "settings", "history"):
        default_store(kind)["box"] = {"n": 1}
    _refuse_to_replace(monkeypatch, code)
    default_store("state")["box"] = {"n": 2}
    for kind in ("settings", "history"):
        with pytest.raises(OSError):
            default_store(kind)["box"] = {"n": 2}
    now = {kind: default_store(kind)["box"]["n"] for kind in ("state", "settings", "history")}
    assert now == {"state": 2, "settings": 1, "history": 1}
    assert [p.name for p in (home / "state").iterdir()] == ["box.json"]


@pytest.mark.parametrize("kind", ["state", "settings"])
@pytest.mark.parametrize("code", [errno.EBUSY, errno.EACCES, errno.EPERM])
def test_a_file_that_cannot_be_replaced_is_written_in_place(home, monkeypatch, kind, code):
    """A mount point, or a folder that takes no new file though its mode says so."""
    store = default_store(kind)
    store["box"] = {"n": 1}
    _refuse_to_replace(monkeypatch, code)
    store["box"] = {"n": 2}
    assert store["box"] == {"n": 2}


@pytest.fixture
def room(monkeypatch):
    """``room(n)``: from now on no file grows past ``n`` bytes, nor fits beside another."""
    import signal

    limits = resource.getrlimit(resource.RLIMIT_FSIZE)
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)  # a write past the limit fails, no more

    def no_second_copy(*args):
        raise OSError(errno.ENOSPC, "No space left on device")

    def room(size):
        monkeypatch.setattr("dol.atomic.atomic_write", no_second_copy)
        resource.setrlimit(resource.RLIMIT_FSIZE, (size, limits[1]))

    yield room
    resource.setrlimit(resource.RLIMIT_FSIZE, limits)


@pytest.mark.parametrize("make", [lambda p: default_store("state"), _plain_store])
def test_a_write_in_place_with_no_room_keeps_the_old_value(home, room, make):
    store = make(home / "state")
    store["box"] = {"n": 1}
    room(40)
    with pytest.raises(OSError):
        store["box"] = {"n": 2, "fill": "x" * 100}
    assert dict(store) == {"box": {"n": 1}}
    store["box"] = {"n": 33333}  # longer, and there is room for it
    store["box"] = {"n": 4}  # shorter: nothing of the longer one stays
    assert store["box"] == {"n": 4}


@pytest.mark.parametrize("make", [lambda p: default_store("state"), _plain_store])
def test_a_first_write_with_no_room_leaves_no_file(home, room, make):
    store = make(home / "state")
    room(10)
    with pytest.raises(OSError):
        store["box"] = {"fill": "x" * 100}
    assert list((home / "state").iterdir()) == []


def test_a_first_write_with_no_room_leaves_the_file_of_another(home, room, monkeypatch):
    """Made by another process just before this one opens it, or put in its place after."""
    store, path, open_file = _plain_store(home / "state"), home / "state" / "box.json", os.open

    def made_before(p, *args):
        path.write_text("{}")
        return open_file(p, *args)

    def replaced_after(p, *args):
        file = open_file(p, *args)
        (home / "other").write_text("{}")
        os.replace(home / "other", path)
        return file

    room(10)
    for other in (made_before, replaced_after):
        with monkeypatch.context() as m, pytest.raises(OSError):
            m.setattr("beaconry.stores.os.open", other)
            store["box"] = {"fill": "x" * 100}
        assert path.read_text() == "{}"
        path.unlink()


def test_a_first_write_with_no_room_keeps_a_link_to_a_missing_file(home, room):
    store = _plain_store(home / "state")
    link, target = home / "state" / "box.json", home / "elsewhere.json"
    link.symlink_to(target)
    room(10)
    with pytest.raises(OSError):
        store["box"] = {"fill": "x" * 100}
    assert link.is_symlink() and not target.exists()


def test_what_is_no_regular_file_is_not_replaced(tmp_path):
    pipe = tmp_path / "box.json"
    os.mkfifo(pipe)
    reader = os.open(pipe, os.O_RDONLY | os.O_NONBLOCK)
    try:
        json_store(tmp_path)["box"] = {"n": 1}
        assert json.loads(os.read(reader, 100)) == {"n": 1}
        assert pipe.is_fifo()
    finally:
        os.close(reader)


def test_any_other_failure_to_replace_the_state_is_reported(home, monkeypatch):
    store = default_store("state")
    store["box"] = {"n": 1}
    _refuse_to_replace(monkeypatch, errno.EIO)
    with pytest.raises(OSError):
        store["box"] = {"n": 2}
    assert store["box"] == {"n": 1}


def test_settings_that_cannot_be_read_are_not_replaced(home, monkeypatch, capsys):
    set_knob("box", "recover_ticks", 5, by="a")
    path = home / "settings" / "box.json"
    before = path.read_text()
    real_open = open

    def refusing(file, *args, **kwargs):
        if str(file) == str(path):
            raise PermissionError(errno.EACCES, "Permission denied", str(file))
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr("builtins.open", refusing)
    with pytest.raises(PermissionError):
        silence("box", "disk", for_="1h", reason="r", by="a")
    assert _cli("silence", "box", "disk", "--for", "1h", "--reason", "r", "--by", "a")[0]
    assert "beaconry: [Errno 13] Permission denied" in capsys.readouterr().err
    monkeypatch.undo()
    assert path.read_text() == before


@pytest.mark.parametrize("error", [PermissionError(errno.EACCES, "no"), None])
def test_a_monitor_goes_on_with_the_defaults_when_its_settings_are_unreadable(
    home, monkeypatch, capsys, error
):
    set_knob("box", "disk_warn_pct", 90, by="a")
    path = home / "settings" / "box.json"
    path.write_text("{")
    real_open = open

    def opened(file, *args, **kwargs):
        if error and str(file) == str(path):
            raise error
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr("builtins.open", opened)
    declare("box", DISK)
    assert knob("box", "disk_warn_pct") == 85 and knob("box", "recover_ticks") == 3
    assert knobs("box") == {"disk_warn_pct": 85}
    assert "unreadable settings for 'box'" in capsys.readouterr().err
    sent = []
    checks = [Check("disk", "Disk", "warn", "91%")]
    tick(checks, source="box", send=lambda n: sent.append(n) or True, gather=lambda c: {})
    assert len(sent) == 1


@pytest.mark.parametrize("error", [PermissionError(errno.EACCES, "no"), None])
def test_an_unreadable_declaration_is_written_again(home, monkeypatch, capsys, error):
    path = home / "settings" / "_declared" / "box.json"
    path.write_text("{")
    real_open, inode = open, path.stat().st_ino

    def opened(file, *args, **kwargs):
        if error and str(file) == str(path) and path.stat().st_ino == inode:
            raise error
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr("builtins.open", opened)
    declare("box", DISK)
    assert "unreadable declaration of 'box'" in capsys.readouterr().err
    assert knobs("box") == {"disk_warn_pct": 85}


@pytest.mark.skipif(os.geteuid() != 0, reason="only root may give a file away")
def test_root_does_not_take_a_file_from_its_owner(tmp_path):
    store, path = json_store(tmp_path), tmp_path / "box.json"
    store["box"] = {"n": 1}
    os.chown(path, 65534, 65534)
    path.chmod(0o600)
    store["box"] = {"n": 2}
    kept = path.stat()
    assert (kept.st_uid, kept.st_gid, kept.st_mode & 0o777) == (65534, 65534, 0o600)
    assert store["box"] == {"n": 2}


def test_a_file_in_a_folder_that_takes_no_new_file_is_written_in_place(
    tmp_path, monkeypatch
):
    store, path = json_store(tmp_path), tmp_path / "box.json"
    store["box"] = {"n": 1}
    before = path.stat().st_ino
    store["box"] = {"n": 2}
    replaced = path.stat().st_ino
    assert replaced != before
    monkeypatch.setattr(os, "access", lambda *_, **__: False)  # root may write anywhere
    store["box"] = {"n": 3}
    assert path.stat().st_ino == replaced and store["box"] == {"n": 3}


_HOLD = """
import os, sys, time
from beaconry.stores import process_lock
with process_lock("settings-box"):
    child = os.fork() if sys.argv[1] == "fork" else 1
    if child:
        print("held", flush=True)
        sys.stdin.readline()
    else:
        time.sleep(60)
print("released", flush=True)
sys.stdin.readline()
os.kill(child, 9) if child > 1 else None
"""


def test_a_change_waits_only_so_long_for_another_process(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("BEACONRY_HOME", str(tmp_path))
    monkeypatch.setattr(stores, "LOCK_WAIT_SECONDS", 0.1)
    holder = _process(_HOLD, tmp_path, "alone")
    silence("box", "disk", for_="1h", reason="r", by="a")
    assert "going on without" in capsys.readouterr().err
    holder.communicate("\n\n", timeout=30)
    silence("box", "db", for_="1h", reason="r", by="a")
    assert capsys.readouterr().err == "" and len(silences("box")) == 2


def test_a_child_process_does_not_keep_the_lock(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("BEACONRY_HOME", str(tmp_path))
    monkeypatch.setattr(stores, "LOCK_WAIT_SECONDS", 0.5)
    holder = _process(_HOLD, tmp_path, "fork")
    holder.stdin.write("\n")
    holder.stdin.flush()
    assert holder.stdout.readline() == "released\n"
    silence("box", "disk", for_="1h", reason="r", by="a")
    assert capsys.readouterr().err == ""
    holder.communicate("\n", timeout=30)


def test_an_unlock_that_fails_does_not_fail_the_change(tmp_path, monkeypatch):
    fcntl = pytest.importorskip("fcntl")
    monkeypatch.setenv("BEACONRY_HOME", str(tmp_path))
    flock = fcntl.flock

    def broken(file, how):
        if how == fcntl.LOCK_UN:
            raise OSError("no")
        flock(file, how)

    monkeypatch.setattr(fcntl, "flock", broken)
    silence("box", "disk", for_="1h", reason="r", by="a")
    assert len(silences("box")) == 1


def test_a_refused_change_makes_no_file(tmp_path, monkeypatch):
    monkeypatch.setenv("BEACONRY_HOME", str(tmp_path))
    with pytest.raises(KeyError):
        unsilence("box", "s-00000000", by="o")
    with pytest.raises(ValueError):
        set_knob("box", "recover_ticks", 0, by="o")
    assert list(tmp_path.iterdir()) == []


def test_a_lock_that_cannot_be_had_does_not_stop_a_change(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("BEACONRY_HOME", str(tmp_path))
    (tmp_path / "locks").write_text("a file where the folder should be")
    silence("box", "disk", for_="1h", reason="r", by="a")
    assert [s["match"] for s in silences("box")] == ["disk"]
    assert "going on without" in capsys.readouterr().err


_FAKE = "ghp_" + "a1B2" * 6


@pytest.mark.parametrize(
    "key",
    [
        "token:gh-1",
        f"token:{_FAKE}",
        f"api_key={_FAKE}",
        f"box:{_FAKE}:age",
        "svc[1]:token=abc1",
        "a*b token:x1",
        "deploy token: x1",
        "deploy token: [x1",
        "api_key=bearer :",
        "topic=token: svc:",
    ],
)
def test_the_glob_offered_for_a_hidden_key_covers_its_check(store, key):
    """The page offers the key as the notice shows it, hidden: as a silence it would match
    no check. In clear, a key that looks like a secret is not stored either."""
    sent = []
    _tick([Check(key, "Check", WARN, "v")], store, sent, now=T0)
    shown = sent[0].checks[0]["key"]
    before = copy.deepcopy(store)
    with pytest.raises(ValueError, match="looks like a secret") as refusal:
        silence("box", shown, for_="4h", reason="r", by="o", store=store)
    for text in (shown, key):
        with pytest.raises(ValueError, match="acknowledge 'all'"):
            st.ack("box", [text], by="o", store=store)
    with pytest.raises(ValueError) as in_clear:
        silence("box", key, for_="4h", reason="r", by="o", store=store)
    assert store == before and key not in str(in_clear.value)
    offered = re.search(r"use the glob '(.*?)', or", str(refusal.value)).group(1)
    sid = silence("box", offered, for_="4h", reason="r", by="o", store=store)
    active = silences("box", store=store)
    assert st.silenced_by(key, active, 0) == sid
    assert st.silenced_by("disk", active, 0) is None


def test_the_glob_offered_for_a_key_typed_in_clear_covers_it(store):
    key = "svc[1]:token=abc1"
    with pytest.raises(ValueError) as refusal:
        silence("box", key, for_="4h", reason="r", by="o", store=store)
    offered = re.search(r"use the glob '(.*?)', or", str(refusal.value)).group(1)
    silence("box", offered, for_="4h", reason="r", by="o", store=store)
    assert st.silenced_by(key, silences("box", store=store), 0)


def test_a_refusal_never_repeats_a_secret(store):
    with pytest.raises(ValueError) as refusal:
        st.ack("box", [f"[REDACTED]:{_FAKE}"], by="o", store=store)
    assert _FAKE not in str(refusal.value)
    with pytest.raises(ValueError) as refusal:
        silence("box", f"a:[REDACTED]:{_FAKE}", for_="4h", reason="r", by="o", store=store)
    assert _FAKE not in str(refusal.value)


def test_a_glob_over_keys_that_are_not_hidden_is_accepted(store):
    for match in ("topic:orders*", "token:refresh*", "password:exp?ry", "token:*", "topic*:a:", "*"):
        silence("box", match, for_="4h", reason="r", by="o", store=store)


@pytest.mark.parametrize(
    "key",
    [
        "token:abc1*",
        "token:a*1",
        "svc*token:abc1",
        "a?password=hunter2",
        f"svc*{_FAKE}",
        "aws*AKIA" + "ABCDEFGH12345678",
        "9f" * 16 + "*svc",
    ],
)
def test_a_wildcard_hides_no_secret(store, key):
    before = copy.deepcopy(store)
    with pytest.raises(ValueError, match="looks like a secret"):
        silence("box", key, for_="4h", reason="r", by="o", store=store)
    with pytest.raises(ValueError, match="looks like a secret"):
        st.ack("box", key, by="o", store=store)
    assert store == before


def test_no_glob_is_offered_for_a_key_hidden_whole(store):
    for match in ("[REDACTED]", _FAKE):
        with pytest.raises(ValueError, match="looks like a secret") as refusal:
            silence("box", match, for_="4h", reason="r", by="o", store=store)
        assert "glob" not in str(refusal.value)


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


def test_an_ack_that_covers_nothing_is_refused(home, capsys):
    """Acknowledged for a check that is not critical, it would change nothing."""
    checks = [Check("svc:web", "web", "crit", "down"), Check("disk", "Disk", "warn", "85%")]
    tick(checks, source="box", send=lambda n: (False, "timed out"), gather=lambda c: {})
    assert _cli("ack", "box", "disk", "--by", "o")[0] != 0
    err = capsys.readouterr().err
    assert "nothing to acknowledge for 'disk'" in err and "svc:web" in err
    assert _cli("ack", "box", "all", "--by", "o")[0] != 0  # its alert got no answer
    assert "got no answer: svc:web; acknowledge them by key, or once the retry" in capsys.readouterr().err
    assert st.acks("box") == []
    assert _cli("ack", "box", "svc:web", "--by", "o")[0] == 0
    tick([], source="box", send=lambda n: True, gather=lambda c: {})
    assert _cli("ack", "box", "all", "--by", "o")[0] != 0


def test_an_ack_is_taken_when_the_state_cannot_tell(home):
    """No state here, or an old one: the monitor may keep its own elsewhere."""
    assert _cli("ack", "box", "svc:web", "--by", "o")[0] == 0
    assert not (home / "state").exists()
    checks = [Check("disk", "Disk", "warn", "85%")]
    quiet = {"send": lambda n: True, "gather": lambda c: {}}
    tick(checks, source="box", now=time.time() - 2 * 86400, **quiet)
    assert _cli("ack", "box", "svc:web", "--by", "o")[0] == 0
    tick(checks, source="box", **quiet)
    assert _cli("ack", "box", "svc:web", "--by", "o")[0] != 0


def test_the_refusal_of_an_ack_hides_what_looks_like_a_secret(home, capsys):
    checks = [Check("token:gh-1", "Token", "crit", "expired")]
    tick(checks, source="box", send=lambda n: True, gather=lambda c: {})
    assert _cli("ack", "box", "disk", "--by", "o")[0] != 0
    err = capsys.readouterr().err
    assert "critical then: token:" in err and "gh-1" not in err
    for key in ("token:gh-1", "token:[REDACTED]"):
        assert _cli("ack", "box", key, "--by", "o")[0] != 0
        err = capsys.readouterr().err
        assert "acknowledge 'all'" in err and "gh-1" not in err
    assert _cli("ack", "box", "all", "--by", "o")[0] == 0


_WEB, _DB = Check("svc:web", "web", "crit", "down"), Check("db", "DB", "crit", "down")


def _run(*checks, delivered=True):
    """One run of box's monitor, a little earlier than an ack made now."""
    before = time.time() - 60
    send = lambda n: delivered or (False, "timed out")
    return tick(checks, source="box", send=send, gather=lambda c: {}, now=before)


def test_ack_all_names_the_critical_checks_it_leaves_out(home):
    _run(_WEB)
    _run(_WEB, _DB, delivered=False)
    a = tools.ack("box", "all", by="o")
    assert a["uncovered"] == ["db"] and "uncovered" not in st.acks("box")[0]
    st.ack("box", "db", by="o")
    assert "uncovered" not in tools.ack("box", "all", by="o")


def test_cli_ack_all_says_what_still_repeats(home):
    _run(_WEB)
    _run(_WEB, _DB, delivered=False)
    code, out = _cli("ack", "box", "all", "--by", "o")
    assert code == 0 and "acknowledged all on box; not covered" in out and "db" in out


def test_ack_all_that_adds_nothing_and_leaves_one_out_is_refused(home):
    _run(_WEB)
    tools.ack("box", "all", by="o")
    _run(_WEB, _DB, delivered=False)
    with pytest.raises(ValueError, match="got no answer: db; acknowledge them by key"):
        tools.ack("box", "all", by="o")
    assert len(st.acks("box")) == 1
    assert "uncovered" not in tools.ack("box", "db", by="o")


def test_a_check_that_is_recovering_cannot_be_acknowledged(home):
    _run(_WEB)
    _run(Check("svc:web", "web", "ok", "up"))
    for key in ("svc:web", "all"):
        with pytest.raises(ValueError, match="nothing to acknowledge"):
            tools.ack("box", key, by="o")


def test_ack_all_does_not_name_a_check_silenced_since(home):
    _run(_WEB)
    _run(_WEB, _DB, delivered=False)
    tools.silence("box", "db", for_="1h", reason="r", by="o")
    for _ in range(2):  # nor is it refused for that check, once the rest is acknowledged
        assert "uncovered" not in tools.ack("box", "all", by="o")


def test_ack_all_is_refused_when_it_covers_nothing_even_if_all_is_silenced(home):
    _run(_DB, delivered=False)
    tools.silence("box", "db", for_="1h", reason="r", by="o")
    with pytest.raises(ValueError, match="got no answer: db; acknowledge them by key"):
        tools.ack("box", "all", by="o")
    assert st.acks("box") == []


@pytest.mark.parametrize("checked", [float("inf"), float("nan")])
def test_an_ack_is_taken_when_the_time_of_the_last_run_is_no_time(home, checked):
    _run(_WEB)
    state = json_store(home / "state")
    state["box"] = {**state["box"], "checked": checked}
    assert tools.ack("box", "svc:web", by="o")["keys"] == ["svc:web"]


def test_an_ack_in_the_second_of_the_run_covers_what_it_told(home, monkeypatch):
    now, sent = int(time.time()) + 0.2, []
    quiet = {"source": "box", "send": lambda n: sent.append(n) or True, "gather": lambda c: {}}
    tick([_WEB], now=now, **quiet)
    monkeypatch.setattr(tools.time, "time", lambda: now + 0.5)
    tools.ack("box", "svc:web", by="o")
    for later in (60, 120):
        tick([_WEB, _DB] if later == 120 else [_WEB], now=now + later, **quiet)
    assert [n.title for n in sent] == ["box CRITICAL: web", "box CRITICAL: DB"]


class _Clock:
    """A monitor of box and a person who acknowledges, each at the time a test says."""

    def __init__(self, monkeypatch):
        self.sent, self.t0 = [], int(time.time())
        self._patch = monkeypatch

    def ack(self, key, at):
        self._patch.setattr(tools.time, "time", lambda: self.t0 + at)
        return tools.ack("box", key, by="o")

    def run(self, *checks, at, during=lambda: None):
        def send(notice):
            self.sent.append(notice.title)
            during()
            return True

        tick(checks, source="box", send=send, gather=lambda c: {}, now=self.t0 + at)


@pytest.fixture
def clock(home, monkeypatch):
    return _Clock(monkeypatch)


@pytest.mark.parametrize("key", ["svc:web", "all"])
@pytest.mark.parametrize("at", [60.0, 60.5, 61.5])
def test_an_ack_made_while_a_run_is_sending_counts_from_the_next(clock, key, at):
    clock.run(_WEB, at=0)
    clock.run(_WEB, at=60.2, during=lambda: clock.ack(key, at))
    clock.run(_WEB, at=120)
    clock.run(_WEB, at=180)
    assert len(clock.sent) == 2


def _spent_ack_of(clock, key):
    """box's web acknowledged with ``key``, then resolved."""
    clock.run(_WEB, at=0)
    clock.ack(key, at=1)
    for n in range(1, 5):
        clock.run(Check("svc:web", "web", "ok", "up"), at=60 * n)
    assert clock.sent == ["box CRITICAL: web", "box recovered"]


@pytest.mark.parametrize("missing", ["{", "null", None])
def test_a_spent_ack_is_not_new_when_the_settings_come_back(clock, home, missing):
    _spent_ack_of(clock, "all")
    path = home / "settings" / "box.json"
    kept = path.read_text()
    path.unlink() if missing is None else path.write_text(missing)
    clock.run(_DB, at=300)
    path.write_text(kept)
    clock.run(_DB, at=360)
    clock.run(_DB, at=420)
    assert clock.sent[2:] == ["box CRITICAL: DB"] * 3


@pytest.mark.parametrize("no_id", [{}, {"id": None}, {"id": ["a"]}])
def test_an_ack_without_an_id_goes_by_the_time(clock, home, no_id):
    clock.run(_WEB, at=0)
    clock.ack("all", at=1)
    settings = json_store(home / "settings")
    kept = {k: v for k, v in settings["box"]["acks"][0].items() if k != "id"}
    settings["box"] = {**settings["box"], "acks": [{**kept, **no_id}]}
    clock.run(_WEB, at=60)
    clock.run(_WEB, _DB, at=120)
    clock.run(_WEB, _DB, at=180)
    assert clock.sent == ["box CRITICAL: web"] + ["box CRITICAL: DB"] * 2


def test_an_ack_read_late_does_not_cover_what_failed_meanwhile(clock, home):
    """No run could read the settings between the acknowledgement and the new alert."""
    clock.run(_WEB, at=0)
    clock.ack("all", at=1)
    path = home / "settings" / "box.json"
    kept = path.read_text()
    path.write_text("{")
    clock.run(_WEB, _DB, at=60)
    path.write_text(kept)
    clock.run(_WEB, _DB, at=120)
    assert "DB" in clock.sent[-1] and len(clock.sent) == 3


def test_a_list_handed_on_by_an_earlier_version_is_not_believed(clock, home):
    clock.run(_WEB, at=0)
    states = json_store(home / "state")
    listed = states["box"]["acks_read"]
    clock.ack("all", at=1)
    clock.run(Check("svc:web", "web", "ok", "up"), at=60)
    states["box"] = {**states["box"], "acks_read": listed, "acked": {}}
    states["box"] = {**states["box"], "alerted": {"db": "critical"}, "ok_streak": {}}
    clock.run(_DB, at=120)
    assert clock.sent[-1] == "box CRITICAL: DB"


def test_an_adopted_state_brings_no_list_of_acks_read(clock, home):
    clock.run(_DB, at=0)
    state = json_store(home / "state")["box"]
    assert "acks_read" in state
    assert "acks_read" not in adopt_state(state, source="box", replace=True)


def test_an_ack_older_than_a_day_is_never_new(clock):
    """In settings moved here from elsewhere, say."""
    clock.run(_WEB, at=0)
    st.ack("box", "all", by="o", now=clock.t0 - 86401)
    clock.run(_WEB, at=60)
    assert len(clock.sent) == 2


def test_an_ack_made_by_a_clock_that_is_ahead_covers_one_time_only(clock):
    clock.run(_WEB, at=0)
    clock.ack("all", at=3000)
    clock.run(_WEB, at=60)
    clock.run(_WEB, _DB, at=120)
    clock.run(_WEB, _DB, at=180)
    assert clock.sent == ["box CRITICAL: web"] + ["box CRITICAL: DB"] * 2


def test_the_list_of_acks_read_holds_a_day(clock, home):
    clock.run(_WEB, at=0)
    for n in range(4):
        clock.ack("svc:web", at=1 + n * 40_000)
        clock.run(_WEB, at=60 + n * 40_000)
    assert len(json_store(home / "state")["box"]["acks_read"]["ids"]) == 3


@pytest.mark.parametrize("ahead", [0.4, 30, 3000])
def test_an_ack_counts_when_the_clock_of_the_last_run_is_ahead(clock, ahead):
    clock.run(_WEB, at=ahead)
    clock.ack("svc:web", at=0)
    clock.run(_WEB, at=ahead + 60)
    assert len(clock.sent) == 1
    clock.run(_WEB, _DB, at=ahead + 120)
    assert clock.sent[1:] == ["box CRITICAL: DB"]


def test_an_ack_covers_one_time_only(clock):
    """Also when a run in between could not read the settings."""
    clock.run(_WEB, at=0)
    clock.ack("all", at=1)
    for n in range(1, 5):
        clock.run(Check("svc:web", "web", "ok", "up"), at=60 * n)
    assert clock.sent == ["box CRITICAL: web", "box recovered"]
    path = beaconry_home() / "settings" / "box.json"
    kept = path.read_text()
    path.write_text("{")
    clock.run(_WEB, at=300)
    path.write_text(kept)
    clock.run(_WEB, at=360)
    assert clock.sent[2:] == ["box CRITICAL: web"] * 2


def test_a_state_that_does_not_say_which_acks_it_read_goes_by_the_time(clock, home):
    clock.run(_WEB, at=0)
    clock.ack("all", at=1)
    states = json_store(home / "state")

    def forget():
        states["box"] = {k: v for k, v in states["box"].items() if k != "acks_read"}

    forget()
    clock.run(_WEB, at=60)  # made after the run: it counts
    assert len(clock.sent) == 1
    states["box"] = {**states["box"], "acked": {}}
    forget()
    clock.run(_WEB, at=120)  # made before it: it does not count again
    assert len(clock.sent) == 2


def test_named_keys_are_kept_beside_all(store):
    a = st.ack("box", [" all ", "db", "db"], by="o", store=store)
    assert a["keys"] == ["all", "db"] == st.acks("box", store=store)[0]["keys"]


@pytest.mark.parametrize("key", [["svc:web", "db"], None, 3, "", " "])
def test_the_ack_tool_takes_one_key_as_text(home, key):
    with pytest.raises(ValueError, match="one check key as text"):
        tools.ack("box", key, by="o")


def test_a_key_is_checked_before_another_host_is_called(monkeypatch):
    monkeypatch.setattr(tools.subprocess, "run", lambda *a, **kw: pytest.fail("called"))
    fake = "token:" + "gh-1"
    with pytest.raises(ValueError, match="looks like a secret"):
        tools.ack("box", fake, by="o", on="h")
    for match, error in ((fake, "looks like a secret"), ("svc web", "without spaces")):
        with pytest.raises(ValueError, match=error):
            tools.silence("box", match, for_="1h", reason="r", by="o", on="h")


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
