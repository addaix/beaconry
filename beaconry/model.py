"""The data beaconry speaks: a check result, a notice, and an alert policy.

A :class:`Check` is one measurement of one thing, as a monitor produced it. A
:class:`Notice` is one notification, as it was (or would have been) delivered, with the
checks that caused it and the evidence gathered when it was sent. A :class:`Policy` holds
the knobs of alert evaluation (reminder spacing, recovery hysteresis, retry backoff).

All three round-trip through plain dicts (``to_dict`` / ``from_mapping``), so they can be
stored as JSON and passed over any surface.

>>> c = Check.from_mapping({"key": "disk", "label": "Disk /", "status": "warn", "extra": 1})
>>> (c.key, c.status, c.evidence_units)
('disk', 'warn', ())
>>> Policy.from_mapping({"recover_ticks": 1}).recover_ticks
1
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, fields, replace
from typing import Any

OK, WARN, CRIT = "ok", "warn", "crit"
STATUS_RANK = {OK: 0, WARN: 1, CRIT: 2}
NOTICE_KINDS = ("alert", "reminder", "resolved", "recovered", "test")

#: How much a failing check matters to the person alerted. ``info``: never pushed (an
#: agent handles it, or it calls for nothing). ``needs-action``: pushed once when it
#: starts, reminded slowly, announced when resolved. ``critical``: the system risks
#: stopping; pushed on every run until it clears or is acknowledged.
INFO, NEEDS_ACTION, CRITICAL = "info", "needs-action", "critical"
LEVELS = (INFO, NEEDS_ACTION, CRITICAL)


def _known(cls, mapping: Mapping[str, Any]) -> dict[str, Any]:
    """The items of ``mapping`` that name a field of the dataclass ``cls``."""
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in mapping.items() if k in names}


def _as_mapping(obj) -> Mapping[str, Any]:
    """A mapping view of a dict, a dataclass instance, or any object with attributes."""
    if isinstance(obj, Mapping):
        return obj
    return vars(obj)


@dataclass
class Check:
    """One measurement of one thing, and whether it is ok, a warning, or critical.

    ``value`` is the short current reading, ``detail`` a one-line explanation, and
    ``remedy`` a ready-to-act instruction (often a prompt for an agent), set when not ok.

    Two fields steer deduplication (see :func:`beaconry.evaluate.alert_part`):
    ``cause`` names what is wrong with no measurement in it, and ``volatile`` marks a
    measurement that drifts while the problem stays the same. ``evidence_units`` names
    the system units whose recent journal is worth gathering when this check alerts.
    ``level`` (one of :data:`LEVELS`, or empty for the default) overrides how much the
    check matters when it fails; see :func:`default_level`.
    """

    key: str
    label: str
    status: str = OK
    value: str = ""
    detail: str = ""
    remedy: str = ""
    cause: str = ""
    volatile: bool = False
    evidence_units: tuple[Any, ...] = ()
    level: str = ""

    def __post_init__(self):
        if self.status not in STATUS_RANK:
            raise ValueError(
                f"status must be one of {tuple(STATUS_RANK)}, not {self.status!r}"
            )
        if self.level and self.level not in LEVELS:
            raise ValueError(f"level must be one of {LEVELS}, not {self.level!r}")
        self.evidence_units = tuple(self.evidence_units or ())

    @classmethod
    def from_mapping(cls, obj: Any) -> Check:
        """A :class:`Check` from a dict, another check-like object, or a :class:`Check`.

        Unknown keys are ignored, so a richer record from another monitor is accepted.
        """
        if isinstance(obj, cls):
            return obj
        return cls(**_known(cls, _as_mapping(obj)))

    def to_dict(self) -> dict[str, Any]:
        """The check as a JSON-ready dict."""
        d = asdict(self)
        d["evidence_units"] = list(self.evidence_units)
        return d


def default_level(c: Check) -> str:
    """The level of a check: its own ``level`` if set, else crit is critical, warn is
    needs-action (and ok is info).

    >>> default_level(Check("svc", "caddy", "crit", "inactive"))
    'critical'
    >>> default_level(Check("disk", "Disk /", "warn", "81% used"))
    'needs-action'
    >>> default_level(Check("procs", "procs", "warn", "2 GB", level="info"))
    'info'
    """
    if c.status == OK:
        return INFO
    if c.level:
        return c.level
    return CRITICAL if c.status == CRIT else NEEDS_ACTION


def notice_level(notice: Notice | Mapping[str, Any]) -> str:
    """The level of a notice: the highest :func:`default_level` among its checks.

    A notice about cleared checks only (``resolved``, ``recovered``) is ``info``.

    >>> notice_level({"checks": [{"key": "a", "label": "A", "status": "warn"},
    ...                          {"key": "b", "label": "B", "status": "crit"}]})
    'critical'
    >>> notice_level({"checks": []})
    'info'
    """
    checks = _as_mapping(notice).get("checks") or ()
    rank = 0
    for c in checks:
        try:
            rank = max(rank, LEVELS.index(default_level(Check.from_mapping(c))))
        except (TypeError, ValueError):  # a malformed check must not hide the notice
            continue
    return LEVELS[rank]


@dataclass
class Notice:
    """One notification: what was said, why, with what evidence, and whether it arrived.

    ``kind`` is one of :data:`NOTICE_KINDS`. ``checks`` are the check dicts the notice is
    about, ``silenced`` the failing checks a silence kept out of it (each with the
    ``silence`` id that matched), ``evidence`` what was gathered when it was sent
    (already scrubbed of secrets), and ``delivery`` the outcome:
    ``{"ok": bool, "channel": str, "error": str}``.
    ``id`` is assigned when the notice is recorded in a :class:`~beaconry.history.History`.
    """

    source: str = ""
    ts: str = ""
    kind: str = "alert"
    title: str = ""
    body: str = ""
    priority: str = "default"
    tags: tuple[Any, ...] = ()
    checks: list[Any] = field(default_factory=list)
    silenced: list[Any] = field(default_factory=list)
    evidence: dict[str, Any] = field(default_factory=dict)
    delivery: dict[str, Any] = field(default_factory=dict)
    id: str = ""

    def __post_init__(self):
        if self.kind not in NOTICE_KINDS:
            raise ValueError(f"kind must be one of {NOTICE_KINDS}, not {self.kind!r}")
        self.tags = tuple(self.tags or ())

    @classmethod
    def from_mapping(cls, obj: Any) -> Notice:
        """A :class:`Notice` from a dict (unknown keys ignored) or a :class:`Notice`."""
        if isinstance(obj, cls):
            return obj
        return cls(**_known(cls, _as_mapping(obj)))

    def to_dict(self) -> dict[str, Any]:
        """The notice as a JSON-ready dict."""
        d = asdict(self)
        d["tags"] = list(self.tags)
        return d


@dataclass(frozen=True)
class Policy:
    """How alerts are repeated, held and retried.

    - ``renotify_hours``: an unchanged alert is re-sent as a reminder after this long,
      then after twice that, and so on, capped at ``renotify_max_hours``.
    - ``recover_ticks``: an alerted check must stay ok for this many consecutive
      evaluations before it counts as resolved (hysteresis against flapping).
    - ``retry_minutes``: a notice whose delivery failed is retried at most this often
      while it stays the same.
    - ``group_minutes``: news with no crit in it waits until the last push is at least
      this old, so warnings arriving one by one go out together (0: no grouping).
    """

    renotify_hours: float = 6
    renotify_max_hours: float = 24
    recover_ticks: int = 3
    retry_minutes: float = 30
    group_minutes: float = 60

    def __post_init__(self):
        # Settings data arrives as text from forms and files: coerce, then refuse what
        # would make the monitor spam (a zero reminder interval) or never resolve.
        for name, typ in (
            ("renotify_hours", float),
            ("renotify_max_hours", float),
            ("recover_ticks", int),
            ("retry_minutes", float),
            ("group_minutes", float),
        ):
            try:
                object.__setattr__(self, name, typ(getattr(self, name)))
            except (TypeError, ValueError):
                raise ValueError(
                    f"Policy.{name} must be a number, not {getattr(self, name)!r}"
                ) from None
        for name in ("renotify_hours", "renotify_max_hours", "retry_minutes"):
            if getattr(self, name) <= 0:
                raise ValueError(
                    f"Policy.{name} must be > 0, not {getattr(self, name)!r}"
                )
        if self.group_minutes < 0:
            raise ValueError(
                f"Policy.group_minutes must be >= 0, not {self.group_minutes!r}"
            )
        if self.recover_ticks < 1:
            raise ValueError(
                f"Policy.recover_ticks must be >= 1, not {self.recover_ticks!r}"
            )

    @classmethod
    def from_mapping(
        cls, mapping: Mapping[str, Any], *, base: Policy | None = None
    ) -> Policy:
        """``base`` (default: the defaults) with the policy fields ``mapping`` names."""
        return replace(base or cls(), **_known(cls, mapping or {}))


def resolve_policy(
    policy: Any = None, source: str = "", *, base: Policy | None = None
) -> Policy:
    """The :class:`Policy` for ``source``, from a policy, settings data, or nothing.

    ``policy`` may be ``None`` (``base``), a :class:`Policy` (used as is), or settings
    data: a mapping of policy fields, optionally with per-source overrides under
    ``"sources"``, applied over ``base``. ``base`` defaults to ``Policy()``;
    :func:`~beaconry.monitor.tick` passes the source's stored settings, so the order is
    code defaults < stored settings < the ``policy`` argument.

    >>> resolve_policy().renotify_hours
    6.0
    >>> settings = {"renotify_hours": "2", "sources": {"tw": {"recover_ticks": 1}}}
    >>> p = resolve_policy(settings, "tw")
    >>> (p.renotify_hours, p.recover_ticks)
    (2.0, 1)
    >>> resolve_policy(settings, "mac").recover_ticks
    3
    >>> resolve_policy({"recover_ticks": 2}, base=Policy(renotify_hours=1)).renotify_hours
    1.0
    >>> Policy(renotify_hours=0)
    Traceback (most recent call last):
      ...
    ValueError: Policy.renotify_hours must be > 0, not 0.0
    """
    base = base or Policy()
    if policy is None:
        return base
    if isinstance(policy, Policy):
        return policy
    if not isinstance(policy, Mapping):
        raise TypeError(
            f"policy must be a Policy or a mapping, not {type(policy).__name__}"
        )
    p = Policy.from_mapping(policy, base=base)
    per_source = policy.get("sources")
    if isinstance(per_source, Mapping) and isinstance(per_source.get(source), Mapping):
        p = Policy.from_mapping(per_source[source], base=p)
    return p
