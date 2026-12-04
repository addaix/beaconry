# beaconry.tools

The agent-facing read tools: plain functions returning JSON-ready data.

This module is the single source of truth for every surface: the CLI
(`beaconry.__main__`) and, next, the MCP server project these same functions.

Every tool takes `on=HOST` to read another machine’s history instead: it runs
`ssh HOST beaconry <command> ... --json` and returns the parsed reply. The remote
command is `$BEACONRY_REMOTE_CMD` if set (for a host where `beaconry` is not on a
non-interactive `PATH`), else `beaconry`.

### Functions

| [`check_host`](#beaconry.tools.check_host)(host)                                  | `host` if it is a plain ssh destination, else `ValueError` (no `-option`).                                    |
|----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------|
| [`latest`](#beaconry.tools.latest)([source, kind, on])                        | The newest notice (of `source`, of `kind`) in full: its checks and evidence.                                  |
| [`list_notices`](#beaconry.tools.list_notices)([source, since, kind, q, limit, on]) | Notices newest first, one summary each (id, source, ts, kind, title, delivered).                              |
| [`show`](#beaconry.tools.show)(id, \*[, on])                                | The full notice with this `id` (as [`list_notices()`](#beaconry.tools.list_notices) gives it). |
| [`sources`](#beaconry.tools.sources)(\*[, on])                                 | The sources that have notices.                                                                                |

### Exceptions

| [`RemoteError`](#beaconry.tools.RemoteError)   | Reading another host's history failed (ssh, the remote command, or its reply).   |
|----------------------------------------------------------------|----------------------------------------------------------------------------------|

### *exception* beaconry.tools.RemoteError

Bases: [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

Reading another host’s history failed (ssh, the remote command, or its reply).

### beaconry.tools.check_host(host)

`host` if it is a plain ssh destination, else `ValueError` (no `-option`).

```pycon
>>> check_host("user@box.example")
'user@box.example'
>>> check_host("-oProxyCommand=x")
Traceback (most recent call last):
  ...
ValueError: invalid host '-oProxyCommand=x'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### beaconry.tools.latest(source=None, , kind=None, on=None)

The newest notice (of `source`, of `kind`) in full: its checks and evidence.

One call answers “what did the <source> monitor last say, and why”: the notice’s
title and body, each check that fired (value, detail, remedy), the evidence
gathered when it was sent, and whether it was delivered. `None` if there is none.

### beaconry.tools.list_notices(source=None, , since=None, kind=None, q=None, limit=50, on=None)

Notices newest first, one summary each (id, source, ts, kind, title, delivered).

`since` is a duration (`2d`, `6h`) or an ISO time; `q` is text to find in
titles, bodies and checks. Use [`show()`](#beaconry.tools.show) with an id for the full record.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)

### beaconry.tools.show(id, , on=None)

The full notice with this `id` (as [`list_notices()`](#beaconry.tools.list_notices) gives it).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### beaconry.tools.sources(, on=None)

The sources that have notices.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)
