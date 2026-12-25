"""How a source alerts, as data: declared knobs, policy overrides, silences, and an audit.

Adding a check is code; tuning one is data. A monitor DECLARES what may be tuned
(:func:`declare`), reads the current values (:func:`knob`, :func:`knobs`), and anyone with
access to the data (an agent, through the CLI or MCP) can change them within the
declaration (:func:`set_knob`), silence a failing check for a while (:func:`silence`,
:func:`unsilence`), and read back who changed what and why (:func:`audit`).

Every source has the five :class:`~beaconry.model.Policy` fields built in as knobs
(``renotify_hours``, ``renotify_max_hours``, ``recover_ticks``, ``retry_minutes``,
``group_minutes``), with
the ranges in :data:`POLICY_KNOBS`; :func:`~beaconry.monitor.tick` reads them, so the
merge order is code defaults < stored settings < an explicit ``policy=`` argument.

Everything lives in one store (default: JSON files under ``$BEACONRY_HOME/settings/``):

==============================  ==========================================================
``<source>``                    ``{"knobs": {name: value}, "policy": {field: value},
                                "silences": [...], "acks": [...]}``: what was changed
``_declared/<source>``          ``{"knobs": {name: spec}}``: what may be changed
``_shown/<source>``             ``{"names": {text: shown}}``: how the notices show the check
                                keys, and the texts naming checks above, that they do not
                                show as they are; the monitor writes it, and the views and
                                the audit read it
``_audit/<source>/<stamp>-<h>`` one record per change: ts, source, what, name, old, new,
                                by, reason
==============================  ==========================================================

Critical checks repeat on every run until they clear or are acknowledged (:func:`ack`).

Every change is validated before it is written and recorded in the audit. Knobs and
silences are reversible: set a knob back (setting it to its default removes the
override), or :func:`unsilence`.

>>> store = {}
>>> _ = declare("box", {"disk_warn_pct": {"default": 85, "type": "int", "min": 50,
...     "max": 99, "help": "warn above this disk use", "unit": "%"}}, store=store)
>>> knob("box", "disk_warn_pct", store=store)
85
>>> set_knob("box", "disk_warn_pct", "90", by="ops", store=store, now=0)["new"]
90
>>> knobs("box", store=store)
{'disk_warn_pct': 90}
>>> set_knob("box", "disk_warn_pct", 120, by="ops", store=store)
Traceback (most recent call last):
  ...
ValueError: box: disk_warn_pct must be <= 99, not 120
>>> sid = silence("box", "svc:*", for_="4h", reason="planned upgrade", by="ops",
...               store=store, now=0)
>>> [s["match"] for s in silences("box", store=store, now=60)]
['svc:*']
>>> [r["what"] for r in audit("box", store=store)]
['silence', 'knob']
"""

from __future__ import annotations

import fnmatch
import math
import re
import secrets as _secrets
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, MutableMapping
from contextlib import contextmanager, nullcontext
from dataclasses import fields
from functools import cache, lru_cache
from datetime import datetime, timezone
from typing import Any

from beaconry.history import check_source, parse_duration, parse_since
from beaconry.model import Policy
from beaconry.scrub import REDACTED, scrub_text
from beaconry.stores import beaconry_home, default_store, process_lock
from beaconry.util import iso_utc, warn

#: The value types a knob may declare.
KNOB_TYPES = ("int", "float", "str", "bool")
#: The keys a knob declaration may hold (``default`` and ``type`` are required).
SPEC_KEYS = ("default", "type", "min", "max", "help", "unit")

#: The built-in knobs: the :class:`~beaconry.model.Policy` fields, with the ranges a
#: stored change must stay within (wider is possible in code, through ``policy=``).
#: The bounds keep a tuning change from becoming a silence in disguise.
POLICY_KNOBS = {
    "renotify_hours": {
        "type": "float",
        "min": 0.25,
        "max": 168,
        "unit": "h",
        "help": "re-send an unchanged alert after this long (then doubling)",
    },
    "renotify_max_hours": {
        "type": "float",
        "min": 0.25,
        "max": 720,
        "unit": "h",
        "help": "the longest gap between reminders",
    },
    "recover_ticks": {
        "type": "int",
        "min": 1,
        "max": 100,
        "unit": "runs",
        "help": "runs a check must stay ok before it counts as resolved",
    },
    "retry_minutes": {
        "type": "float",
        "min": 1,
        "max": 1440,
        "unit": "min",
        "help": "retry a failed delivery at most this often",
    },
    "group_minutes": {
        "type": "float",
        "min": 0,
        "max": 1440,
        "unit": "min",
        "help": "news with no crit waits until the last push is this old (0: never)",
    },
}
for _f in fields(Policy):
    POLICY_KNOBS[_f.name]["default"] = _f.default

