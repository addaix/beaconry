"""Alert evaluation: from a run of checks and the last state, decide what (if anything) to say.

:func:`evaluate` is pure: no clock, no environment, no I/O. It returns a
:class:`Decision` holding the notice that is due (or ``None``) and the state to persist
in each outcome: ``on_sent`` if the notice was delivered (or none was due), ``on_failed``
if its delivery failed. The caller (normally :func:`beaconry.monitor.tick`) delivers and
picks one.

The rules (one standing policy, by level: see :data:`~beaconry.model.LEVELS`):

- **Levels.** Every failing check has a level: ``info``, ``needs-action`` or
  ``critical``. By default crit is critical and warn is needs-action; a check's own
  ``level`` field, or a ``level=`` callable, says otherwise. Info is never pushed.
- **News is a new check or an escalation.** A check not in the alert already told,
  or one that became critical, is news. A moving value, count or cause inside a check,
  or a de-escalation, updates the record silently.
- **Grouping.** News is pushed once the last push (of any kind) is ``group_minutes``
  old; news with a crit status goes out at once.
- **Critical repeats** on every run until it clears or is acknowledged
  (:func:`beaconry.settings.ack`); acknowledged, it falls back to reminders.
- **Resolved.** A told check that clears (after hysteresis) is announced in a quiet
  "resolved" notice, grouped like news unless it was critical; when nothing is left,
  "<label> recovered".
- **Hysteresis and flap guard.** A check counts as cleared only after
  ``recover_ticks`` good runs; one that cleared within ``renotify_hours`` and comes
  back below critical rejoins the alert silently.
- **Reminders with backoff.** An open alert is re-sent after ``renotify_hours``, then
  twice that, capped at ``renotify_max_hours``, with the current values.
- **Unanswered alerts.** A failed delivery may have arrived all the same (the relay
  answered too late), so what it said counts as possibly told: a check that clears before
  a delivery works is announced as resolved, one that still fails is news, and a critical
  one can be acknowledged.
- **Retry backoff.** A failed push of the same message is retried at most every
  ``retry_minutes``; a different message is tried at once.
- **Silences.** A check covered by an active silence is treated like info, and leaves
  the record of what was told without a "resolved", so adding a silence sends nothing
  and its end while the check still fails is news. Notices list it under ``silenced``.
- **Older states.** A record of what was told in an older format (``"Label: value"``,
  ``"key:status"``) is read as levels without a push, and a one-line ``"<sig> <ts>"``
  state adopts the non-critical checks failing now as already told.

:func:`alert_part` (the dedupe identity of earlier versions) is kept for callers that
use it.
"""

from __future__ import annotations

from typing import Any
import hashlib
import json
import re
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, replace

from beaconry.model import (
    CRIT,
    CRITICAL,
    INFO,
    LEVELS,
    NEEDS_ACTION,
    OK,
    WARN,
    Check,
    Notice,
    default_level,
    resolve_policy,
)
from beaconry.settings import ack_epoch, silenced_by
from beaconry.util import iso_utc

#: An elapsed time or countdown inside a rendered value ("10h59m", "3 min ago",
#: "12 days left"). Such a value changes every run while the problem stays the same, so
#: :func:`alert_part` masks it. The explicit seam is ``Check.cause``; this is the guard
#: for a check that did not set one.
_ELAPSED = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:d|h|m|s|min|mins|minutes?|hours?|days?|secs?|seconds?)"
    r"(?:\d+\s*(?:h|m|s))*\b(?:\s+(?:ago|left))?",
    re.IGNORECASE,
)


#: An acknowledgement made longer than this before the last run is never taken for new, so a
#: state needs to name the ones it read no longer than that.
_ACK_IS_NEW_SECONDS = 86400


