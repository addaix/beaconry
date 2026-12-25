"""The agent-facing tools: plain functions taking and returning JSON-ready data.

This module is the single source of truth for every surface: the CLI
(:mod:`beaconry.__main__`) and the MCP server (:mod:`beaconry.mcp`) project these same
functions. :data:`READ_TOOLS` read the notice history and the settings;
:data:`WRITE_TOOLS` change how a source alerts (a knob, a silence, an acknowledgement),
each change validated and audited. Nothing here deletes a source or edits the history.

Every tool takes ``on=HOST`` to act on another machine instead: it runs
``ssh HOST beaconry <command> ... --json`` and returns the parsed reply. The remote
command is ``$BEACONRY_REMOTE_CMD`` if set (for a host where ``beaconry`` is not on a
non-interactive ``PATH``), else ``beaconry``.
"""

from __future__ import annotations

from typing import Any
import json
import math
import os
import re
import shlex
import subprocess
import time

from beaconry import settings as _settings
from beaconry.evaluate import acknowledged, covered_by_ack, critical_keys
from beaconry.history import _ID as _NOTICE_ID
from beaconry.history import History, check_source
from beaconry.model import notice_level
from beaconry.monitor import read_state
from beaconry.scrub import REDACTED, scrub_text
from beaconry.settings import silenced_by
from beaconry.stores import beaconry_home, default_store


class RemoteError(RuntimeError):
    """Reading another host's history failed (ssh, the remote command, or its reply)."""


#: A host as ssh takes it (``name``, ``user@name``, an alias): never an option.
_HOST = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_.@-]*")
_SSH_OPTIONS = ("-o", "BatchMode=yes", "-o", "ConnectTimeout=10")


def check_host(host: str) -> str:
    """``host`` if it is a plain ssh destination, else ``ValueError`` (no ``-option``).

    >>> check_host("user@box.example")
    'user@box.example'
    >>> check_host("-oProxyCommand=x")
    Traceback (most recent call last):
      ...
    ValueError: invalid host '-oProxyCommand=x'
    """
    if not isinstance(host, str) or not _HOST.fullmatch(host):
        raise ValueError(f"invalid host {host!r}")
    return host


