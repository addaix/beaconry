"""The history of every notice: what was sent, when, why, with what evidence.

A :class:`History` wraps any ``MutableMapping`` (by default JSON files under
``~/.local/share/beaconry/history/``). Keys sort by time within a source:
``<source>/<YYYYmmddTHHMMSSZ>-<6 hex>``, so the newest notice is the largest key.

>>> h = History({})
>>> nid = h.add(Notice(source="box", ts="2026-12-04T10:00:00Z", title="box: 1 issue(s)"))
>>> nid.startswith("box/20261204T100000Z-")
True
>>> h.latest("box").title
'box: 1 issue(s)'
>>> h.sources()
['box']
"""

from __future__ import annotations

from typing import Any
import re
import secrets as _secrets
import time
from collections.abc import Iterator, Mapping, MutableMapping
from datetime import datetime, timezone

from beaconry.model import LEVELS, Notice, notice_level

_SOURCE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*/\d{8}T\d{6}Z-[0-9a-f]{6}")
_DURATION = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([smhdw])\s*$", re.IGNORECASE)
_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 7 * 86400}


def check_source(source: str) -> str:
    """``source`` if it is a valid source name (letters, digits, ``_.-``), else raise.

    >>> check_source("tw")
    'tw'
    >>> check_source("a/b")
    Traceback (most recent call last):
      ...
    ValueError: invalid source name 'a/b': use letters, digits, '_', '.', '-'
    """
    if not isinstance(source, str) or not _SOURCE.fullmatch(source):
        raise ValueError(
            f"invalid source name {source!r}: use letters, digits, '_', '.', '-'"
        )
    return source


def _parse_ts(ts: str) -> datetime:
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def parse_duration(text: str) -> float:
    """Seconds in a duration like ``"90s"``, ``"30m"``, ``"4h"``, ``"2d"`` or ``"1w"``.

    >>> parse_duration("4h"), parse_duration("1.5d")
    (14400.0, 129600.0)
    >>> parse_duration("soon")
    Traceback (most recent call last):
      ...
    ValueError: a duration looks like '30m', '4h', '2d' or '1w', not 'soon'
    """
    m = _DURATION.match(str(text))
    if not m:
        raise ValueError(f"a duration looks like '30m', '4h', '2d' or '1w', not {text!r}")
    return float(m.group(1)) * _SECONDS[m.group(2).lower()]


def parse_since(since: str | datetime, *, now: float | None = None) -> str:
    """An ISO-UTC lower bound from a duration (``"2d"``, ``"6h"``), an ISO time, or a datetime.

    >>> parse_since("2d", now=2 * 86400)
    '1970-01-01T00:00:00Z'
    >>> parse_since("2026-12-04T10:00:00Z")
    '2026-12-04T10:00:00Z'
    >>> parse_since("2026-12-04")
    '2026-12-04T00:00:00Z'
    """
    if isinstance(since, datetime):
        dt = since if since.tzinfo else since.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if _DURATION.match(str(since)):
        now = time.time() if now is None else now
        start = now - parse_duration(since)
        return datetime.fromtimestamp(start, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        return parse_since(datetime.fromisoformat(str(since).replace("Z", "+00:00")))
    except ValueError:
        raise ValueError(
            f"since must be a duration like '2d' or '6h', or an ISO time, not {since!r}"
        ) from None


def _stamp(key: str) -> str:
    """The time part of a history key (what sorts it)."""
    return key.rsplit("/", 1)[-1]


def _order(key: str) -> tuple[str, str]:
    """The sort key of a history key: its time, then the key (a total order)."""
    return (_stamp(key), key)


class History:
    """Notices, newest first, in a ``MutableMapping`` (default: JSON files on disk)."""

    def __init__(self, store: MutableMapping[str, Any] | None = None):
        if store is None:
            from beaconry.stores import default_store

            store = default_store("history")
        self.store = store

    def add(self, notice: Notice | Mapping[str, Any]) -> str:
        """Record ``notice`` (a :class:`Notice` or dict); return its new id."""
        notice = Notice.from_mapping(notice)
        source = check_source(notice.source)
        stamp = _parse_ts(notice.ts).strftime("%Y%m%dT%H%M%SZ")
        while True:
            nid = f"{source}/{stamp}-{_secrets.token_hex(3)}"
            if nid not in self.store:
                break
        notice.id = nid
        self.store[nid] = notice.to_dict()
        return nid

    def get(self, id: str) -> Notice:
        """The notice with this ``id``; ``KeyError`` if there is none (or it is malformed)."""
        if not isinstance(id, str) or not _ID.fullmatch(id):
            raise KeyError(id)
        return Notice.from_mapping(self.store[id])

    def _keys(self, source: str | None = None) -> list[str]:
        """Keys newest first, for one source or all (ties broken by the key itself)."""
        if source is not None:
            prefix = check_source(source) + "/"
            keys = [k for k in self.store if k.startswith(prefix)]
        else:
            keys = list(self.store)
        return sorted(keys, key=_order, reverse=True)

    def _iter(
        self,
        source: str | None = None,
        *,
        since: str | datetime | None = None,
        kind: str | None = None,
        level: str | None = None,
        before: str | None = None,
    ) -> Iterator[Notice]:
        floor = parse_since(since).replace("-", "").replace(":", "") if since else None
        if level is not None and level not in LEVELS:
            raise ValueError(f"level must be one of {LEVELS}, not {level!r}")
        if before is not None and not (isinstance(before, str) and _ID.fullmatch(before)):
            raise ValueError(f"before must be a notice id, not {before!r}")
        for k in self._keys(source):
            if before is not None and _order(k) >= _order(before):
                continue
            if floor and _stamp(k) < floor:
                break
            try:
                n = self.get(k)
            except Exception:  # noqa: BLE001 - one unreadable record must not hide the rest
                continue
            if kind is not None and n.kind != kind:
                continue
            if level is not None and notice_level(n) != level:
                continue
            yield n

    def latest(
        self, source: str | None = None, *, kind: str | None = None
    ) -> Notice | None:
        """The newest notice (of ``source``, of ``kind``), or ``None``."""
        return next(self._iter(source, kind=kind), None)

    def search(
        self,
        source: str | None = None,
        *,
        since: str | datetime | None = None,
        kind: str | None = None,
        q: str | None = None,
        level: str | None = None,
        before: str | None = None,
        limit: int | None = 50,
    ) -> list[Notice]:
        """Notices newest first, filtered by source, start time, kind, level and text.

        ``since`` is a duration (``"2d"``), an ISO time or a datetime; ``q`` matches
        (case-insensitively) the title, the body, and the checks' labels, values and
        details; ``level`` is the notice's level (:func:`~beaconry.model.notice_level`).
        ``before`` is a notice id: only older notices are returned, so the last id of
        one page is the cursor of the next.
        """
        needle = q.lower() if q else None
        out: list[Notice] = []
        it = self._iter(source, since=since, kind=kind, level=level, before=before)
        for n in it:
            if needle is None or needle in _haystack(n):
                out.append(n)
                if limit and len(out) >= limit:
                    break
        return out

    def sources(self) -> list[str]:
        """The sources that have notices."""
        return sorted({k.split("/", 1)[0] for k in self.store if "/" in k})


def _haystack(n: Notice) -> str:
    parts = [n.title, n.body]
    for c in n.checks:
        parts += [str(c.get(f, "")) for f in ("label", "value", "detail")]
    return "\n".join(parts).lower()
