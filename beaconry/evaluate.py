"""Alert evaluation: from a run of checks and the last state, decide what (if anything) to say.

:func:`evaluate` is pure: no clock, no environment, no I/O. It returns a
:class:`Decision` holding the notice that is due (or ``None``) and the state to persist
in each outcome: ``on_sent`` if the notice was delivered (or none was due), ``on_failed``
if its delivery failed. The caller (normally :func:`beaconry.monitor.tick`) delivers and
picks one.

The rules:

- **Alert on change.** A failing check is identified by :func:`alert_part` (its
  ``cause``, or its status for a volatile measurement, or its rendered value with
  elapsed times masked). The *signature* of a run is a hash of the sorted parts, so it
  names the set of problems, not their order. An unchanged signature is not news.
- **Reminders with backoff.** An unchanged alert is re-sent as a reminder after
  ``renotify_hours``, then after twice that, and so on, capped at ``renotify_max_hours``.
- **Resolved.** When some alerted checks clear and nothing new broke, a quiet
  "N resolved, M still open" notice; when all clear, "<label> recovered".
- **Hysteresis.** An alerted check that is ok again is *held* until it has stayed ok for
  ``recover_ticks`` runs; a held check keeps its place in the signature, so a check
  flapping around its threshold neither re-alerts nor sends "recovered" each time.
- **Retry backoff.** A notice whose delivery failed is retried at most every
  ``retry_minutes`` while its signature stays the same; a different signature is tried
  at once, so a new problem is never held back by an old one's backoff.
- **Legacy state.** A one-line ``"<sig> <ts>"`` state (whose signature was the unsorted
  join) describing the same alert is adopted, so upgrading neither re-sends nor forgoes
  hysteresis.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone

from beaconry.model import CRIT, OK, Check, Notice, resolve_policy

#: An elapsed time or countdown inside a rendered value ("10h59m", "3 min ago",
#: "12 days left"). Such a value changes every run while the problem stays the same, so
#: :func:`alert_part` masks it. The explicit seam is ``Check.cause``; this is the guard
#: for a check that did not set one.
_ELAPSED = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:d|h|m|s|min|mins|minutes?|hours?|days?|secs?|seconds?)"
    r"(?:\d+\s*(?:h|m|s))*\b(?:\s+(?:ago|left))?",
    re.IGNORECASE,
)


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


def parse_state(raw) -> dict:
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
    except (TypeError, ValueError):
        return default


def iso_utc(ts: float) -> str:
    """An epoch time as ISO-8601 UTC with a ``Z``.

    >>> iso_utc(0)
    '1970-01-01T00:00:00Z'
    """
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Decision:
    """What :func:`evaluate` decided: the notice due (or ``None``) and the next state.

    Persist ``on_sent`` when the notice was delivered or none was due, ``on_failed``
    when delivering it failed (it records the attempt, for the retry backoff).
    """

    notice: Notice | None
    on_sent: dict
    on_failed: dict


def evaluate(
    checks: Iterable,
    state=None,
    *,
    now: float,
    policy=None,
    source: str = "",
    label: str | None = None,
) -> Decision:
    """Decide what to notify about ``checks``, given the last ``state``, at time ``now``.

    ``checks`` are :class:`~beaconry.model.Check` objects or check dicts; ``state`` is
    what the previous decision said to persist (or ``None``, or a legacy one-line
    state); ``policy`` a :class:`~beaconry.model.Policy` or settings data (see
    :func:`~beaconry.model.resolve_policy`); ``label`` names the source in titles
    (default: ``source``).

    >>> d = evaluate([Check("disk", "Disk /", "crit", "95% used")], None, now=0, source="box")
    >>> d.notice.title, d.notice.kind, d.on_sent["alerted"]
    ('box: 1 issue(s)', 'alert', {'disk': 'Disk /: 95% used'})
    >>> evaluate([Check("disk", "Disk /", "crit", "95% used")], d.on_sent, now=60).notice is None
    True
    """
    policy = resolve_policy(policy, source)
    label = label or source or "beaconry"
    checks = [Check.from_mapping(c) for c in checks]
    state = parse_state(state)
    now = int(now)
    renotify = policy.renotify_hours * 3600
    renotify_max = max(renotify, policy.renotify_max_hours * 3600)
    recover_ticks = max(1, int(policy.recover_ticks))
    retry_wait = policy.retry_minutes * 60

    prev_sig = str(state.get("sig", ""))
    prev_ts = _int(state.get("ts"))
    reminders = max(0, _int(state.get("reminders")))
    alerted = state.get("alerted") if isinstance(state.get("alerted"), dict) else {}
    streaks = state.get("ok_streak") if isinstance(state.get("ok_streak"), dict) else {}

    bad = [c for c in checks if c.status != OK]
    parts = {c.key: alert_part(c) for c in bad}
    ok_keys = {c.key for c in checks if c.status == OK}
    labels = {c.key: c.label for c in checks}
    # Held: alerted, ok now, and not yet ok for long enough. A check that is bad again
    # loses its streak; one that vanished from the run entirely is not held. Streaks are
    # kept for every alerted check (not only held ones) until a delivered notice drops
    # it, so a recovered check cannot fall back into "held" while that notice is retried.
    streaks = {k: _int(streaks.get(k)) + 1 for k in alerted if k in ok_keys}
    held = {k: alerted[k] for k, n in sorted(streaks.items()) if n < recover_ticks}
    sig_parts = list(parts.values()) + [held[k] for k in held if k not in parts]
    sig = signature(sig_parts) if sig_parts else "OK"
    if "legacy" in state and parts:
        # The one-line state's signature was the unsorted join and it kept no per-check
        # record: if it describes this same alert, adopt it.
        if prev_sig == _hash(parts.values()):
            prev_sig, alerted = sig, dict(parts)
            state.update(sig=sig, alerted=alerted)
    state.pop("legacy", None)
    state["ok_streak"] = streaks

    def unchanged() -> Decision:
        return Decision(None, dict(state), dict(state))

    def due(kind, title, body, priority, tags, delivered, *, about=()) -> Decision:
        attempt = state.get("attempt") if isinstance(state.get("attempt"), dict) else {}
        if attempt.get("sig") == sig and now - _int(attempt.get("ts")) < retry_wait:
            return unchanged()  # backing off after a failed delivery of this same notice
        notice = Notice(
            source=source,
            ts=iso_utc(now),
            kind=kind,
            title=title,
            body=body,
            priority=priority,
            tags=tags,
            checks=[c.to_dict() for c in checks if c.status != OK or c.key in about],
        )
        sent = {**state, **delivered}
        sent.pop("attempt", None)
        # Recorded as delivered only if delivery worked: a network blip must not
        # silence a real alert. Undelivered, a later run retries.
        failed = {**state, "attempt": {"sig": sig, "ts": now}}
        return Decision(notice, sent, failed)

    if bad:
        body = "\n".join(f"• {c.label}: {c.value}" for c in bad)
        if held:
            body += "\n(recovering: " + ", ".join(labels.get(k, k) for k in held) + ")"
        prio = "high" if any(c.status == CRIT for c in bad) else "default"
        if sig != prev_sig:
            # Resolved: delivered before, gone now (past hysteresis). New: not in the
            # delivered alert in this form. Only-resolved is good news, sent quietly.
            resolved = sorted(k for k in alerted if k not in parts and k not in held)
            new = [k for k, p in parts.items() if alerted.get(k) != p]
            gone = ", ".join(labels.get(k, k) for k in resolved)
            delivered = dict(sig=sig, ts=now, alerted={**held, **parts}, reminders=0)
            if resolved and not new and prev_sig and prev_sig != "OK":
                title = f"{label}: {len(resolved)} resolved, {len(bad)} still open"
                return due(
                    "resolved",
                    title,
                    f"Resolved: {gone}\n{body}",
                    "low",
                    ("white_check_mark",),
                    delivered,
                    about=resolved,
                )
            if resolved:
                body += f"\n(resolved: {gone})"
            return due(
                "alert",
                f"{label}: {len(bad)} issue(s)",
                body,
                prio,
                ("warning",),
                delivered,
                about=resolved,
            )
        if (now - prev_ts) >= min(renotify * 2**reminders, renotify_max):
            title = f"{label}: still {len(bad)} issue(s) (reminder {reminders + 1})"
            return due(
                "reminder",
                title,
                body,
                prio,
                ("warning",),
                dict(ts=now, reminders=reminders + 1),
            )
        return unchanged()
    if held:
        return unchanged()  # recovering: no "recovered" until the held checks stay ok
    cleared = dict(sig="OK", ts=now, alerted={}, reminders=0)
    if prev_sig and prev_sig != "OK":
        return due(
            "recovered",
            f"{label} recovered",
            "All monitored checks are passing again.",
            "low",
            ("white_check_mark",),
            cleared,
            about=set(alerted),
        )
    state.update(cleared)
    return unchanged()
