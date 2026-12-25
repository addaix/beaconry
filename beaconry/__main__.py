# PYTHON_ARGCOMPLETE_OK
"""The ``beaconry`` command line: read the notice history, read and tune the settings.

::

    beaconry latest [source] [--kind K] [--json] [--on HOST]
    beaconry list [source] [--since 2d] [--kind K] [--level L] [--q TEXT] [--before ID]
                  [--limit N] [--json] [--on HOST]
    beaconry show <id> [--json] [--on HOST]
    beaconry sources [--json] [--on HOST]
    beaconry settings [source] [--json] [--on HOST]
    beaconry set <source> <name> <value> --by WHO [--reason TEXT] [--json] [--on HOST]
    beaconry silence <source> <match> (--for 4h | --until ISO) --reason TEXT --by WHO
    beaconry unsilence <source> <id> --by WHO [--reason TEXT]
    beaconry ack <source> <key|all> --by WHO [--reason TEXT]
    beaconry audit [source] [--since 2d] [--limit N] [--json] [--on HOST]
    beaconry schema                     # the JSON Schema of the records (for other languages)
    beaconry mcp [--read-only]          # the same tools over MCP (the mcp extra)

Human output is short; ``--json`` is the format for agents (and what ``--on HOST``
asks the other machine for). Each command is a thin wrapper over the same function in
:mod:`beaconry.tools`.
"""

from __future__ import annotations

from typing import Any
import functools
import json as _json

import cw

from beaconry import tools


def _dumps(obj) -> str:
    return _json.dumps(obj, indent=2, ensure_ascii=False)


def _first_line(s: str, width: int = 160) -> str:
    line = (s or "").strip().splitlines()[0] if (s or "").strip() else ""
    return line if len(line) <= width else line[: width - 3] + "..."


def format_notice(n: dict[str, Any]) -> str:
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
    """Expected failures (unknown id, bad input, an unreadable file, a remote error) as one
    line, no traceback."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except (KeyError, ValueError, OSError, tools.RemoteError) as e:
            msg = e.args[0] if isinstance(e, KeyError) and e.args else str(e)
            raise cw.CommandError(f"beaconry: {msg}") from None

    return wrapper


@_errors_as_command_errors
def latest(
    source: str = None, *, kind: str = None, json: bool = False, on: str = None
) -> str:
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
    level: str = None,
    before: str = None,
    limit: int = 50,
    json: bool = False,
    on: str = None,
) -> str:
    """Notices newest first, one line each (SINCE: a duration like 2d, or an ISO time)."""
    hits = tools.list_notices(
        source,
        since=since,
        kind=kind,
        q=q,
        level=level,
        before=before,
        limit=limit,
        on=on,
    )
    if json:
        return _dumps(hits)
    lines = [
        f"{h['id']}  {h['kind']:<9} {h['title']}"
        + ("" if h["delivered"] else "  [undelivered]")
        for h in hits
    ]
    return "\n".join(lines) or "no notices"


@_errors_as_command_errors
def show(id: str, *, json: bool = False, on: str = None) -> str:
    """The full notice with this ID."""
    n = tools.show(id, on=on)
    return _dumps(n) if json else format_notice(n)


@_errors_as_command_errors
def sources(*, json: bool = False, on: str = None) -> str:
    """The sources that have notices."""
    s = tools.sources(on=on)
    return _dumps(s) if json else ("\n".join(s) or "no sources")


def format_settings(v: dict[str, Any]) -> str:
    """A source's settings as a few lines: knobs, policy, active silences."""
    out = [f"{v['source']}:"]

    def line(name, e):
        unit = f" {e['unit']}" if e.get("unit") else ""
        rng = ""
        if e.get("min") is not None or e.get("max") is not None:
            rng = f" [{e.get('min', '')}..{e.get('max', '')}]"
        mark = f" (default {e['default']})" if e["overridden"] else ""
        hint = f"  - {e['help']}" if e.get("help") else ""
        return f"  {name} = {e['value']}{unit}{mark}{rng}{hint}"

    if v["knobs"]:
        out.append(" knobs:")
        out += [line(n, e) for n, e in v["knobs"].items()]
    out.append(" policy:")
    out += [line(n, e) for n, e in v["policy"].items()]
    if v.get("silences"):
        out.append(" silenced:")
        out += [
            f"  {s['id']}  {s['match']} until {s['until']} by {s['by']}: {s['reason']}"
            for s in v["silences"]
        ]
    if v.get("acks"):
        out.append(" acknowledged:")
        out += [
            f"  {a['id']}  {', '.join(a['keys'])} at {a['ts']} by {a['by']}"
            for a in v["acks"]
        ]
    if v.get("stale"):
        out.append(" stored but no longer declared: " + ", ".join(v["stale"]))
    return "\n".join(out)


@_errors_as_command_errors
def settings(source: str = None, *, json: bool = False, on: str = None) -> str:
    """How SOURCE alerts: declared knobs (current, default, help), policy, silences."""
    v = tools.settings(source, on=on)
    if json:
        return _dumps(v)
    views = v if isinstance(v, list) else [v]
    return "\n\n".join(format_settings(x) for x in views) or "no sources"


@_errors_as_command_errors
def set_(
    source: str,
    name: str,
    value: str,
    *,
    by: str = None,
    reason: str = None,
    json: bool = False,
    on: str = None,
) -> str:
    """Set knob (or policy field) NAME of SOURCE to VALUE, within its declared range."""
    r = tools.set_knob(source, name, value, by=by, reason=reason, on=on)
    if json:
        return _dumps(r)
    return f"{r['source']}: {r['name']} {r['old']} -> {r['new']} (by {r['by']})"


