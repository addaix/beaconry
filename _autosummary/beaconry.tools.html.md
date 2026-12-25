# beaconry.tools

The agent-facing tools: plain functions taking and returning JSON-ready data.

This module is the single source of truth for every surface: the CLI
(`beaconry.__main__`) and the MCP server ([`beaconry.mcp`](beaconry.mcp.html.md#module-beaconry.mcp)) project these same
functions. [`READ_TOOLS`](#beaconry.tools.READ_TOOLS) read the notice history and the settings;
`WRITE_TOOLS` change how a source alerts (a knob, a silence, an acknowledgement),
each change validated and audited. Nothing here deletes a source or edits the history.

Every tool takes `on=HOST` to act on another machine instead: it runs
`ssh HOST beaconry <command> ... --json` and returns the parsed reply. The remote
command is `$BEACONRY_REMOTE_CMD` if set (for a host where `beaconry` is not on a
non-interactive `PATH`), else `beaconry`.

### Module Attributes

| [`READ_TOOLS`](#beaconry.tools.READ_TOOLS)   | The tools that only read, and those that change how a source alerts.   |
|---------------------------------------------------------------|------------------------------------------------------------------------|

### Functions

| [`ack`](#beaconry.tools.ack)(source, key, \*, by[, reason, on])        | Acknowledge a critical check of `source` (`key`, or `all`): it stops repeating on every run and falls back to slow reminders until it clears.   |
|------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------|
| [`audit`](#beaconry.tools.audit)([source, since, limit, on])             | Settings changes newest first: ts, source, what, name, old, new, by, reason.                                                                    |
| [`check_host`](#beaconry.tools.check_host)(host)                              | `host` if it is a plain ssh destination, else `ValueError` (no `-option`).                                                                      |
| [`latest`](#beaconry.tools.latest)([source, kind, on])                    | The newest notice (of `source`, of `kind`) in full: its checks and evidence.                                                                    |
| [`list_notices`](#beaconry.tools.list_notices)([source, since, kind, q, ...])   | Notices newest first, one summary each (id, source, ts, kind, level, title, delivered).                                                         |
| [`set_knob`](#beaconry.tools.set_knob)(source, name, value, \*, by[, ...])  | Set a declared knob or policy field of `source`; returns the audit record.                                                                      |
| [`settings`](#beaconry.tools.settings)([source, on])                        | How a source alerts: its declared knobs, its policy and its active silences.                                                                    |
| [`show`](#beaconry.tools.show)(id, \*[, on])                            | The full notice with this `id` (as [`list_notices()`](#beaconry.tools.list_notices) gives it).                                   |
| [`silence`](#beaconry.tools.silence)(source, match, \*[, for_, until, on]) | Silence the failing checks of `source` that `match` covers, for a while.                                                                        |
| [`sources`](#beaconry.tools.sources)(\*[, on])                             | The sources that have notices.                                                                                                                  |
| [`unsilence`](#beaconry.tools.unsilence)(source, id, \*, by[, reason, on])   | End the silence `id` of `source` now; returns it, marked ended.                                                                                 |

### Exceptions

| [`RemoteError`](#beaconry.tools.RemoteError)   | Reading another host's history failed (ssh, the remote command, or its reply).   |
|----------------------------------------------------------------|----------------------------------------------------------------------------------|

### beaconry.tools.READ_TOOLS *= [<function latest>, <function list_notices>, <function show>, <function sources>, <function settings>, <function audit>]*

The tools that only read, and those that change how a source alerts.

### *exception* beaconry.tools.RemoteError

Bases: [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

Reading another host’s history failed (ssh, the remote command, or its reply).

### beaconry.tools.ack(source, key, `*`, by, reason=None, on=None)

Acknowledge a critical check of `source` (`key`, or `all`): it stops
repeating on every run and falls back to slow reminders until it clears. If it
turns critical again later, it repeats again. Refused when it would cover nothing: the
check was not critical at the source’s last run.

`all` covers the critical checks whose alert was delivered. One whose push got no
answer is not covered: acknowledge it by its key. `all` is refused when no check was
critical at the last run, or when every critical check not yet acknowledged is such a
one. Returns the acknowledgement; after `all`, `uncovered` lists the critical
checks that still repeat, if any. `key` is one key: acknowledge several one by one.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.tools.audit(source=None, `*`, since=None, limit=50, on=None)

Settings changes newest first: ts, source, what, name, old, new, by, reason.

`since` is a duration (`2d`, `6h`) or an ISO time.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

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

### beaconry.tools.latest(source=None, `*`, kind=None, on=None)

The newest notice (of `source`, of `kind`) in full: its checks and evidence.

One call answers “what did the <source> monitor last say, and why”: the notice’s
title and body, each check that fired (value, detail, remedy), the evidence
gathered when it was sent, and whether it was delivered. `None` if there is none.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### beaconry.tools.list_notices(source=None, `*`, since=None, kind=None, q=None, level=None, before=None, limit=50, on=None)

Notices newest first, one summary each (id, source, ts, kind, level, title,
delivered).

`since` is a duration (`2d`, `6h`) or an ISO time; `q` is text to find in
titles, bodies and checks; `level` is `info`, `needs-action` or `critical`
(the highest level among a notice’s checks). `before` is a notice id: only older
notices, so the last id of a page fetches the next. Use [`show()`](#beaconry.tools.show) with an id
for the full record.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.tools.set_knob(source, name, value, `*`, by, reason=None, on=None)

Set a declared knob or policy field of `source`; returns the audit record.

`name` is a knob the source’s monitor declared, or a policy field
(`renotify_hours`, `renotify_max_hours`, `recover_ticks`, `retry_minutes`,
`group_minutes`). `value` is checked against its type and range, and anything
else is refused. `by` names who is changing it, `reason` why. Undo by setting
the old value back (the record holds it).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.tools.settings(source=None, `*`, on=None)

How a source alerts: its declared knobs, its policy and its active silences.

For each knob and policy field: the current `value`, the `default`, whether it
is `overridden`, and its declaration (type, min, max, help, unit). Without
`source`, one such view per source that has notices or settings.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)] | [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]]

### beaconry.tools.show(id, `*`, on=None)

The full notice with this `id` (as [`list_notices()`](#beaconry.tools.list_notices) gives it).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.tools.silence(source, match, `*`, for_=None, until=None, reason, by, on=None)

Silence the failing checks of `source` that `match` covers, for a while.

`match` is a check key or a glob (`svc:*`). Give exactly one of `for_` (a
duration: `4h`, `2d`; at most 30 days) or `until` (an ISO time). A silenced
check is not pushed, and is listed under `silenced` in the notices recorded
meanwhile; when the silence ends and it still fails, it is pushed again. Returns
the silence (its `id` is what [`unsilence()`](#beaconry.tools.unsilence) takes).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.tools.sources(`*`, on=None)

The sources that have notices.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.tools.unsilence(source, id, `*`, by, reason=None, on=None)

End the silence `id` of `source` now; returns it, marked ended.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]