def alert_part(c: Check) -> str:
    """The dedupe identity of a failing check: a change in it is news, nothing else is.

    ``cause`` when the check names one; ``key:status`` for a volatile measurement;
    otherwise the rendered ``label: value`` with any elapsed time masked, so
    "1/5 broken" -> "5/5 broken" is news but "unshipped for 10h59m" -> "for 11h09m"
    is not.

    >>> alert_part(Check("m", "Prod", "crit", "main unshipped for 10h59m"))
    'Prod: main unshipped for <t>'
    >>> alert_part(Check("c", "Connectors", "crit", "1/5 broken"))
    'Connectors: 1/5 broken'
    >>> alert_part(Check("m", "Prod", "crit", "for 3h", cause="since deploy abc"))
    'm:crit:since deploy abc'
    >>> alert_part(Check("disk", "Disk /", "warn", "85% used", volatile=True))
    'disk:warn'
    """
    if c.cause:
        return f"{c.key}:{c.status}:{c.cause}"
    if c.volatile:
        return f"{c.key}:{c.status}"
    return f"{c.label}: " + _ELAPSED.sub("<t>", c.value)


def signature(parts: Iterable[str]) -> str:
    """A short hash naming the SET of ``parts`` (order-independent).

    >>> signature(["b", "a"]) == signature(["a", "b"])
    True
    >>> len(signature(["a"]))
    16
    """
    return _hash(sorted(parts))


def _hash(parts) -> str:
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:16]


def parse_state(raw) -> dict[str, Any]:
    """An alert state as a dict, from ``None``, a dict, JSON text, or the legacy line.

    >>> parse_state(None)
    {}
    >>> parse_state('{"sig": "abc", "ts": 5}')
    {'sig': 'abc', 'ts': 5}
    >>> parse_state("abc 5")
    {'sig': 'abc', 'ts': 5, 'legacy': True}
    >>> parse_state("garbage")
    {}
    """
    if raw is None:
        return {}
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, bytes):
        raw = raw.decode(errors="replace")
    try:
        state = json.loads(raw)
        return dict(state) if isinstance(state, dict) else {}
    except ValueError:
        pass
    try:
        sig, ts = raw.split()
        return {"sig": sig, "ts": int(ts), "legacy": True}
    except ValueError:
        return {}


def _int(x, default: int = 0) -> int:
    """``int(x)``, or ``default`` for a value a hand edit or an old version left behind."""
    try:
        return int(x)
    except (TypeError, ValueError, OverflowError):
        return default


@dataclass
class Decision:
    """What :func:`evaluate` decided: the notice due (or ``None``) and the next state.

    Persist ``on_sent`` when the notice was delivered or none was due, ``on_failed``
    when delivering it failed (it records the attempt, for the retry backoff).
    """

    notice: Notice | None
    on_sent: dict[str, Any]
    on_failed: dict[str, Any]


