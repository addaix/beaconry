"""The agent-facing read tools: plain functions returning JSON-ready data.

This module is the single source of truth for every surface: the CLI
(:mod:`beaconry.__main__`) and, next, the MCP server project these same functions.

Every tool takes ``on=HOST`` to read another machine's history instead: it runs
``ssh HOST beaconry <command> ... --json`` and returns the parsed reply. The remote
command is ``$BEACONRY_REMOTE_CMD`` if set (for a host where ``beaconry`` is not on a
non-interactive ``PATH``), else ``beaconry``.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess

from beaconry.history import History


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
            argv += [f"--{name.replace('_', '-')}", str(value)]
    remote_cmd = os.environ.get("BEACONRY_REMOTE_CMD", "beaconry")
    line = " ".join([remote_cmd, *(shlex.quote(a) for a in argv), "--json"])
    try:
        r = subprocess.run(
            ["ssh", *_SSH_OPTIONS, "--", host, line],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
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


def _summary(n) -> dict:
    return {
        "id": n.id,
        "source": n.source,
        "ts": n.ts,
        "kind": n.kind,
        "title": n.title,
        "priority": n.priority,
        "delivered": bool(n.delivery.get("ok")),
        "checks": len(n.checks),
    }


def latest(source: str | None = None, *, kind: str | None = None, on: str | None = None):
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
    limit: int = 50,
    on: str | None = None,
) -> list:
    """Notices newest first, one summary each (id, source, ts, kind, title, delivered).

    ``since`` is a duration (``2d``, ``6h``) or an ISO time; ``q`` is text to find in
    titles, bodies and checks. Use :func:`show` with an id for the full record.
    """
    if on:
        return _remote(on, "list", source, since=since, kind=kind, q=q, limit=limit)
    hits = History().search(source, since=since, kind=kind, q=q, limit=limit)
    return [_summary(n) for n in hits]


def show(id: str, *, on: str | None = None) -> dict:
    """The full notice with this ``id`` (as :func:`list_notices` gives it)."""
    if on:
        return _remote(on, "show", id)
    try:
        return History().get(id).to_dict()
    except KeyError:
        raise KeyError(f"no notice {id!r}") from None


def sources(*, on: str | None = None) -> list:
    """The sources that have notices."""
    if on:
        return _remote(on, "sources")
    return History().sources()


_dispatch_funcs = [latest, list_notices, show, sources]