#: The longest a silence may last: past this, change the check or its knobs instead.
MAX_SILENCE_SECONDS = 30 * 86400
#: Ended or expired silences are kept in the source's document this long (the audit
#: keeps them for good).
SILENCE_RETENTION_SECONDS = 30 * 86400
#: Free-text limits: ``by`` is a name, ``reason`` a sentence or two, ``match`` a glob.
MAX_BY, MAX_REASON, MAX_MATCH = 100, 1000, 200

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_SILENCE_ID = re.compile(r"s-[0-9a-f]{8}")
_NOT_AN_ID = "a silence is ended by its id (s-…), which the settings list"
_TRUE = ("true", "yes", "on", "1")
_FALSE = ("false", "no", "off", "0")
_DECLARED, _AUDIT, _SHOWN = "_declared/", "_audit/", "_shown/"
#: Where each kind of knob is stored in a source's document.
_PARTS = {"knob": "knobs", "policy": "policy"}


# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #


def _store(store, *, write: bool = False) -> MutableMapping[str, Any]:
    """``store``, or the default one; reading a default that was never written is ``{}``.

    Reading must not create the data folder: a monitor (or a test) that never tuned
    anything leaves no trace.
    """
    if store is not None:
        return store
    if not write and not (beaconry_home() / "settings").is_dir():
        return {}
    return default_store("settings")


#: One settings change at a time in this process (threads of a server, for instance).
_CHANGING = threading.RLock()


@contextmanager
def _change(store, source: str) -> Iterator[tuple[dict[str, Any], list[Any]]]:
    """``(document, records)`` of ``source`` for one change: the document is written back
    when it is made, then the audit records the caller put in the list.

    Every change reads the whole document, edits it and stores it: one at a time, or the
    last to write drops what the others did. The default store is also locked between
    processes; a caller's own store is guarded within this process only. A change that
    raises writes nothing.
    """
    between_processes = process_lock(f"settings-{source}") if store is None else None
    with _CHANGING, between_processes or nullcontext():
        doc, records = _doc(_store(store), source), []
        yield doc, records
        store = _store(store, write=True)
        store[source] = doc
        for record in records:
            _keep_record(store, record)


def _doc(store, source: str) -> dict[str, Any]:
    """The source's settings document, with its three parts always present."""
    raw = store.get(check_source(source))
    doc = dict(raw) if isinstance(raw, Mapping) else {}
    for part, empty in (
        ("knobs", dict),
        ("policy", dict),
        ("silences", list),
        ("acks", list),
    ):
        if not isinstance(doc.get(part), empty):
            doc[part] = empty()
    return doc


def _now(now) -> float:
    return time.time() if now is None else float(now)


def _epoch(iso: str) -> float:
    dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()


def _text(value, what: str, *, limit: int, required: bool = True) -> str | None:
    """``value`` as a stripped single-purpose string, or ``ValueError``."""
    if value is None and not required:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{what} is required (a non-empty string)")
    value = value.strip()
    if len(value) > limit:
        raise ValueError(f"{what} is too long ({len(value)} > {limit} characters)")
    return value


def _plain_glob(match: str) -> bool:
    """Whether nothing in ``match`` looks like a secret but for a wildcard in it.

    Asked only of a text in which the scrubber hides something. Read both without its
    wildcards (``token:a*1``) and piece by piece: joined to its neighbour, a secret may not
    be recognised.

    >>> [_plain_glob(m) for m in ("topic:orders*", "token:a*1", "svc*token:abc1")]
    [True, False, False]
    """
    pieces = re.split(r"[*?]+", match)
    return all(scrub_text(p) == p for p in ("".join(pieces), *pieces))