def evaluate(
    checks: Iterable[Any],
    state=None,
    *,
    now: float,
    policy=None,
    source: str = "",
    label: str | None = None,
    silences: Iterable[Any] = (),
    acks: Iterable[Any] | None = (),
    level: Callable[..., Any] | None = None,
) -> Decision:
    """Decide what to notify about ``checks``, given the last ``state``, at time ``now``.

    ``checks`` are :class:`~beaconry.model.Check` objects or check dicts; ``state`` is
    what the previous decision said to persist (or ``None``, or a legacy one-line
    state); ``policy`` a :class:`~beaconry.model.Policy` or settings data (see
    :func:`~beaconry.model.resolve_policy`); ``label`` names the source in titles
    (default: ``source``). ``silences`` and ``acks`` are the source's silence and
    acknowledgement records (:func:`beaconry.settings.silence`,
    :func:`beaconry.settings.ack`); ``acks=None`` when they could not be read. ``level``
    maps a failing check to ``info``, ``needs-action`` or ``critical`` (default:
    :func:`~beaconry.model.default_level`).

    >>> T = 1_800_000_000
    >>> d = evaluate([Check("disk", "Disk /", "warn", "85% used")], None, now=T, source="box")
    >>> d.notice.title, d.notice.kind, d.on_sent["alerted"]
    ('box: 1 issue(s)', 'alert', {'disk': 'needs-action'})
    >>> evaluate([Check("disk", "Disk /", "warn", "86% used")], d.on_sent, now=T + 600).notice
    >>> d = evaluate([Check("svc", "caddy", "crit", "inactive")], None, now=T, source="box")
    >>> d.notice.title, d.notice.priority
    ('box CRITICAL: caddy', 'urgent')
    """
    policy = resolve_policy(policy, source)
    level = level or default_level
    label = label or source or "beaconry"
    checks = [Check.from_mapping(c) for c in checks]
    state = parse_state(state)
    now = int(now)
    renotify = policy.renotify_hours * 3600
    renotify_max = max(renotify, policy.renotify_max_hours * 3600)
    recover_ticks = max(1, int(policy.recover_ticks))
    retry_wait = policy.retry_minutes * 60
    group_gap = policy.group_minutes * 60

    last_push = _int(state.get("ts"))
    remind_ts = _int(state.get("remind_ts")) or last_push
    reminders = max(0, _int(state.get("reminders")))
    by_key = {c.key: c for c in checks}
    silences = [s for s in silences if isinstance(s, Mapping)]
    silenced = {
        c.key: sid
        for c in checks
        if c.status != OK and (sid := silenced_by(c.key, silences, now)) is not None
    }
    levels = {
        c.key: _level(level, c)
        for c in checks
        if c.status != OK and c.key not in silenced
    }
    actionable = {k: v for k, v in levels.items() if v != INFO}
    alerted = _migrate_alerted(_dict(state.get("alerted")), levels, by_key, level)
    # What a failed push announced: it may have arrived, so nothing here counts as told.
    unanswered = {k: v for k, v in _dict(state.get("unanswered")).items() if v in LEVELS}
    # Acknowledged: an ack the last run had not read covers the checks then critical, and
    # lasts while they stay critical.
    acks_read = None if acks is None else dict(_acks_read(state) or {})
    acks = [a for a in acks or () if isinstance(a, Mapping)]
    acked = acknowledged({**state, "alerted": alerted, "unanswered": unanswered}, acks)
    if acks_read is not None:  # those read before too: the settings may come and go
        acks_read.update({a["id"]: ack_epoch(a) for a in acks if _has_id(a)})
        oldest = now - _ACK_IS_NEW_SECONDS
        acks_read = {i: t for i, t in acks_read.items() if _int(t) >= oldest}
    if state.get("legacy") and not alerted:
        # The one-line state kept no per-check record: adopt what fails now as already
        # told, so the upgrade does not re-push it (a critical one still repeats).
        alerted = {k: v for k, v in actionable.items() if v != CRITICAL}
    # A silenced check leaves the record of what was told, with no "resolved": adding a
    # silence sends nothing, and if it still fails when the silence ends, it is news.
    alerted = {k: v for k, v in alerted.items() if k not in silenced}
    unanswered = {k: v for k, v in unanswered.items() if k not in silenced}
    streaks = _dict(state.get("ok_streak"))
    resolved_at = _dict(state.get("resolved_at"))
    pending = [
        x
        for x in state.get("pending_resolved") or []
        if isinstance(x, dict) and isinstance(x.get("key"), str)
    ]

    def name(k):
        return by_key[k].label if k in by_key else k

    acked = {k: t for k, t in acked.items() if actionable.get(k) == CRITICAL}
    known = {k: unanswered.pop(k) for k in acked if k in unanswered}
    if known and not alerted:
        remind_ts = now  # the first the person knows of: its reminders start here
    alerted.update(known)

    # Hysteresis: an alerted check that is no longer actionable counts good runs. One
    # that vanished from the run entirely is not held: nothing will report it good again.
    streaks = {
        k: _int(streaks.get(k)) + 1
        for k in {**alerted, **unanswered}
        if k not in actionable and k in by_key
    }
    held = {k for k, n in streaks.items() if n < recover_ticks}
    for k in {**alerted, **unanswered}:
        if k in actionable or k in held:
            continue
        told, maybe = alerted.pop(k, None), unanswered.pop(k, None)
        pending.append({"key": k, "label": name(k), "level": maybe or told})
        if told:  # else it may never have been said: failing again, it is news
            resolved_at[k] = now
        streaks.pop(k, None)
    resolved_at = {k: t for k, t in resolved_at.items() if now - _int(t) < renotify}

    # News: a check not told about, or one that became critical. One that resolved
    # recently and is back below critical rejoins silently (a flap).
    new, rejoined = [], []
    for k, lvl in actionable.items():
        if k in alerted:
            if lvl == CRITICAL and alerted[k] != CRITICAL:
                new.append(k)
            else:
                alerted[k] = lvl  # de-escalation or a moving value: no news
        elif k in resolved_at and lvl != CRITICAL:
            rejoined.append(k)
        else:
            new.append(k)
    for k in rejoined:
        alerted[k] = actionable[k]
        pending = [p for p in pending if p.get("key") != k]
    for p in [p for p in pending if p.get("key") in actionable]:
        # It fails again before its "resolved" went out: it may still have to be said.
        pending.remove(p)
        unanswered.setdefault(p["key"], p.get("level") or NEEDS_ACTION)
    # As high as each is now: an ack covers what is critical, not what once was.
    unanswered = {k: actionable.get(k, v) for k, v in unanswered.items()}
    loud = [k for k, lvl in actionable.items() if lvl == CRITICAL and k not in acked]

    def body_lines(*, resolved_line: bool = True) -> str:
        order = sorted(actionable, key=lambda k: (actionable[k] != CRITICAL, name(k)))
        lines = [
            ("‼ " if actionable[k] == CRITICAL else "• ")
            + f"{name(k)}: {by_key[k].value}"
            for k in order
        ]
        if held:
            lines.append("(recovering: " + ", ".join(name(k) for k in sorted(held)) + ")")
        if pending and resolved_line:
            lines.append("(resolved: " + ", ".join(p["label"] for p in pending) + ")")
        if loud:
            lines.append("Critical repeats on every run until fixed or acknowledged.")
        return "\n".join(lines)

    def persisted(
        alerted, pending, unanswered, *, pushed=False, reminder=False
    ) -> dict[str, Any]:
        pending = [] if pushed else list(pending)  # a push tells what was resolved
        out = dict(state)
        out.pop("legacy", None)
        out.pop("unanswered", None)
        out.pop("acks_read", None)
        if acks_read is not None:
            out["acks_read"] = {"run": now, "ids": acks_read}
        if unanswered:
            out["unanswered"] = dict(unanswered)
        if alerted or held or pending or "sig" in state:
            out["sig"] = (
                "OK"
                if not alerted and not held and not pending
                else signature(f"{k}:{v}" for k, v in alerted.items())
            )
        out.update(
            ts=now if pushed else last_push,
            remind_ts=now if pushed else remind_ts,
            reminders=(reminders + 1 if reminder else 0) if pushed else reminders,
            alerted=dict(alerted),
            ok_streak=streaks,
            resolved_at=resolved_at,
            acked=acked,
            checked=now,
            pending_resolved=pending,
        )
        return out

    quiet = persisted(alerted, pending, unanswered)

    def push(kind, title, body, priority, tags, *, told, about=(), reminder=False):
        sig = _hash([title, str(sorted(actionable))])
        attempt = _dict(state.get("attempt"))
        if attempt.get("sig") == sig and now - _int(attempt.get("ts")) < retry_wait:
            return Decision(None, quiet, dict(quiet))  # backing off: same message failed
        notice = Notice(
            source=source,
            ts=iso_utc(now),
            kind=kind,
            title=title,
            body=body,
            priority=priority,
            tags=tags,
            checks=[c.to_dict() for c in checks if c.key in actionable or c.key in about],
            silenced=[
                {**c.to_dict(), "silence": silenced[c.key]}
                for c in checks
                if c.key in silenced
            ],
        )
        # This push tells every check that fails now; one still recovering is not settled.
        unsettled = {k: v for k, v in unanswered.items() if k in held}
        sent = persisted(told, pending, unsettled, pushed=True, reminder=reminder)
        sent.pop("attempt", None)
        # Recorded as delivered only if delivery worked: a network blip must not
        # silence a real alert. Undelivered, a later run retries.
        maybe_told = {**unanswered, **{k: actionable[k] for k in new}}
        failed = persisted(alerted, pending, maybe_told)
        failed["attempt"] = {"sig": sig, "ts": now}
        return Decision(notice, sent, failed)

    with_new = {**alerted, **{k: actionable[k] for k in new}}
    n = len(actionable)
    resolved_keys = [p["key"] for p in pending]
    if loud:
        return push(
            "alert",
            f"{label} CRITICAL: {', '.join(name(k) for k in loud)}",
            body_lines(),
            "urgent",
            ("rotating_light",),
            told=with_new,
            about=resolved_keys,
        )
    if new and (
        now - last_push >= group_gap or any(by_key[k].status == CRIT for k in new)
    ):
        prio = "high" if any(by_key[k].status == CRIT for k in actionable) else "default"
        return push(
            "alert",
            f"{label}: {n} issue(s)",
            body_lines(),
            prio,
            ("warning",),
            told=with_new,
            about=resolved_keys,
        )
    if not actionable and not held and (pending or alerted):
        resolved_line = (
            "\n(resolved: " + ", ".join(p["label"] for p in pending) + ")"
            if pending
            else ""
        )
        return push(
            "recovered",
            f"{label} recovered",
            "All monitored checks are passing again." + resolved_line,
            "low",
            ("white_check_mark",),
            told={},
            about=resolved_keys + list(alerted),
        )
    if pending and (
        now - last_push >= group_gap or any(p.get("level") == CRITICAL for p in pending)
    ):
        names = ", ".join(p["label"] for p in pending)
        return push(
            "resolved",
            f"{label}: resolved {names}",
            f"Resolved: {names}\n" + body_lines(resolved_line=False),
            "low",
            ("white_check_mark",),
            told=with_new,
            about=resolved_keys,
        )
    if (
        alerted
        and not new
        and now - remind_ts >= min(renotify * 2**reminders, renotify_max)
    ):
        return push(
            "reminder",
            f"{label}: still {n} issue(s) (reminder {reminders + 1})",
            body_lines(),
            "default",
            ("warning",),
            told=with_new,
            reminder=True,
        )
    return Decision(None, quiet, dict(quiet))


