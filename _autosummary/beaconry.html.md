# beaconry

beaconry: monitoring notifications that remember what they said, and why.

A monitor runs its checks and hands them to [`tick()`](#beaconry.tick). beaconry decides whether that
is news by one policy over three levels (info never pushes; needs-action pushes once,
grouped, with slow reminders and a resolved notice; critical repeats on every run until
it clears or is acknowledged), with hysteresis, a flap guard and retry backoff. It
gathers evidence, scrubs secrets, sends the notice, and records it, with its delivery
outcome, in a history an agent can read in one call (`beaconry latest <source> --json`).

How a source alerts is data ([`beaconry.settings`](beaconry.settings.html.md#module-beaconry.settings)): a monitor declares its knobs
([`declare()`](#beaconry.declare), [`knob()`](#beaconry.knob)), and an agent tunes them ([`set_knob()`](#beaconry.set_knob)), silences a
check for a while ([`silence()`](#beaconry.silence)), acknowledges a critical one ([`ack()`](#beaconry.ack)), and
reads who changed what ([`audit()`](#beaconry.audit)).

```pycon
>>> from beaconry import Check, tick
>>> sent = []
>>> n = tick(
...     [Check("disk", "Disk /", "crit", "95% used", remedy="free some space")],
...     source="box", history={}, state_store={},
...     send=lambda notice: (sent.append(notice.title) or True, ""),
... )
>>> n.title, n.delivery["ok"], sent
('box CRITICAL: Disk /', True, ['box CRITICAL: Disk /'])
```

### Functions

| [`ack`](#beaconry.ack)(source, keys, \*, by[, reason, store, now])    | Acknowledge critical checks of `source`: they stop repeating on every run.                                                                         |
|-----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------|
| [`adopt_state`](#beaconry.adopt_state)(raw, \*, source[, state_store, ...])   | Import a monitor's existing alert state (JSON or legacy one-line text) for `source`.                                                               |
| [`alert_part`](#beaconry.alert_part)(c)                                      | The dedupe identity of a failing check: a change in it is news, nothing else is.                                                                   |
| [`audit`](#beaconry.audit)([source, since, limit, store])               | Settings changes, newest first: ts, source, what, name, old, new, by, reason.                                                                      |
| [`beaconry_home`](#beaconry.beaconry_home)()                                    | The data root: `$BEACONRY_HOME`, else `~/.local/share/beaconry`.                                                                                   |
| [`correspond_sender`](#beaconry.correspond_sender)([ref])                           | A sender that delivers through `correspond.send(ref, ...)`.                                                                                        |
| [`declare`](#beaconry.declare)(source, knobs, \*[, store])                | Declare what may be tuned for `source`; returns the normalised declaration.                                                                        |
| [`default_level`](#beaconry.default_level)(c)                                   | The level of a check: its own `level` if set, else crit is critical, warn is needs-action (and ok is info).                                        |
| [`evaluate`](#beaconry.evaluate)(checks[, state, policy, source, ...])     | Decide what to notify about `checks`, given the last `state`, at time `now`.                                                                       |
| [`gather_default`](#beaconry.gather_default)(checks, \*[, lines, since])         | `{"journal": {unit: text}}` for the units the `checks` name, or `{}`.                                                                              |
| [`journal`](#beaconry.journal)(unit, \*[, lines, since, timeout])         | The last `lines` journal lines of `unit` since `since`, or `None` off systemd.                                                                     |
| [`json_store`](#beaconry.json_store)(rootdir, \*[, atomic, ...])             | A `MutableMapping` of JSON-serialisable values stored as `<key>.json` files.                                                                       |
| [`knob`](#beaconry.knob)(source, name, \*[, store])                    | The current value of a declared knob (or policy field) of `source`: its default, with a warning, when the stored settings cannot be read.          |
| [`knobs`](#beaconry.knobs)(source, \*[, store])                         | The current value of every declared knob of `source` (override or default; the defaults, with a warning, when the stored settings cannot be read). |
| [`notice_level`](#beaconry.notice_level)(notice)                               | The level of a notice: the highest [`default_level()`](#beaconry.default_level) among its checks.                              |
| [`notify`](#beaconry.notify)(notice, \*[, send, history, scrub, ...])    | Scrub, send and record one notice; return it with its `id` and `delivery`.                                                                         |
| [`default_sender`](#beaconry.default_sender)(\*[, reveal])                       | The sender used when `send=` is not given: [`notices_sender()`](#beaconry.notices_sender).                                      |
| [`notices_sender`](#beaconry.notices_sender)(\*[, notifier, settings, ...])      | A sender that delivers through the `notices` facade.                                                                                               |
| [`parse_state`](#beaconry.parse_state)(raw)                                   | An alert state as a dict, from `None`, a dict, JSON text, or the legacy line.                                                                      |
| [`resolve_policy`](#beaconry.resolve_policy)([policy, source, base])             | The [`Policy`](#beaconry.Policy) for `source`, from a policy, settings data, or nothing.                                |
| [`scrub`](#beaconry.scrub)(obj, \*[, secrets])                          | A copy of `obj` (str, mapping, list/tuple, or scalar) with secrets redacted.                                                                       |
| [`send_test`](#beaconry.send_test)(source, \*[, history, send, scrub, ...]) | Send and record a "monitoring is live" test notice for `source`.                                                                                   |
| [`set_knob`](#beaconry.set_knob)(source, name, value, \*, by[, ...])       | Set a declared knob (or a policy field) of `source`; returns the audit record.                                                                     |
| [`signature`](#beaconry.signature)(parts)                                   | A short hash naming the SET of `parts` (order-independent).                                                                                        |
| [`silence`](#beaconry.silence)(source, match, \*[, until, for_, ...])     | Silence the failing checks of `source` that `match` covers; returns its id.                                                                        |
| [`silences`](#beaconry.silences)(source, \*[, active_only, store, now])    | The silences of `source` (each with `active`), oldest first, as they are stored: `view()` and `as_shown()` name checks as the notices do.          |
| [`source_policy`](#beaconry.source_policy)(source, \*[, store])                 | The [`Policy`](beaconry.model.html.md#beaconry.model.Policy) of `source`: code defaults < stored settings.                    |
| [`tick`](#beaconry.tick)(checks, \*, source[, history, ...])           | Evaluate `checks` for `source`; send, record and return the notice due, if any.                                                                    |
| [`unsilence`](#beaconry.unsilence)(source, id, \*, by[, reason, ...])       | End silence `id` of `source` now; returns it.                                                                                                      |

### Classes

| [`Check`](#beaconry.Check)(key, label[, status, value, detail, ...])   | One measurement of one thing, and whether it is ok, a warning, or critical.                                              |
|----------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------|
| [`Decision`](#beaconry.Decision)(notice, on_sent, on_failed)              | What [`evaluate()`](#beaconry.evaluate) decided: the notice due (or `None`) and the next state. |
| [`History`](#beaconry.History)([store])                                  | Notices, newest first, in a `MutableMapping` (default: JSON files on disk).                                              |
| [`Notice`](#beaconry.Notice)([source, ts, kind, title, body, ...])      | One notification: what was said, why, with what evidence, and whether it arrived.                                        |
| [`Policy`](#beaconry.Policy)([renotify_hours, renotify_max_hours, ...]) | How alerts are repeated, held and retried.                                                                               |

### *class* beaconry.Check(key, label, status='ok', value='', detail='', remedy='', cause='', volatile=False, evidence_units=(), level='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One measurement of one thing, and whether it is ok, a warning, or critical.

`value` is the short current reading, `detail` a one-line explanation, and
`remedy` a ready-to-act instruction (often a prompt for an agent), set when not ok.

Two fields steer deduplication (see `beaconry.evaluate.alert_part()`):
`cause` names what is wrong with no measurement in it, and `volatile` marks a
measurement that drifts while the problem stays the same. `evidence_units` names
the system units whose recent journal is worth gathering when this check alerts.
`level` (one of `LEVELS`, or empty for the default) overrides how much the
check matters when it fails; see [`default_level()`](#beaconry.default_level).

#### *classmethod* from_mapping(obj)

A [`Check`](#beaconry.Check) from a dict, another check-like object, or a [`Check`](#beaconry.Check).

Unknown keys are ignored, so a richer record from another monitor is accepted.

* **Return type:**
  [`Check`](beaconry.model.html.md#beaconry.model.Check)

#### to_dict()

The check as a JSON-ready dict.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* beaconry.Decision(notice, on_sent, on_failed)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What [`evaluate()`](#beaconry.evaluate) decided: the notice due (or `None`) and the next state.

Persist `on_sent` when the notice was delivered or none was due, `on_failed`
when delivering it failed (it records the attempt, for the retry backoff).

### *class* beaconry.History(store=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Notices, newest first, in a `MutableMapping` (default: JSON files on disk).

#### add(notice)

Record `notice` (a [`Notice`](#beaconry.Notice) or dict); return its new id.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### get(id)

The notice with this `id`; `KeyError` if there is none (or it is malformed).

* **Return type:**
  [`Notice`](beaconry.model.html.md#beaconry.model.Notice)

#### latest(source=None, `*`, kind=None)

The newest notice (of `source`, of `kind`), or `None`.

* **Return type:**
  [`Notice`](beaconry.model.html.md#beaconry.model.Notice) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### search(source=None, `*`, since=None, kind=None, q=None, level=None, before=None, limit=50)

Notices newest first, filtered by source, start time, kind, level and text.

`since` is a duration (`"2d"`), an ISO time or a datetime; `q` matches
(case-insensitively) the title, the body, and the checks’ labels, values and
details; `level` is the notice’s level ([`notice_level()`](beaconry.model.html.md#beaconry.model.notice_level)).
`before` is a notice id: only older notices are returned, so the last id of
one page is the cursor of the next.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Notice`](beaconry.model.html.md#beaconry.model.Notice)]

#### sources()

The sources that have notices.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### *class* beaconry.Notice(source='', ts='', kind='alert', title='', body='', priority='default', tags=(), checks=list(), silenced=list(), evidence=dict(), delivery=dict(), id='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One notification: what was said, why, with what evidence, and whether it arrived.

`kind` is one of `NOTICE_KINDS`. `checks` are the check dicts the notice is
about, `silenced` the failing checks a silence kept out of it (each with the
`silence` id that matched), `evidence` what was gathered when it was sent
(already scrubbed of secrets), and `delivery` the outcome:
`{"ok": bool, "channel": str, "error": str}`.
`id` is assigned when the notice is recorded in a [`History`](beaconry.history.html.md#beaconry.history.History).

#### *classmethod* from_mapping(obj)

A [`Notice`](#beaconry.Notice) from a dict (unknown keys ignored) or a [`Notice`](#beaconry.Notice).

* **Return type:**
  [`Notice`](beaconry.model.html.md#beaconry.model.Notice)

#### to_dict()

The notice as a JSON-ready dict.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* beaconry.Policy(renotify_hours=6, renotify_max_hours=24, recover_ticks=3, retry_minutes=30, group_minutes=60)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

How alerts are repeated, held and retried.

- `renotify_hours`: an unchanged alert is re-sent as a reminder after this long,
  then after twice that, and so on, capped at `renotify_max_hours`.
- `recover_ticks`: an alerted check must stay ok for this many consecutive
  evaluations before it counts as resolved (hysteresis against flapping).
- `retry_minutes`: a notice whose delivery failed is retried at most this often
  while it stays the same.
- `group_minutes`: news with no crit in it waits until the last push is at least
  this old, so warnings arriving one by one go out together (0: no grouping).

#### *classmethod* from_mapping(mapping, `*`, base=None)

`base` (default: the defaults) with the policy fields `mapping` names.

* **Return type:**
  [`Policy`](beaconry.model.html.md#beaconry.model.Policy)

### beaconry.ack(source, keys, `*`, by, reason=None, store=None, now=None)

Acknowledge critical checks of `source`: they stop repeating on every run.

`keys` is a check key, a list of them, or `"all"` (alone, or beside named keys). An
acknowledgement covers the checks recorded as critical by the last run that did not read
it yet, the one under way when it is made included (`"all"`: those
whose alert was delivered; one whose push got no answer is covered by its key), while
each stays critical: it then falls back to reminders, and if it turns critical again
later it repeats again. Returns the acknowledgement (recorded in the audit).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.adopt_state(raw, `*`, source, state_store=None, replace=False)

Import a monitor’s existing alert state (JSON or legacy one-line text) for `source`.

For a monitor moving onto beaconry: the state it kept (`raw`: file text, bytes or a
dict) becomes the state [`tick()`](#beaconry.tick) starts from, so the move does not re-send the
alert that is already out. Does nothing when `source` already has a state, unless
`replace`. Returns the state now held.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.alert_part(c)

The dedupe identity of a failing check: a change in it is news, nothing else is.

`cause` when the check names one; `key:status` for a volatile measurement;
otherwise the rendered `label: value` with any elapsed time masked, so
“1/5 broken” -> “5/5 broken” is news but “unshipped for 10h59m” -> “for 11h09m”
is not.

```pycon
>>> alert_part(Check("m", "Prod", "crit", "main unshipped for 10h59m"))
'Prod: main unshipped for <t>'
>>> alert_part(Check("c", "Connectors", "crit", "1/5 broken"))
'Connectors: 1/5 broken'
>>> alert_part(Check("m", "Prod", "crit", "for 3h", cause="since deploy abc"))
'm:crit:since deploy abc'
>>> alert_part(Check("disk", "Disk /", "warn", "85% used", volatile=True))
'disk:warn'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### beaconry.audit(source=None, `*`, since=None, limit=50, store=None)

Settings changes, newest first: ts, source, what, name, old, new, by, reason. They
name checks as the notices do.

`since` is a duration (`"2d"`) or an ISO time.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.beaconry_home()

The data root: `$BEACONRY_HOME`, else `~/.local/share/beaconry`.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### beaconry.correspond_sender(ref='ntfy:')

A sender that delivers through `correspond.send(ref, ...)`.

`ref` is a correspond conversation reference (`"ntfy:"` for its configured
topic, an Apprise URL reference, …). correspond is imported on first send.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Notice`](beaconry.model.html.md#beaconry.model.Notice)], [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`bool`](https://docs.python.org/3/builtins/functions.html#bool), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### beaconry.declare(source, knobs, `*`, store=None)

Declare what may be tuned for `source`; returns the normalised declaration.

`knobs` maps each name to `{"default": v, "type": "int|float|str|bool", "min": ?,
"max": ?, "help": "...", "unit": ?}`. The declaration is stored (only when it
changed), so another process (the CLI, an MCP server) can list and validate against
it. It replaces the previous declaration: a knob no longer declared keeps its stored
value, unused, until it is declared again. A monitor calls this on every run.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.default_level(c)

The level of a check: its own `level` if set, else crit is critical, warn is
needs-action (and ok is info).

```pycon
>>> default_level(Check("svc", "caddy", "crit", "inactive"))
'critical'
>>> default_level(Check("disk", "Disk /", "warn", "81% used"))
'needs-action'
>>> default_level(Check("procs", "procs", "warn", "2 GB", level="info"))
'info'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### beaconry.default_sender(`*`, reveal=None)

The sender used when `send=` is not given: [`notices_sender()`](#beaconry.notices_sender).

The settings are decided here, once: the notices settings file when it exists
(`$NOTICES_HOME/config.toml`), else notices’ default `ntfy` channel. Either way
`$NTFY_TOPIC` is the ntfy topic where a channel names none (notices’ own default), and
`$NTFY_URL` (your own ntfy server) is the server where a ntfy channel names none, marked
private so it shows the full text (not when it names the public `https://ntfy.sh`).
A settings file that cannot be loaded makes every send fail, saying why.

`reveal` is whether a *public* relay shows the title and text. Without a settings file
it defaults to on when `$NTFY_TOPIC` is set, as the plain ntfy POST always did. With a
file it defaults to off: the file’s channels may send to topics the env var never named.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Notice`](beaconry.model.html.md#beaconry.model.Notice)], [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`bool`](https://docs.python.org/3/builtins/functions.html#bool), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### beaconry.evaluate(checks, state=None, `*`, now, policy=None, source='', label=None, silences=(), acks=(), level=None)

Decide what to notify about `checks`, given the last `state`, at time `now`.

`checks` are [`Check`](beaconry.model.html.md#beaconry.model.Check) objects or check dicts; `state` is
what the previous decision said to persist (or `None`, or a legacy one-line
state); `policy` a [`Policy`](beaconry.model.html.md#beaconry.model.Policy) or settings data (see
[`resolve_policy()`](beaconry.model.html.md#beaconry.model.resolve_policy)); `label` names the source in titles
(default: `source`). `silences` and `acks` are the source’s silence and
acknowledgement records ([`beaconry.settings.silence()`](beaconry.settings.html.md#beaconry.settings.silence),
[`beaconry.settings.ack()`](beaconry.settings.html.md#beaconry.settings.ack)); `acks=None` when they could not be read. `level`
maps a failing check to `info`, `needs-action` or `critical` (default:
[`default_level()`](beaconry.model.html.md#beaconry.model.default_level)).

```pycon
>>> T = 1_800_000_000
>>> d = evaluate([Check("disk", "Disk /", "warn", "85% used")], None, now=T, source="box")
>>> d.notice.title, d.notice.kind, d.on_sent["alerted"]
('box: 1 issue(s)', 'alert', {'disk': 'needs-action'})
>>> evaluate([Check("disk", "Disk /", "warn", "86% used")], d.on_sent, now=T + 600).notice
>>> d = evaluate([Check("svc", "caddy", "crit", "inactive")], None, now=T, source="box")
>>> d.notice.title, d.notice.priority
('box CRITICAL: caddy', 'urgent')
```

* **Return type:**
  [`Decision`](#beaconry.Decision)

### beaconry.gather_default(checks, `*`, lines=50, since='30 min ago')

`{"journal": {unit: text}}` for the units the `checks` name, or `{}`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.journal(unit, `*`, lines=50, since='30 min ago', timeout=15)

The last `lines` journal lines of `unit` since `since`, or `None` off systemd.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### beaconry.json_store(rootdir, `*`, atomic=True, in_place_if_full=False)

A `MutableMapping` of JSON-serialisable values stored as `<key>.json` files.

Keys may contain `/` (subfolders are created on write). Files that are not
`.json` are ignored. A value is written beside its file, then renamed over it, so a
reader sees the old value or the new, never half of one. Only a file of another user or
group, one in a folder the writer may not write in, one that is a mount point where the
writer runs, and one that is no regular file are written in place. A file that is there
and cannot be read or written is an `OSError`, not a missing key.

The file that replaces another keeps its mode, not its access control list, and the
hard links to the old one keep the old value. So does a container into which the file
alone is mounted: mount the folder.

`in_place_if_full=True` writes over the old value when there is no room for a second
copy: a write on a full disk can then still succeed. `atomic=False` writes every file
in place. A write in place that finds no room to grow leaves the old value, or no file
where there was none. One that is killed half way can leave a mixture; so can one on a
file system that needs new room to write over what is there.

* **Return type:**
  [`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.knob(source, name, `*`, store=None)

The current value of a declared knob (or policy field) of `source`: its default,
with a warning, when the stored settings cannot be read.

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

### beaconry.knobs(source, `*`, store=None)

The current value of every declared knob of `source` (override or default; the
defaults, with a warning, when the stored settings cannot be read).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.notice_level(notice)

The level of a notice: the highest [`default_level()`](#beaconry.default_level) among its checks.

A notice about cleared checks only (`resolved`, `recovered`) is `info`.

```pycon
>>> notice_level({"checks": [{"key": "a", "label": "A", "status": "warn"},
...                          {"key": "b", "label": "B", "status": "crit"}]})
'critical'
>>> notice_level({"checks": []})
'info'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### beaconry.notices_sender(`*`, notifier=None, settings=None, reveal=False, id_prefix='beaconry', thread=False)

A sender that delivers through the `notices` facade.

`notifier` is a ready `notices.Notifier`; by default one is made on first send
from `settings` (a path or mapping, see `notices.config`; default: the notices
settings file, else the `ntfy` channel with `$NTFY_TOPIC`). The channels are the
ones the notices routes pick for the notice’s kind and source.

`reveal` is whether a *public* relay (ntfy.sh) may show the title and text. It is
off: a public relay then gets only a generic line, while private channels (Slack,
Apple Reminders, macOS, a self-hosted ntfy with `exposure = "private"`) get the full
notice.

`thread=True` makes one source’s alert one notice for its whole life: a reminder
*updates* the push already on the phone (so does `resolved`, one issue fixed while
others still fail), and a `recovered` notice *withdraws* it. Where nothing could be
withdrawn (no push was sent, or a channel cannot retract) the recovery is pushed as a
new notice, and a withdrawal that fails, or an update that reached no channel, is a
failed delivery, so beaconry tries again ([`tick()`](#beaconry.tick): the same message at
most every `retry_minutes`).
A `test` notice is never threaded, so it cannot overwrite a live alert. Limit: the
notices routes judge a known id at its first send, so a time-of-day route is decided
once per source until notices prunes the record. The id is then `<prefix>/thread/<source>`,
so two sources never share one, and the default notifier keeps its ledger in the
shared notices ledger, since a withdrawal in a later run must find the push an
earlier run sent (one record per source, reused, and pruned by notices). It is off by
default: it changes what is seen on the phone.

Without it, each beaconry notice is a new notices id (`notices_id()`), so a reminder arrives
as a new push. beaconry’s history is the record, so the
default notifier keeps its ledger in memory: one file per beaconry notice in the
shared notices ledger would never be pruned (beaconry never retracts). A copy the
facade holds (a test run) is not a delivery; when some channels fail and others
deliver, the failures are written to stderr. `send.secrets()` returns the resolved
topics and tokens, so the scrubber keeps them out of what is sent and recorded.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Notice`](beaconry.model.html.md#beaconry.model.Notice)], [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`bool`](https://docs.python.org/3/builtins/functions.html#bool), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### beaconry.notify(notice, `*`, send=None, history=None, scrub=None, secrets=())

Scrub, send and record one notice; return it with its `id` and `delivery`.

The building block for an alerter that decides for itself when to speak (one that
does not go through [`tick()`](#beaconry.tick)). The notice is recorded whether or not delivery
worked; a failure to record is reported on stderr, never raised, since the notice
may already have been delivered.

* **Return type:**
  [`Notice`](beaconry.model.html.md#beaconry.model.Notice)

### beaconry.parse_state(raw)

An alert state as a dict, from `None`, a dict, JSON text, or the legacy line.

```pycon
>>> parse_state(None)
{}
>>> parse_state('{"sig": "abc", "ts": 5}')
{'sig': 'abc', 'ts': 5}
>>> parse_state("abc 5")
{'sig': 'abc', 'ts': 5, 'legacy': True}
>>> parse_state("garbage")
{}
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.resolve_policy(policy=None, source='', `*`, base=None)

The [`Policy`](#beaconry.Policy) for `source`, from a policy, settings data, or nothing.

`policy` may be `None` (`base`), a [`Policy`](#beaconry.Policy) (used as is), or settings
data: a mapping of policy fields, optionally with per-source overrides under
`"sources"`, applied over `base`. `base` defaults to `Policy()`;
[`tick()`](beaconry.monitor.html.md#beaconry.monitor.tick) passes the source’s stored settings, so the order is
code defaults < stored settings < the `policy` argument.

```pycon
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
```

* **Return type:**
  [`Policy`](beaconry.model.html.md#beaconry.model.Policy)

### beaconry.scrub(obj, `*`, secrets=())

A copy of `obj` (str, mapping, list/tuple, or scalar) with secrets redacted.

A mapping value whose key sounds secret (`password`, `api_key`, `NTFY_TOPIC`)
is redacted whole. A key is scrubbed as text: two that then read the same are numbered,
so no value is lost. Other scalars are returned as they are.

```pycon
>>> scrub({"env": {"API_KEY": 12345}, "n": 3, "lines": ("ok", "Bearer abcdefghij")})
{'env': {'API_KEY': '[REDACTED]'}, 'n': 3, 'lines': ['ok', 'Bearer [REDACTED]']}
>>> scrub({"q-red": 1, "q-blue": 2, "ok": 3}, secrets=["red", "blue", "ok"])
{'q-[REDACTED]': 1, 'q-[REDACTED] (2)': 2, 'ok': 3}
```

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

### beaconry.send_test(source, `*`, history=None, send=None, scrub=None, now=None, secrets=(), label=None)

Send and record a “monitoring is live” test notice for `source`.

* **Return type:**
  [`Notice`](beaconry.model.html.md#beaconry.model.Notice)

### beaconry.set_knob(source, name, value, `*`, by, reason=None, store=None, now=None)

Set a declared knob (or a policy field) of `source`; returns the audit record.

`value` is validated against the declaration (type, `min`, `max`); text is
converted (`"12"` for an int, `"yes"` for a bool). An undeclared name is refused.
Setting a knob to its default removes the override. `by` says who made the
change, `reason` why; both go to the audit.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.signature(parts)

A short hash naming the SET of `parts` (order-independent).

```pycon
>>> signature(["b", "a"]) == signature(["a", "b"])
True
>>> len(signature(["a"]))
16
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### beaconry.silence(source, match, `*`, until=None, for_=None, reason, by, store=None, now=None, max_seconds=2592000)

Silence the failing checks of `source` that `match` covers; returns its id.

`match` is a check key or an `fnmatch` glob (`"svc:*"`). Give exactly one end:
`for_` (a duration: `"4h"`, `"2d"`) or `until` (an ISO time), at most
`max_seconds` ahead. While active, a matching failing check is left out of what
is sent and out of the alert’s signature (so adding the silence sends nothing, and
its expiry while the check still fails is news); recorded notices list it under
`silenced`.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### beaconry.silences(source, `*`, active_only=True, store=None, now=None)

The silences of `source` (each with `active`), oldest first, as they are stored:
`view()` and `as_shown()` name checks as the notices do.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.source_policy(source, `*`, store=None)

The [`Policy`](beaconry.model.html.md#beaconry.model.Policy) of `source`: code defaults < stored settings.

* **Return type:**
  [`Policy`](beaconry.model.html.md#beaconry.model.Policy)

### beaconry.tick(checks, `*`, source, history=None, state_store=None, send=None, gather=None, scrub=None, policy=None, settings_store=None, now=None, secrets=(), label=None, level=None)

Evaluate `checks` for `source`; send, record and return the notice due, if any.

`checks` are [`Check`](beaconry.model.html.md#beaconry.model.Check) objects or check dicts. `secrets`
are literal values to scrub from the notice (the sender’s own, such as the ntfy
topic, are added). `label` names the source in titles (default: `source`).
`level` maps a failing check to info, needs-action or critical (default:
[`default_level()`](beaconry.model.html.md#beaconry.model.default_level): crit is critical, warn needs-action, unless
the check sets its own `level`).

The policy is the code defaults, then the source’s stored settings
([`beaconry.settings`](beaconry.settings.html.md#module-beaconry.settings)), then `policy` (a [`Policy`](beaconry.model.html.md#beaconry.model.Policy)
replaces both; settings data overrides only the fields it names). The source’s
active silences keep matching failing checks out of what is sent.

* **Return type:**
  [`Notice`](beaconry.model.html.md#beaconry.model.Notice) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### beaconry.unsilence(source, id, `*`, by, reason=None, store=None, now=None)

End silence `id` of `source` now; returns it. It stays listed, as ended.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### Modules

| [`channels`](beaconry.channels.html.md#module-beaconry.channels)   | Delivery channels: callables that take a [`Notice`](beaconry.model.html.md#beaconry.model.Notice) and send it.   |
|--------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------|
| [`evidence`](beaconry.evidence.html.md#module-beaconry.evidence)   | Evidence gathered when a notice is due: what an agent will want to read about it.                                                     |
| [`history`](beaconry.history.html.md#module-beaconry.history)     | The history of every notice: what was sent, when, why, with what evidence.                                                            |
| [`mcp`](beaconry.mcp.html.md#module-beaconry.mcp)             | MCP over stdio: the same tools as the CLI, for Claude Desktop and other MCP clients.                                                  |
| [`model`](beaconry.model.html.md#module-beaconry.model)         | The data beaconry speaks: a check result, a notice, and an alert policy.                                                              |
| [`monitor`](beaconry.monitor.html.md#module-beaconry.monitor)     | One monitoring step: evaluate, gather, scrub, send, record, persist.                                                                  |
| [`schema`](beaconry.schema.html.md#module-beaconry.schema)       | JSON Schema for every record beaconry hands to another program.                                                                       |
| [`settings`](beaconry.settings.html.md#module-beaconry.settings)   | How a source alerts, as data: declared knobs, policy overrides, silences, and an audit.                                               |
| [`stores`](beaconry.stores.html.md#module-beaconry.stores)       | Where beaconry keeps its data by default: JSON files under one data root.                                                             |
| [`tools`](beaconry.tools.html.md#module-beaconry.tools)         | The agent-facing tools: plain functions taking and returning JSON-ready data.                                                         |
| [`util`](beaconry.util.html.md#module-beaconry.util)           | What several modules share: the one time format of every record, and the warning line.                                                |