def _refuse_secret_key(key: str, *, instead: Callable[[str], str]) -> None:
    """``ValueError`` for a check key that looks like a secret, in clear or hidden.

    In clear it must not be stored. Hidden, as a notice shows it (``token:[REDACTED]``), it
    names no check, and as a glob its brackets are a character class. ``instead`` turns the
    glob of what may be shown (``""`` when nothing is) into what to do.
    """
    shown = scrub_text(key)
    if REDACTED not in key and (shown.replace(REDACTED, "*") == key or _plain_glob(key)):
        return
    shown = shown.replace(REDACTED, "*")
    shown = re.sub(r"[\s\[]", "?", shown)  # no spaces in a match, and "[" starts a class
    shown = scrub_text(shown).replace(REDACTED, "*")  # what is offered is accepted
    hint = instead(shown if any(ch.isalnum() for ch in shown) else "")
    raise ValueError(
        "this check key looks like a secret, so it is hidden in the notices and not stored: "
        f"{hint}give the check a key that does not look like one"
    )


# --------------------------------------------------------------------------- #
# Check names that the notices hide
# --------------------------------------------------------------------------- #

#: The fields of a silence, an acknowledgement and an audit record that may name checks.
_NAMING = ("match", "keys", "reason", "by")
#: How many hidden names are kept for a source, beyond those in use; the oldest go first.
_NAMES_KEPT = 1000


def shown_names(
    source: str, *, store: MutableMapping[str, Any] | None = None
) -> dict[str, str] | None:
    """``{text: shown}``: how the notices of ``source`` show the check keys, and the matches
    and keys in its settings, that they do not show as they are (as of the last run).
    ``None``, and a line on stderr, when that cannot be read: :func:`as_shown` then hides
    all names, and nothing else stops."""
    try:
        return _read_names(source, store)
    except (OSError, ValueError) as e:
        warn(f"unreadable names of {source!r}, showing none: {type(e).__name__}")
        return None


def _read_names(source: str, store: MutableMapping[str, Any] | None) -> dict[str, str]:
    raw = _store(store).get(_SHOWN + check_source(source))
    names = raw.get("names") if isinstance(raw, Mapping) else None
    return {k: str(v) for k, v in names.items()} if isinstance(names, Mapping) else {}


def as_shown(value: Any, names: Mapping[str, str] | None) -> Any:
    """``value`` with each text of ``names`` (:func:`shown_names`) replaced by how it is shown:
    a text, a list of them, or a silence, an acknowledgement or a record of the audit.

    >>> as_shown({"id": "s-1", "match": "q:red"}, {"q:red": "q:[REDACTED]"})
    {'id': 's-1', 'match': 'q:[REDACTED]'}
    >>> as_shown({"id": "s-1", "match": "q:red"}, None)
    {'id': 's-1', 'match': '[REDACTED]'}
    """
    if names is None:
        known, name = re.compile("(?s).+"), lambda m: REDACTED
    elif names:
        known, name = _any_of(tuple(names)), lambda m: names[m.group()]
    else:
        return value

    def show(v: Any) -> Any:
        if isinstance(v, str):
            return v if v == "all" else known.sub(name, v)
        if isinstance(v, list):
            return [show(x) for x in v]
        if isinstance(v, Mapping):
            return {k: show(x) if k in _NAMING else nested(x) for k, x in v.items()}
        return v

    def nested(v: Any) -> Any:  # what a record of the audit says was there, and is now
        return show(v) if isinstance(v, Mapping) else v

    return show(value)


@lru_cache(maxsize=8)
def _any_of(texts: tuple[str, ...]) -> re.Pattern[str]:
    longest_first = sorted(texts, key=len, reverse=True)
    return re.compile("|".join(map(re.escape, longest_first)))


def named_texts(
    source: str, *, store: MutableMapping[str, Any] | None = None
) -> list[str]:
    """What the silences and acknowledgements of ``source`` name checks by."""
    doc = _doc(_store(store), source)
    matches = [s.get("match") for s in doc["silences"] if isinstance(s, Mapping)]
    keys = [a.get("keys") for a in doc["acks"] if isinstance(a, Mapping)]
    acked = [k for ks in keys if isinstance(ks, list) for k in ks if k != "all"]
    return list(dict.fromkeys(t for t in (*matches, *acked) if isinstance(t, str) and t))