def _level(level: Callable[..., Any], c: Check) -> str:
    lvl = level(c)
    if lvl not in LEVELS:
        # Neither the check nor the answer is quoted: this ends up in logs, unscrubbed.
        raise ValueError(
            f"what level= returns must be one of {LEVELS}; for a check with status "
            f"{c.status!r} it returned something else (a {type(lvl).__name__})"
        )
    return lvl


def critical_keys(state: Mapping[str, Any]) -> list[str]:
    """The checks an acknowledgement by key would cover now: critical at the last run of
    ``state``, whether their alert was delivered or got no answer. ``"all"`` covers only
    the delivered ones. A check that was ok at that run and is still recovering is not
    critical.

    >>> critical_keys({"alerted": {"a": "critical", "b": "needs-action"}})
    ['a']
    >>> critical_keys({"alerted": {}, "unanswered": {"c": "critical"}})
    ['c']
    >>> critical_keys({"alerted": {"a": "critical"}, "ok_streak": {"a": 1}})
    []
    """
    recorded = [_dict(state.get(part)) for part in ("alerted", "unanswered")]
    ok_then = _dict(state.get("ok_streak"))
    return list(
        {
            k: None
            for part in recorded
            for k, v in part.items()
            if v == CRITICAL and _int(ok_then.get(k)) < 1
        }
    )


