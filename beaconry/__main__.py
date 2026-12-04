# PYTHON_ARGCOMPLETE_OK
"""The ``beaconry`` command line: read the notice history.

::

    beaconry latest [source] [--kind K] [--json] [--on HOST]
    beaconry list [source] [--since 2d] [--kind K] [--q TEXT] [--limit N] [--json] [--on HOST]
    beaconry show <id> [--json] [--on HOST]
    beaconry sources [--json] [--on HOST]

Human output is short; ``--json`` is the format for agents (and what ``--on HOST``
asks the other machine for). Each command is a thin wrapper over the same function in
:mod:`beaconry.tools`.
"""

from __future__ import annotations

import functools
import json as _json

import cw

from beaconry import tools


def _dumps(obj) -> str:
    return _json.dumps(obj, indent=2, ensure_ascii=False)


def _first_line(s: str, width: int = 160) -> str:
    line = (s or "").strip().splitlines()[0] if (s or "").strip() else ""
    return line if len(line) <= width else line[: width - 3] + "..."


def format_notice(n: dict) -> str:
    """A notice as a few lines: header, body, checks (with remedies), evidence summary."""
    d = n.get("delivery") or {}
    delivered = (
        "delivered" if d.get("ok") else f"NOT delivered ({d.get('error') or 'unknown'})"
    )
    out = [
        f"{n['ts']}  [{n['kind']}] {n['title']}  ({delivered} via {d.get('channel', '?')})"
    ]
    out.append(f"id: {n['id']}")
    if n.get("body"):
        out += ["", n["body"]]
    if n.get("checks"):
        out.append("")
        for c in n["checks"]:
            out.append(f"[{c['status']}] {c['label']}: {c.get('value', '')}")
            if c.get("detail"):
                out.append(f"    {_first_line(c['detail'])}")
            if c.get("remedy"):
                out.append(f"    remedy: {_first_line(c['remedy'])}")
    journal = (n.get("evidence") or {}).get("journal") or {}
    if journal:
        out += [
            "",
            "evidence: "
            + ", ".join(
                f"{u} ({len(t.splitlines())} journal lines)" for u, t in journal.items()
            ),
        ]
    return "\n".join(out)


def _errors_as_command_errors(func):
    """Expected failures (unknown id, bad input, a remote error) as one line, no traceback."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except (KeyError, ValueError, tools.RemoteError) as e:
            msg = e.args[0] if isinstance(e, KeyError) and e.args else str(e)
            raise cw.CommandError(f"beaconry: {msg}") from None

    return wrapper


@_errors_as_command_errors
def latest(source: str = None, *, kind: str = None, json: bool = False, on: str = None):
    """The newest notice (of SOURCE), with its checks, remedies and evidence."""
    n = tools.latest(source, kind=kind, on=on)
    if json:
        return _dumps(n)
    return "no notices" if n is None else format_notice(n)


@_errors_as_command_errors
def list_(
    source: str = None,
    *,
    since: str = None,
    kind: str = None,
    q: str = None,
    limit: int = 50,
    json: bool = False,
    on: str = None,
):
    """Notices newest first, one line each (SINCE: a duration like 2d, or an ISO time)."""
    hits = tools.list_notices(source, since=since, kind=kind, q=q, limit=limit, on=on)
    if json:
        return _dumps(hits)
    lines = [
        f"{h['id']}  {h['kind']:<9} {h['title']}"
        + ("" if h["delivered"] else "  [undelivered]")
        for h in hits
    ]
    return "\n".join(lines) or "no notices"


@_errors_as_command_errors
def show(id: str, *, json: bool = False, on: str = None):
    """The full notice with this ID."""
    n = tools.show(id, on=on)
    return _dumps(n) if json else format_notice(n)


@_errors_as_command_errors
def sources(*, json: bool = False, on: str = None):
    """The sources that have notices."""
    s = tools.sources(on=on)
    return _dumps(s) if json else ("\n".join(s) or "no sources")


COMMANDS = {"latest": latest, "list": list_, "show": show, "sources": sources}

_COMMON = {
    "json": {"help": "print JSON (the agent format)"},
    "on": {"help": "read HOST's history over ssh", "metavar": "HOST"},
}
_KIND = {"help": "alert, reminder, resolved, recovered or test", "metavar": "KIND"}
_CONFIG = {
    "latest": {**_COMMON, "source": {"help": "only this source"}, "kind": _KIND},
    "list": {
        **_COMMON,
        "source": {"help": "only this source"},
        "since": {"help": "a duration (2d, 6h) or an ISO time"},
        "kind": _KIND,
        "q": {"help": "text in the title, body or checks", "metavar": "TEXT"},
        "limit": {"help": "at most this many"},
    },
    "show": {**_COMMON, "id": {"help": "a notice id, as list prints it"}},
    "sources": _COMMON,
}


def main(argv=None) -> int:
    """Run the CLI; returns the exit code."""
    return cw.dispatch(COMMANDS, argv, config=_CONFIG, convention=cw.MODERN)


if __name__ == "__main__":
    raise SystemExit(main())