def _remote(host: str, command: str, *positional, timeout: float = 60, **options):
    """Run ``beaconry <command> ... --json`` on ``host`` over ssh; the parsed reply."""
    check_host(host)
    argv = [command, *(str(p) for p in positional if p is not None)]
    for name, value in options.items():
        if value is not None:
            argv += [f"--{name.rstrip('_').replace('_', '-')}", str(value)]
    remote_cmd = os.environ.get("BEACONRY_REMOTE_CMD", "beaconry")
    line = " ".join([remote_cmd, *(shlex.quote(a) for a in argv), "--json"])
    try:
        r = subprocess.run(
            ["ssh", *_SSH_OPTIONS, "--", host, line],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:  # which quotes the whole command
        raise RemoteError(f"ssh {host} failed: no answer in {timeout:g} s") from None
    except OSError as e:
        raise RemoteError(f"ssh {host} failed: {type(e).__name__}: {e}") from None
    if r.returncode != 0:
        tail = (r.stderr or r.stdout).strip().splitlines()[-3:]
        raise RemoteError(
            f"ssh {host} {command} exited {r.returncode}: " + " | ".join(tail)
        )
    try:
        return json.loads(r.stdout)
    except ValueError:
        raise RemoteError(f"ssh {host} {command}: the reply is not JSON") from None


def _summary(n) -> dict[str, Any]:
    return {
        "id": n.id,
        "source": n.source,
        "ts": n.ts,
        "kind": n.kind,
        "level": notice_level(n),
        "title": n.title,
        "priority": n.priority,
        "delivered": bool(n.delivery.get("ok")),
        "checks": len(n.checks),
    }


def latest(
    source: str | None = None, *, kind: str | None = None, on: str | None = None
) -> dict[str, Any] | None:
    """The newest notice (of ``source``, of ``kind``) in full: its checks and evidence.

    One call answers "what did the <source> monitor last say, and why": the notice's
    title and body, each check that fired (value, detail, remedy), the evidence
    gathered when it was sent, and whether it was delivered. ``None`` if there is none.
    """
    if on:
        return _remote(on, "latest", source, kind=kind)
    n = History().latest(source, kind=kind)
    return None if n is None else n.to_dict()


def list_notices(
    source: str | None = None,
    *,
    since: str | None = None,
    kind: str | None = None,
    q: str | None = None,
    level: str | None = None,
    before: str | None = None,
    limit: int = 50,
    on: str | None = None,
) -> list[Any]:
    """Notices newest first, one summary each (id, source, ts, kind, level, title,
    delivered).

    ``since`` is a duration (``2d``, ``6h``) or an ISO time; ``q`` is text to find in
    titles, bodies and checks; ``level`` is ``info``, ``needs-action`` or ``critical``
    (the highest level among a notice's checks). ``before`` is a notice id: only older
    notices, so the last id of a page fetches the next. Use :func:`show` with an id
    for the full record.
    """
    if on:
        return _remote(
            on,
            "list",
            source,
            since=since,
            kind=kind,
            q=q,
            level=level,
            before=before,
            limit=limit,
        )
    hits = History().search(
        source, since=since, kind=kind, q=q, level=level, before=before, limit=limit
    )
    return [_summary(n) for n in hits]


def show(id: str, *, on: str | None = None) -> dict[str, Any]:
    """The full notice with this ``id`` (as :func:`list_notices` gives it)."""
    if on:
        return _remote(on, "show", id)
    try:
        return History().get(id).to_dict()
    except KeyError:
        known = isinstance(id, str) and _NOTICE_ID.fullmatch(id)
        said = repr(id) if known else "with such an id: the list gives them"
        raise KeyError(f"no notice {said}") from None


def sources(*, on: str | None = None) -> list[Any]:
    """The sources that have notices."""
    if on:
        return _remote(on, "sources")
    return History().sources()


def settings(
    source: str | None = None, *, on: str | None = None
) -> dict[str, Any] | list[dict[str, Any]]:
    """How a source alerts: its declared knobs, its policy and its active silences.

    For each knob and policy field: the current ``value``, the ``default``, whether it
    is ``overridden``, and its declaration (type, min, max, help, unit). Without
    ``source``, one such view per source that has notices or settings.
    """
    if on:
        return _remote(on, "settings", source)
    if source is not None:
        return _settings.view(check_source(source))
    names = set(_settings.configured_sources()) | set(History().sources())
    return [_settings.view(s) for s in sorted(names)]


def set_knob(
    source: str,
    name: str,
    value: str | int | float | bool,
    *,
    by: str,
    reason: str | None = None,
    on: str | None = None,
) -> dict[str, Any]:
    """Set a declared knob or policy field of ``source``; returns the audit record.

    ``name`` is a knob the source's monitor declared, or a policy field
    (``renotify_hours``, ``renotify_max_hours``, ``recover_ticks``, ``retry_minutes``,
    ``group_minutes``). ``value`` is checked against its type and range, and anything
    else is refused. ``by`` names who is changing it, ``reason`` why. Undo by setting
    the old value back (the record holds it).
    """
    if on:
        return _remote(on, "set", source, name, value, by=by, reason=reason)
    record = _settings.set_knob(source, name, value, by=by, reason=reason)
    return _settings.as_shown(record, _settings.shown_names(source))


def silence(
    source: str,
    match: str,
    *,
    for_: str | None = None,
    until: str | None = None,
    reason: str,
    by: str,
    on: str | None = None,
) -> dict[str, Any]:
    """Silence the failing checks of ``source`` that ``match`` covers, for a while.

    ``match`` is a check key or a glob (``svc:*``). Give exactly one of ``for_`` (a
    duration: ``4h``, ``2d``; at most 30 days) or ``until`` (an ISO time). A silenced
    check is not pushed, and is listed under ``silenced`` in the notices recorded
    meanwhile; when the silence ends and it still fails, it is pushed again. Returns
    the silence (its ``id`` is what :func:`unsilence` takes).
    """
    _settings.check_match(match)  # before the call: here or there, it is refused alike
    if on:
        return _remote(
            on, "silence", source, match, for_=for_, until=until, reason=reason, by=by
        )
    names = _settings.shown_names(source)
    sid = _settings.silence(source, match, for_=for_, until=until, reason=reason, by=by)
    return next(
        _settings.as_shown(s, names)
        for s in _settings.silences(source, active_only=False)
        if s["id"] == sid
    )


def unsilence(
    source: str,
    id: str,
    *,
    by: str,
    reason: str | None = None,
    on: str | None = None,
) -> dict[str, Any]:
    """End the silence ``id`` of ``source`` now; returns it, marked ended."""
    if on:
        return _remote(on, "unsilence", source, id, by=by, reason=reason)
    names = _settings.shown_names(source)
    return _settings.as_shown(
        _settings.unsilence(source, id, by=by, reason=reason), names
    )


#: A state older than this is not the one the source's monitor keeps now.
_STATE_IN_USE_SECONDS = 86400


def _check_ack(
    source: str, key: str, now: float, names: dict[str, str] | None
) -> tuple[list[str], float]:
    """``(uncovered, time)`` of an acknowledgement of ``key`` made ``now``.

    ``uncovered`` are the critical checks that still repeat after ``"all"``. ``time`` is the
    one to record: an acknowledgement counts from the second after the last run.
    ``ValueError`` when it would cover no check, or when ``"all"`` would add nothing to what
    is acknowledged already and leave some out.

    Reads the state the monitor's last run left in the default store. A source with no
    recent record (its monitor keeps its state elsewhere) is not checked. ``names`` is what
    the settings know of hidden names (:func:`beaconry.settings.shown_names`).
    """
    if not (beaconry_home() / "state").is_dir():  # reading must not create the folder
        return [], now
    state = read_state(default_store("state"), check_source(source))
    try:
        last_run = float(state["checked"])
    except (KeyError, TypeError, ValueError):
        return [], now
    if not math.isfinite(last_run) or now - last_run > _STATE_IN_USE_SECONDS:
        return [], now
    key, critical = key.strip(), critical_keys(state)
    shown = state.get("shown")
    says = isinstance(shown, dict)  # not one adopted from elsewhere, until its first run
    parts = [state.get(part) for part in ("alerted", "unanswered")]
    recorded = {k for part in parts if isinstance(part, dict) for k in part}

    def name(k) -> str:  # as the notices show it
        known = str(shown.get(k, k)) if says else k
        text = scrub_text(_settings.as_shown(known, names))
        return text if says or k not in recorded or REDACTED in text else REDACTED

    if not (critical if key == "all" else key in critical):
        then = ", ".join(map(name, critical)) or "none"
        raise ValueError(
            f"{source}: nothing to acknowledge for {name(key)!r}: it was not critical at the "
            f"last run (critical then: {then}); if its alert has just arrived, try again "
            "in a moment"
        )
    if int(now) == int(last_run):
        now = last_run + 1
    if key != "all":
        return [], now
    before = acknowledged(state, _settings.acks(source))
    covers = covered_by_ack(state, [key])
    silences = _settings.silences(source, now=now)
    left = [
        name(k)
        for k in critical
        if k not in before and k not in covers and not silenced_by(k, silences, now)
    ]
    if not covers or (left and all(k in before for k in covers)):
        undelivered = left or [name(k) for k in critical if k not in covers]
        raise ValueError(
            f"{source}: 'all' covers only critical alerts that were delivered, and these "
            f"got no answer: {', '.join(undelivered)}; acknowledge them by key, or once "
            "the retry arrives"
        )
    return left, now


def ack(
    source: str,
    key: str,
    *,
    by: str,
    reason: str | None = None,
    on: str | None = None,
) -> dict[str, Any]:
    """Acknowledge a critical check of ``source`` (``key``, or ``all``): it stops
    repeating on every run and falls back to slow reminders until it clears. If it
    turns critical again later, it repeats again. Refused when it would cover nothing: the
    check was not critical at the source's last run.

    ``all`` covers the critical checks whose alert was delivered. One whose push got no
    answer is not covered: acknowledge it by its key. ``all`` is refused when no check was
    critical at the last run, or when every critical check not yet acknowledged is such a
    one. Returns the acknowledgement; after ``all``, ``uncovered`` lists the critical
    checks that still repeat, if any. ``key`` is one key: acknowledge several one by one.
    """
    _settings.check_ack_key(key)  # before the call, and before a refusal repeats the key
    if on:
        return _remote(on, "ack", source, key, by=by, reason=reason)
    names = _settings.shown_names(source)
    uncovered, now = _check_ack(source, key, time.time(), names)
    done = _settings.ack(source, key, by=by, reason=reason, now=now)
    done = _settings.as_shown(done, names)
    return {**done, "uncovered": uncovered} if uncovered else done


def audit(
    source: str | None = None,
    *,
    since: str | None = None,
    limit: int = 50,
    on: str | None = None,
) -> list[Any]:
    """Settings changes newest first: ts, source, what, name, old, new, by, reason.

    ``since`` is a duration (``2d``, ``6h``) or an ISO time.
    """
    if on:
        return _remote(on, "audit", source, since=since, limit=limit)
    return _settings.audit(source, since=since, limit=limit)


#: The tools that only read, and those that change how a source alerts.
READ_TOOLS = [latest, list_notices, show, sources, settings, audit]
WRITE_TOOLS = [set_knob, silence, unsilence, ack]
_dispatch_funcs = READ_TOOLS + WRITE_TOOLS