def keep_names(
    source: str,
    show: Callable[[str], str | None],
    texts: Iterable[str],
    *,
    afresh: bool = True,
    store: MutableMapping[str, Any] | None = None,
) -> None:
    """Record how the notices show ``texts``, the check keys of a run and what the settings
    name checks by (:func:`named_texts`), for :func:`shown_names`.

    ``show`` gives a text as the notices show it, or ``None`` when it cannot say. Written only
    when it changes, and never when nothing is hidden. A name once hidden stays so, since a
    run may know fewer secrets than another: after a wrong secret, delete the record
    ``_shown/<source>``, which the next run writes again. A record that is no JSON is written
    ``afresh``, or left as it is; one that cannot be read is an ``OSError``.
    """
    try:
        before = _read_names(source, store)
    except ValueError:
        if not afresh:
            return
        before = None
    names, texts = (
        dict(before or {}),
        [t for t in dict.fromkeys(texts) if isinstance(t, str)],
    )
    for text in texts:
        shown = show(text)
        if shown is None or shown == text or shown == names.get(text):
            continue
        # Hidden otherwise before: what either hides, by other secrets, stays hidden.
        names[text] = (show(names[text]) or REDACTED) if text in names else shown
    if names != before:
        in_use = set(texts)
        unused = [t for t in names if t not in in_use]
        for t in unused[: max(0, len(unused) - _NAMES_KEPT)]:
            del names[t]
        _store(store, write=True)[_SHOWN + source] = {"names": names}


# --------------------------------------------------------------------------- #
# Values: coercion and validation against a declaration
# --------------------------------------------------------------------------- #


def _coerce(value, typ: str, what: str):
    """``value`` as ``typ``, accepting the text forms a CLI or a form sends."""

    def refuse():
        return ValueError(f"{what} must be {typ}, not {value!r}")

    if typ == "str":
        if isinstance(value, str):
            return value
        raise refuse()
    if typ == "bool":
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in _TRUE + _FALSE:
            return value.strip().lower() in _TRUE
        raise refuse()
    if isinstance(value, bool):
        raise refuse()
    if typ == "int":
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, str):
            try:
                return int(value.strip())
            except ValueError:
                raise refuse() from None
        raise refuse()
    # float
    try:
        x = float(value) if isinstance(value, (int, float, str)) else None
    except ValueError:
        x = None
    if x is None or not math.isfinite(x):
        raise refuse()
    return x


def _validated(spec: Mapping[str, Any], value, what: str):
    """``value`` coerced to the spec's type and checked against its range."""
    value = _coerce(value, spec["type"], what)
    if spec.get("min") is not None and value < spec["min"]:
        raise ValueError(f"{what} must be >= {spec['min']}, not {value!r}")
    if spec.get("max") is not None and value > spec["max"]:
        raise ValueError(f"{what} must be <= {spec['max']}, not {value!r}")
    return value


def _check_spec(name: str, spec) -> dict[str, Any]:
    """A knob declaration, normalised, or ``ValueError`` naming what is wrong."""
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise ValueError(f"invalid knob name {name!r}: use letters, digits and '_'")
    if name in POLICY_KNOBS:
        raise ValueError(f"knob {name!r} is a built-in policy field; pick another name")
    if not isinstance(spec, Mapping):
        raise ValueError(f"knob {name!r}: the declaration must be a mapping")
    unknown = set(spec) - set(SPEC_KEYS)
    if unknown:
        raise ValueError(
            f"knob {name!r}: unknown keys {sorted(unknown)}; use {SPEC_KEYS}"
        )
    if spec.get("type") not in KNOB_TYPES:
        raise ValueError(f"knob {name!r}: type must be one of {KNOB_TYPES}")
    if "default" not in spec:
        raise ValueError(f"knob {name!r}: a default is required")
    out = {"type": spec["type"]}
    for bound in ("min", "max"):
        if spec.get(bound) is not None:
            if spec["type"] not in ("int", "float"):
                raise ValueError(f"knob {name!r}: {bound} applies to numbers only")
            out[bound] = _coerce(spec[bound], spec["type"], f"knob {name!r} {bound}")
    if "min" in out and "max" in out and out["min"] > out["max"]:
        raise ValueError(f"knob {name!r}: min > max")
    out["default"] = _validated(out, spec["default"], f"knob {name!r} default")
    for key in ("help", "unit"):
        if spec.get(key) is not None:
            out[key] = str(spec[key])
    return {k: out[k] for k in SPEC_KEYS if k in out}


# --------------------------------------------------------------------------- #
# Declared knobs
# --------------------------------------------------------------------------- #