@_errors_as_command_errors
def silence(
    source: str,
    match: str,
    *,
    for_: str = None,
    until: str = None,
    reason: str = None,
    by: str = None,
    json: bool = False,
    on: str = None,
) -> str:
    """Silence SOURCE's failing checks matching MATCH (a key or a glob) for a while."""
    s = tools.silence(source, match, for_=for_, until=until, reason=reason, by=by, on=on)
    if json:
        return _dumps(s)
    return f"silenced {s['match']} on {source} until {s['until']} (id {s['id']})"


@_errors_as_command_errors
def unsilence(
    source: str,
    id: str,
    *,
    by: str = None,
    reason: str = None,
    json: bool = False,
    on: str = None,
) -> str:
    """End silence ID of SOURCE now."""
    s = tools.unsilence(source, id, by=by, reason=reason, on=on)
    return _dumps(s) if json else f"ended silence {s['id']} ({s['match']}) on {source}"


@_errors_as_command_errors
def audit(
    source: str = None,
    *,
    since: str = None,
    limit: int = 50,
    json: bool = False,
    on: str = None,
) -> str:
    """Settings changes newest first: who changed what, from what, to what, and why."""
    records = tools.audit(source, since=since, limit=limit, on=on)
    if json:
        return _dumps(records)

    def brief(x):
        if isinstance(x, dict):
            return x.get("match") or ",".join(x.get("keys") or ()) or x.get("id") or "?"
        return "-" if x is None else str(x)

    lines = [
        f"{r['ts']}  {r['source']}  {r['what']} {r['name']}: "
        f"{brief(r['old'])} -> {brief(r['new'])}  by {r['by']}"
        + (f" ({r['reason']})" if r.get("reason") else "")
        for r in records
    ]
    return "\n".join(lines) or "no changes"


@_errors_as_command_errors
def ack(
    source: str,
    key: str,
    *,
    by: str = None,
    reason: str = None,
    json: bool = False,
    on: str = None,
) -> str:
    """Acknowledge critical check KEY of SOURCE (or all): it stops repeating every run."""
    a = tools.ack(source, key, by=by, reason=reason, on=on)
    if json:
        return _dumps(a)
    said = f"acknowledged {', '.join(a['keys'])} on {source}"
    if a.get("uncovered"):
        said += (
            f"; not covered, their alert got no answer: {', '.join(a['uncovered'])} "
            "(acknowledge them by key, or once the retry arrives)"
        )
    return said


def schema() -> str:
    """The JSON Schema of beaconry's records (for another language's types)."""
    from beaconry.schema import json_schema

    return _dumps(json_schema())


def mcp(*, read_only: bool = False) -> None:
    """Serve the tools over MCP on stdio (needs the extra: beaconry[mcp])."""
    from beaconry import mcp as _mcp

    _mcp.main(["--read-only"] if read_only else [])


COMMANDS = {
    "latest": latest,
    "list": list_,
    "show": show,
    "sources": sources,
    "settings": settings,
    "set": set_,
    "silence": silence,
    "unsilence": unsilence,
    "ack": ack,
    "audit": audit,
    "schema": schema,
    "mcp": mcp,
}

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
        "level": {"help": "info, needs-action or critical", "metavar": "LEVEL"},
        "before": {"help": "only notices older than this id (paging)", "metavar": "ID"},
        "limit": {"help": "at most this many"},
    },
    "show": {**_COMMON, "id": {"help": "a notice id, as list prints it"}},
    "sources": _COMMON,
    "settings": {**_COMMON, "source": {"help": "only this source"}},
    "set": {
        **_COMMON,
        "source": {"help": "the source to tune"},
        "name": {"help": "a declared knob, or a policy field (renotify_hours, ...)"},
        "value": {"help": "the new value (checked against the declaration)"},
        "by": {"help": "who is making the change", "required": True, "metavar": "WHO"},
        "reason": {"help": "why", "metavar": "TEXT"},
    },
    "silence": {
        **_COMMON,
        "source": {"help": "the source"},
        "match": {"help": "a check key or a glob (svc:*)"},
        "for_": {
            "flags": ["--for"],
            "dest": "for_",
            "help": "how long (4h, 2d)",
            "metavar": "DURATION",
        },
        "until": {"help": "until this ISO time", "metavar": "ISO"},
        "reason": {"help": "why", "required": True, "metavar": "TEXT"},
        "by": {"help": "who", "required": True, "metavar": "WHO"},
    },
    "unsilence": {
        **_COMMON,
        "source": {"help": "the source"},
        "id": {"help": "the silence id, as settings prints it"},
        "by": {"help": "who", "required": True, "metavar": "WHO"},
        "reason": {"help": "why", "metavar": "TEXT"},
    },
    "ack": {
        **_COMMON,
        "source": {"help": "the source"},
        "key": {"help": "a critical check's key, or all"},
        "by": {"help": "who", "required": True, "metavar": "WHO"},
        "reason": {"help": "why", "metavar": "TEXT"},
    },
    "audit": {
        **_COMMON,
        "source": {"help": "only this source"},
        "since": {"help": "a duration (2d, 6h) or an ISO time"},
        "limit": {"help": "at most this many"},
    },
    "mcp": {"read_only": {"help": "expose only the tools that read"}},
}


def main(argv=None) -> int:
    """Run the CLI; returns the exit code."""
    return cw.dispatch(COMMANDS, argv, config=_CONFIG, convention=cw.MODERN)


if __name__ == "__main__":
    raise SystemExit(main())