def covered_by_ack(state: Mapping[str, Any], keys: Collection[str]) -> list[str]:
    """The critical checks of ``state`` that an acknowledgement of ``keys`` covers.

    One whose push got no answer may be unknown to whoever answers ``"all"`` to another
    alert: it is covered by its key only.

    >>> state = {"alerted": {"a": "critical"}, "unanswered": {"b": "critical"}}
    >>> covered_by_ack(state, ["all"]), covered_by_ack(state, ["all", "b"])
    (['a'], ['a', 'b'])
    """
    told = critical_keys({**state, "unanswered": {}}) if "all" in keys else []
    return [k for k in critical_keys(state) if k in keys or k in told]


def acknowledged(state: Mapping[str, Any], acks: Iterable[Any]) -> dict[str, Any]:
    """``{key: time}`` of the checks acknowledged at the last run of ``state`` or since.

    Since: the last run had not read it, whatever the clocks said (up to a day). A state
    that does not name the acknowledgements its last run read goes by the time.

    >>> state = {"alerted": {"a": "critical"}, "checked": 60,
    ...          "acks_read": {"run": 60, "ids": {"a-1": 59}}}
    >>> made = {"keys": ["a"], "ts": "1970-01-01T00:00:59Z"}
    >>> acknowledged(state, [{**made, "id": "a-1"}]), acknowledged(state, [{**made, "id": "a-2"}])
    ({}, {'a': 59})
    """
    acked = _dict(state.get("acked"))
    last_run = _int(state.get("checked")) or _int(state.get("ts"))
    read = _acks_read(state)
    for a in acks:
        t = ack_epoch(a)
        if read is None or not _has_id(a):
            new = t > last_run
        else:
            new = a["id"] not in read and t >= last_run - _ACK_IS_NEW_SECONDS
        if new:
            acked.update({k: int(t) for k in covered_by_ack(state, a.get("keys") or ())})
    return acked