def declare(
    source: str,
    knobs: Mapping[str, Any],
    *,
    store: MutableMapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Declare what may be tuned for ``source``; returns the normalised declaration.

    ``knobs`` maps each name to ``{"default": v, "type": "int|float|str|bool", "min": ?,
    "max": ?, "help": "...", "unit": ?}``. The declaration is stored (only when it
    changed), so another process (the CLI, an MCP server) can list and validate against
    it. It replaces the previous declaration: a knob no longer declared keeps its stored
    value, unused, until it is declared again. A monitor calls this on every run.
    """
    check_source(source)
    if not isinstance(knobs, Mapping):
        raise ValueError("knobs must be a mapping of name -> declaration")
    declared = {"knobs": {name: _check_spec(name, spec) for name, spec in knobs.items()}}
    key = _DECLARED + source
    readable = _store(store)
    try:
        changed = key not in readable or readable.get(key) != declared
    except (OSError, ValueError) as e:  # the code owns this file: write it again
        warn(f"unreadable declaration of {source!r}: {type(e).__name__}: {e}")
        changed = True
    if changed:
        _store(store, write=True)[key] = declared
    return declared["knobs"]


def declarations(
    source: str, *, store: MutableMapping[str, Any] | None = None
) -> dict[str, Any]:
    """The knobs declared for ``source`` (name -> spec); ``{}`` when none are."""
    store = _store(store)
    key = _DECLARED + check_source(source)
    raw = store.get(key)
    knobs = raw.get("knobs") if isinstance(raw, Mapping) else None
    return dict(knobs) if isinstance(knobs, Mapping) else {}


def _spec(source: str, name: str, store) -> tuple[str, dict[str, Any]]:
    """``("knob" | "policy", spec)`` for ``name``, or ``KeyError`` for an undeclared one."""
    if name in POLICY_KNOBS:
        return "policy", POLICY_KNOBS[name]
    declared = declarations(source, store=store)
    if name in declared:
        return "knob", declared[name]
    known = sorted(declared) + sorted(POLICY_KNOBS)
    raise KeyError(f"{source}: no knob {name!r} is declared; known: {', '.join(known)}")


def _effective(
    source: str, name: str, spec: Mapping[str, Any], stored: Mapping[str, Any]
) -> Any:
    """The stored override if it is still valid for ``spec``, else the default."""
    if name not in stored:
        return spec["default"]
    try:
        return _validated(spec, stored[name], f"{source}: {name}")
    except ValueError as e:
        warn(f"ignoring the stored value: {e}; using the default {spec['default']!r}")
        return spec["default"]


def _overrides(store, source: str, part: str) -> dict[str, Any]:
    """What is stored in ``part`` for a monitor to read: nothing, with a warning, when it
    cannot be read. A monitor goes on with the defaults; a change does not (``_change``)."""
    check_source(source)
    try:
        return _doc(store, source)[part]
    except (OSError, ValueError) as e:  # no access, an I/O error, not JSON
        warn(
            f"unreadable settings for {source!r}, using the defaults: {type(e).__name__}: {e}"
        )
        return {}


def knob(source: str, name: str, *, store: MutableMapping[str, Any] | None = None) -> Any:
    """The current value of a declared knob (or policy field) of ``source``: its default,
    with a warning, when the stored settings cannot be read."""
    store = _store(store)
    part, spec = _spec(source, name, store)
    return _effective(source, name, spec, _overrides(store, source, _PARTS[part]))


def knobs(
    source: str, *, store: MutableMapping[str, Any] | None = None
) -> dict[str, Any]:
    """The current value of every declared knob of ``source`` (override or default; the
    defaults, with a warning, when the stored settings cannot be read)."""
    store = _store(store)
    stored = _overrides(store, source, "knobs")
    return {
        name: _effective(source, name, spec, stored)
        for name, spec in declarations(source, store=store).items()
    }


def stored_policy(
    source: str, *, store: MutableMapping[str, Any] | None = None
) -> dict[str, Any]:
    """The policy fields stored for ``source`` (only the valid overrides)."""
    stored = _doc(_store(store), source)["policy"]
    return {
        name: _effective(source, name, spec, stored)
        for name, spec in POLICY_KNOBS.items()
        if name in stored
    }


def source_policy(
    source: str, *, store: MutableMapping[str, Any] | None = None
) -> Policy:
    """The :class:`~beaconry.model.Policy` of ``source``: code defaults < stored settings."""
    return Policy.from_mapping(stored_policy(source, store=store))


def set_knob(
    source: str,
    name: str,
    value,
    *,
    by: str,
    reason: str | None = None,
    store: MutableMapping[str, Any] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Set a declared knob (or a policy field) of ``source``; returns the audit record.

    ``value`` is validated against the declaration (type, ``min``, ``max``); text is
    converted (``"12"`` for an int, ``"yes"`` for a bool). An undeclared name is refused.
    Setting a knob to its default removes the override. ``by`` says who made the
    change, ``reason`` why; both go to the audit.
    """
    check_source(source)
    by = _text(by, "by", limit=MAX_BY)
    reason = _text(reason, "reason", limit=MAX_REASON, required=False)
    part, spec = _spec(source, name, _store(store))
    new = _validated(spec, value, f"{source}: {name}")
    with _change(store, source) as (doc, records):
        bucket = doc[_PARTS[part]]
        if part == "policy":
            current = Policy.from_mapping(stored_policy(source, store=store))
            Policy.from_mapping({name: new}, base=current)  # the Policy's own rules too
        old = _effective(source, name, spec, bucket)
        if new == spec["default"]:
            bucket.pop(name, None)
        else:
            bucket[name] = new
        record = _record(source, part, name, old, new, by, reason, _now(now))
        records.append(record)
    return record


# --------------------------------------------------------------------------- #
# Silences
# --------------------------------------------------------------------------- #


def is_active(s: Mapping[str, Any], now: float) -> bool:
    """Whether silence ``s`` applies at ``now`` (not ended, not expired)."""
    if s.get("ended"):
        return False
    until = s.get("until")
    try:
        return until is None or _epoch(until) > now
    except (TypeError, ValueError):
        return False


def silenced_by(
    key: str, silences: Iterable[Mapping[str, Any]], now: float
) -> str | None:
    """The id of the first active silence whose ``match`` covers check ``key``, if any.

    ``match`` is a check key or an ``fnmatch`` glob (``"svc:*"``).

    >>> s = [{"id": "s-1", "match": "svc:*", "until": "2100-01-01T00:00:00Z"}]
    >>> silenced_by("svc:web", s, 0), silenced_by("disk", s, 0)
    ('s-1', None)
    """
    for s in silences:
        if is_active(s, now) and fnmatch.fnmatchcase(key, str(s.get("match", ""))):
            return str(s.get("id", ""))
    return None


def check_match(match: str) -> str:
    """``match`` as :func:`silence` stores it, or ``ValueError``."""
    match = _text(match, "match", limit=MAX_MATCH)
    _refuse_secret_key(match, instead=lambda g: f"use the glob {g!r}, or " if g else "")
    if any(ch.isspace() for ch in match):
        raise ValueError(
            "match must be a check key or a glob, without spaces (? stands for one)"
        )
    return match


def silence(
    source: str,
    match: str,
    *,
    until: str | None = None,
    for_: str | None = None,
    reason: str,
    by: str,
    store: MutableMapping[str, Any] | None = None,
    now: float | None = None,
    max_seconds: float = MAX_SILENCE_SECONDS,
) -> str:
    """Silence the failing checks of ``source`` that ``match`` covers; returns its id.

    ``match`` is a check key or an ``fnmatch`` glob (``"svc:*"``). Give exactly one end:
    ``for_`` (a duration: ``"4h"``, ``"2d"``) or ``until`` (an ISO time), at most
    ``max_seconds`` ahead. While active, a matching failing check is left out of what
    is sent and out of the alert's signature (so adding the silence sends nothing, and
    its expiry while the check still fails is news); recorded notices list it under
    ``silenced``.
    """
    check_source(source)
    match = check_match(match)
    reason = _text(reason, "reason", limit=MAX_REASON)
    by = _text(by, "by", limit=MAX_BY)
    now = _now(now)
    if (until is None) == (for_ is None):
        raise ValueError(
            "give exactly one of for_ (a duration like 4h) or until (an ISO time)"
        )
    if for_ is not None:
        end = now + parse_duration(for_)
    else:
        try:
            end = _epoch(until)
        except (TypeError, ValueError):
            raise ValueError(f"until must be an ISO time, not {until!r}") from None
    if end <= now:
        raise ValueError(f"the silence would end in the past ({iso_utc(end)})")
    if end - now > max_seconds:
        raise ValueError(
            f"a silence lasts at most {max_seconds / 86400:g} days; "
            "for longer, change the check or its knobs"
        )
    sid = "s-" + _secrets.token_hex(4)
    new = {
        "id": sid,
        "match": match,
        "until": iso_utc(end),
        "reason": reason,
        "by": by,
        "created": iso_utc(now),
    }
    with _change(store, source) as (doc, records):
        doc["silences"] = _pruned(doc["silences"], now) + [new]
        records.append(_record(source, "silence", sid, None, new, by, reason, now))
    return sid


def _pruned(silences: list[Any], now: float) -> list[Any]:
    """``silences`` without those over and done with for longer than the retention."""

    def keep(s) -> bool:
        if not isinstance(s, Mapping):
            return False
        end = s.get("ended") or s.get("until")
        try:
            return end is None or now - _epoch(end) < SILENCE_RETENTION_SECONDS
        except (TypeError, ValueError):
            return False

    return [s for s in silences if keep(s)]


def unsilence(
    source: str,
    id: str,
    *,
    by: str,
    reason: str | None = None,
    store: MutableMapping[str, Any] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """End silence ``id`` of ``source`` now; returns it. It stays listed, as ended."""
    check_source(source)
    by = _text(by, "by", limit=MAX_BY)
    reason = _text(reason, "reason", limit=MAX_REASON, required=False)
    now = _now(now)

    def find(silences) -> tuple[int, Mapping[str, Any]]:
        for i, s in enumerate(silences):
            if isinstance(s, Mapping) and s.get("id") == id:
                break
        else:
            known = isinstance(id, str) and _SILENCE_ID.fullmatch(id)
            raise KeyError(f"{source}: no silence {id!r}" if known else _NOT_AN_ID)
        if not is_active(s, now):
            raise ValueError(f"{source}: silence {id!r} is not active (ended or expired)")
        return i, s

    find(_doc(_store(store), source)["silences"])  # refused before any file is made
    with _change(store, source) as (doc, records):
        i, s = find(doc["silences"])
        ended = {**s, "ended": iso_utc(now), "ended_by": by}
        doc["silences"][i] = ended
        records.append(_record(source, "unsilence", id, dict(s), ended, by, reason, now))
    return ended


def silences(
    source: str,
    *,
    active_only: bool = True,
    store: MutableMapping[str, Any] | None = None,
    now: float | None = None,
) -> list[Any]:
    """The silences of ``source`` (each with ``active``), oldest first, as they are stored:
    :func:`view` and :func:`as_shown` name checks as the notices do."""
    now = _now(now)
    out = []
    for s in _doc(_store(store), source)["silences"]:
        if isinstance(s, Mapping):
            active = is_active(s, now)
            if active or not active_only:
                out.append({**s, "active": active})
    return out


# --------------------------------------------------------------------------- #
# Acknowledgements
# --------------------------------------------------------------------------- #


def check_ack_key(key: str) -> None:
    """``ValueError`` when ``key`` is not one check key, or looks like a secret."""
    if not isinstance(key, str) or not key.strip():
        raise ValueError("key: give one check key as text, or 'all'")
    _refuse_secret_key(key, instead=lambda _: "acknowledge 'all', or ")


def ack(
    source: str,
    keys,
    *,
    by: str,
    reason: str | None = None,
    store: MutableMapping[str, Any] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Acknowledge critical checks of ``source``: they stop repeating on every run.

    ``keys`` is a check key, a list of them, or ``"all"`` (alone, or beside named keys). An
    acknowledgement covers the checks recorded as critical by the last run that did not read
    it yet, the one under way when it is made included (``"all"``: those
    whose alert was delivered; one whose push got no answer is covered by its key), while
    each stays critical: it then falls back to reminders, and if it turns critical again
    later it repeats again. Returns the acknowledgement (recorded in the audit).
    """
    check_source(source)
    keys = [keys] if isinstance(keys, str) else list(keys or [])
    if not keys or not all(isinstance(k, str) and k.strip() for k in keys):
        raise ValueError("keys: give a check key, several, or 'all'")
    keys = list(dict.fromkeys(k.strip() for k in keys))
    for k in keys:
        check_ack_key(k)
    by = _text(by, "by", limit=MAX_BY)
    reason = _text(reason, "reason", limit=MAX_REASON, required=False)
    now = _now(now)
    new = {
        "id": "a-" + _secrets.token_hex(4),
        "keys": keys,
        "ts": iso_utc(now),
        "by": by,
        "reason": reason,
    }
    with _change(store, source) as (doc, records):
        doc["acks"] = [
            a
            for a in doc["acks"]
            if isinstance(a, Mapping) and now - ack_epoch(a) < SILENCE_RETENTION_SECONDS
        ] + [new]
        records.append(_record(source, "ack", new["id"], None, new, by, reason, now))
    return new


def ack_epoch(a: Mapping[str, Any]) -> float:
    """The time of acknowledgement ``a`` (epoch seconds; 0 if unreadable).

    >>> ack_epoch({"keys": ["all"], "ts": "1970-01-01T00:01:00Z"})
    60.0
    """
    try:
        return _epoch(a.get("ts"))
    except (TypeError, ValueError):
        return 0.0


def acks(source: str, *, store: MutableMapping[str, Any] | None = None) -> list[Any]:
    """The acknowledgements of ``source`` (``{"id", "keys", "ts", "by", "reason"}``), as
    they are stored: :func:`view` and :func:`as_shown` name checks as the notices do."""
    return [a for a in _doc(_store(store), source)["acks"] if isinstance(a, Mapping)]


# --------------------------------------------------------------------------- #
# Audit
# --------------------------------------------------------------------------- #


def _record(source, what, name, old, new, by, reason, now) -> dict[str, Any]:
    return {
        "ts": iso_utc(now),
        "source": source,
        "what": what,
        "name": name,
        "old": old,
        "new": new,
        "by": by,
        "reason": reason,
    }


def _keep_record(store, record: Mapping[str, Any]) -> None:
    stamp = record["ts"].replace("-", "").replace(":", "")
    while True:  # the clock's nanoseconds order two changes made in the same second
        key = f"{_AUDIT}{record['source']}/{stamp}-{time.time_ns():020d}"
        if key not in store:
            break
    store[key] = record


def audit(
    source: str | None = None,
    *,
    since=None,
    limit: int | None = 50,
    store: MutableMapping[str, Any] | None = None,
) -> list[Any]:
    """Settings changes, newest first: ts, source, what, name, old, new, by, reason. They
    name checks as the notices do.

    ``since`` is a duration (``"2d"``) or an ISO time.
    """
    store = _store(store)
    prefix = _AUDIT + (check_source(source) + "/" if source else "")
    keys = sorted(
        (k for k in store if k.startswith(prefix)),
        key=lambda k: k.rsplit("/", 1)[-1],
        reverse=True,
    )
    floor = parse_since(since) if since else None
    names = cache(lambda source: shown_names(source, store=store))
    out = []
    for k in keys:
        try:
            r = dict(store[k])
        except Exception:  # noqa: BLE001 - one unreadable record must not hide the rest
            continue
        if floor and str(r.get("ts", "")) < floor:
            break
        out.append(as_shown(r, names(k[len(_AUDIT) :].split("/", 1)[0])))
        if limit and len(out) >= limit:
            break
    return out


# --------------------------------------------------------------------------- #
# The whole picture
# --------------------------------------------------------------------------- #


def configured_sources(*, store: MutableMapping[str, Any] | None = None) -> list[Any]:
    """The sources that have declared knobs or stored settings."""
    out = set()
    for k in _store(store):
        if k.startswith(_DECLARED):
            out.add(k[len(_DECLARED) :])
        elif "/" not in k:
            out.add(k)
    return sorted(out)


def view(
    source: str,
    *,
    store: MutableMapping[str, Any] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Everything about how ``source`` alerts: knobs, policy, active silences.

    Each knob and policy field comes with its ``value``, ``default``, ``overridden``
    and its declaration (type, range, help, unit). ``stale`` lists stored values of
    knobs no longer declared (unused), when there are any.
    """
    store = _store(store)
    doc, names = _doc(store, source), shown_names(source, store=store)

    def entry(name, spec, stored):
        return {
            "value": _effective(source, name, spec, stored),
            "overridden": name in stored,
            **spec,
        }

    declared = declarations(source, store=store)
    out = {
        "source": source,
        "knobs": {n: entry(n, s, doc["knobs"]) for n, s in declared.items()},
        "policy": {n: entry(n, s, doc["policy"]) for n, s in POLICY_KNOBS.items()},
        "silences": as_shown(silences(source, store=store, now=now), names),
        "acks": as_shown(doc["acks"], names),
    }
    stale = {n: v for n, v in doc["knobs"].items() if n not in declared}
    if stale:
        out["stale"] = stale
    return out