def _acks_read(state: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """``{id: time}`` of the acknowledgements the last run of ``state`` read, or ``None`` when
    it does not say: a run that could not read them, or one of an earlier version, which
    hands on the list of the run before."""
    read = _dict(state.get("acks_read"))
    ids = read.get("ids")
    known = isinstance(ids, Mapping) and read.get("run") == state.get("checked")
    return ids if known else None


def _has_id(a: Mapping[str, Any]) -> bool:
    return isinstance(a.get("id"), str) and bool(a["id"])


def _dict(x) -> dict[str, Any]:
    return dict(x) if isinstance(x, dict) else {}


def _migrate_alerted(
    alerted: dict[str, Any],
    levels: dict[str, Any],
    by_key: dict[str, Any],
    level: Callable[..., Any],
) -> dict[str, Any]:
    """The record of what was told as ``{key: level}``, from any format a state held.

    Older states held the check's alert part (``"key:status"``, ``"key:status:cause"``
    or ``"Label: value"``): such an entry takes the check's current level when it still
    fails, else needs-action. A key whose check is info now is dropped, so the upgrade
    neither pushes nor resolves.
    """
    out = {}
    for k, v in sorted(alerted.items()):  # a stable order, as a sorted JSON file reads
        if v in LEVELS:
            out[k] = v
        elif k in levels:
            out[k] = levels[k]
        elif k in by_key:  # passing now: would it be info if it failed?
            old = (
                str(v)[len(k) + 1 :].split(":", 1)[0]
                if str(v).startswith(k + ":")
                else ""
            )
            status = old if old in (WARN, CRIT) else WARN
            out[k] = _level(level, replace(by_key[k], status=status))
        else:
            out[k] = NEEDS_ACTION
    return {k: v for k, v in out.items() if v != INFO}
