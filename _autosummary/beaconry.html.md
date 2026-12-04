# beaconry

beaconry: monitoring notifications that remember what they said, and why.

A monitor runs its checks and hands them to [`tick()`](#beaconry.tick). beaconry decides whether that
is news (alert on change, reminders with backoff, resolved and recovered notices,
hysteresis against flapping, retry backoff on failed delivery), gathers evidence,
scrubs secrets, sends the notice, and records it, with its delivery outcome, in a
history an agent can read in one call (`beaconry latest <source> --json`).

```pycon
>>> from beaconry import Check, tick
>>> sent = []
>>> n = tick(
...     [Check("disk", "Disk /", "crit", "95% used", remedy="free some space")],
...     source="box", history={}, state_store={},
...     send=lambda notice: (sent.append(notice.title) or True, ""),
... )
>>> n.title, n.delivery["ok"], sent
('box: 1 issue(s)', True, ['box: 1 issue(s)'])
```

### Functions

| [`adopt_state`](#beaconry.adopt_state)(raw, \*, source[, state_store, ...])   | Import a monitor's existing alert state (JSON or legacy one-line text) for `source`.                                |
|-----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------|
| [`alert_part`](#beaconry.alert_part)(c)                                      | The dedupe identity of a failing check: a change in it is news, nothing else is.                                    |
| [`beaconry_home`](#beaconry.beaconry_home)()                                    | The data root: `$BEACONRY_HOME`, else `~/.local/share/beaconry`.                                                    |
| [`correspond_sender`](#beaconry.correspond_sender)([ref])                           | A sender that delivers through `correspond.send(ref, ...)`.                                                         |
| [`evaluate`](#beaconry.evaluate)(checks[, state, policy, source, label])   | Decide what to notify about `checks`, given the last `state`, at time `now`.                                        |
| [`gather_default`](#beaconry.gather_default)(checks, \*[, lines, since])         | `{"journal": {unit: text}}` for the units the `checks` name, or `{}`.                                               |
| [`journal`](#beaconry.journal)(unit, \*[, lines, since, timeout])         | The last `lines` journal lines of `unit` since `since`, or `None` off systemd.                                      |
| [`json_store`](#beaconry.json_store)(rootdir)                                | A `MutableMapping` of JSON-serialisable values stored as `<key>.json` files.                                        |
| [`notify`](#beaconry.notify)(notice, \*[, send, history, scrub, ...])    | Scrub, send and record one notice; return it with its `id` and `delivery`.                                          |
| [`ntfy_sender`](#beaconry.ntfy_sender)(\*[, topic, topic_file, ...])          | A sender that POSTs a notice to an ntfy topic.                                                                      |
| [`parse_state`](#beaconry.parse_state)(raw)                                   | An alert state as a dict, from `None`, a dict, JSON text, or the legacy line.                                       |
| [`resolve_policy`](#beaconry.resolve_policy)([policy, source])                   | The [`Policy`](#beaconry.Policy) for `source`, from a policy, settings data, or nothing. |
| [`scrub`](#beaconry.scrub)(obj, \*[, secrets])                          | A copy of `obj` (str, mapping, list/tuple, or scalar) with secrets redacted.                                        |
| [`send_test`](#beaconry.send_test)(source, \*[, history, send, scrub, ...]) | Send and record a "monitoring is live" test notice for `source`.                                                    |
| [`signature`](#beaconry.signature)(parts)                                   | A short hash naming the SET of `parts` (order-independent).                                                         |
| [`tick`](#beaconry.tick)(checks, \*, source[, history, ...])           | Evaluate `checks` for `source`; send, record and return the notice due, if any.                                     |

### Classes

| [`Check`](#beaconry.Check)(key, label[, status, value, detail, ...])   | One measurement of one thing, and whether it is ok, a warning, or critical.                                              |
|----------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------|
| [`Decision`](#beaconry.Decision)(notice, on_sent, on_failed)              | What [`evaluate()`](#beaconry.evaluate) decided: the notice due (or `None`) and the next state. |
| [`History`](#beaconry.History)([store])                                  | Notices, newest first, in a `MutableMapping` (default: JSON files on disk).                                              |
| [`Notice`](#beaconry.Notice)([source, ts, kind, title, body, ...])      | One notification: what was said, why, with what evidence, and whether it arrived.                                        |
| [`Policy`](#beaconry.Policy)([renotify_hours, renotify_max_hours, ...]) | How alerts are repeated, held and retried.                                                                               |

### *class* beaconry.Check(key, label, status='ok', value='', detail='', remedy='', cause='', volatile=False, evidence_units=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One measurement of one thing, and whether it is ok, a warning, or critical.

`value` is the short current reading, `detail` a one-line explanation, and
`remedy` a ready-to-act instruction (often a prompt for an agent), set when not ok.

Two fields steer deduplication (see `beaconry.evaluate.alert_part()`):
`cause` names what is wrong with no measurement in it, and `volatile` marks a
measurement that drifts while the problem stays the same. `evidence_units` names
the system units whose recent journal is worth gathering when this check alerts.

#### *classmethod* from_mapping(obj)

A [`Check`](#beaconry.Check) from a dict, another check-like object, or a [`Check`](#beaconry.Check).

Unknown keys are ignored, so a richer record from another monitor is accepted.

* **Return type:**
  [`Check`](beaconry.model.html.md#beaconry.model.Check)

#### to_dict()

The check as a JSON-ready dict.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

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

#### latest(source=None, , kind=None)

The newest notice (of `source`, of `kind`), or `None`.

* **Return type:**
  [`Notice`](beaconry.model.html.md#beaconry.model.Notice) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### search(source=None, , since=None, kind=None, q=None, limit=50)

Notices newest first, filtered by source, start time, kind and text.

`since` is a duration (`"2d"`), an ISO time or a datetime; `q` matches
(case-insensitively) the title, the body, and the checks’ labels, values and
details.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Notice`](beaconry.model.html.md#beaconry.model.Notice)]

#### sources()

The sources that have notices.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### *class* beaconry.Notice(source='', ts='', kind='alert', title='', body='', priority='default', tags=(), checks=list(), evidence=dict(), delivery=dict(), id='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One notification: what was said, why, with what evidence, and whether it arrived.

`kind` is one of `NOTICE_KINDS`. `checks` are the check dicts the notice is
about, `evidence` what was gathered when it was sent (already scrubbed of secrets),
and `delivery` the outcome: `{"ok": bool, "channel": str, "error": str}`.
`id` is assigned when the notice is recorded in a [`History`](beaconry.history.html.md#beaconry.history.History).

#### *classmethod* from_mapping(obj)

A [`Notice`](#beaconry.Notice) from a dict (unknown keys ignored) or a [`Notice`](#beaconry.Notice).

* **Return type:**
  [`Notice`](beaconry.model.html.md#beaconry.model.Notice)

#### to_dict()

The notice as a JSON-ready dict.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### *class* beaconry.Policy(renotify_hours=6, renotify_max_hours=24, recover_ticks=3, retry_minutes=30)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

How alerts are repeated, held and retried.

- `renotify_hours`: an unchanged alert is re-sent as a reminder after this long,
  then after twice that, and so on, capped at `renotify_max_hours`.
- `recover_ticks`: an alerted check must stay ok for this many consecutive
  evaluations before it counts as resolved (hysteresis against flapping).
- `retry_minutes`: a notice whose delivery failed is retried at most this often
  while it stays the same.

#### *classmethod* from_mapping(mapping, , base=None)

`base` (default: the defaults) with the policy fields `mapping` names.

* **Return type:**
  [`Policy`](beaconry.model.html.md#beaconry.model.Policy)

### beaconry.adopt_state(raw, , source, state_store=None, replace=False)

Import a monitor’s existing alert state (JSON or legacy one-line text) for `source`.

For a monitor moving onto beaconry: the state it kept (`raw`: file text, bytes or a
dict) becomes the state [`tick()`](#beaconry.tick) starts from, so the move does not re-send the
alert that is already out. Does nothing when `source` already has a state, unless
`replace`. Returns the state now held.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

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

### beaconry.evaluate(checks, state=None, , now, policy=None, source='', label=None)

Decide what to notify about `checks`, given the last `state`, at time `now`.

`checks` are [`Check`](beaconry.model.html.md#beaconry.model.Check) objects or check dicts; `state` is
what the previous decision said to persist (or `None`, or a legacy one-line
state); `policy` a [`Policy`](beaconry.model.html.md#beaconry.model.Policy) or settings data (see
[`resolve_policy()`](beaconry.model.html.md#beaconry.model.resolve_policy)); `label` names the source in titles
(default: `source`).

```pycon
>>> d = evaluate([Check("disk", "Disk /", "crit", "95% used")], None, now=0, source="box")
>>> d.notice.title, d.notice.kind, d.on_sent["alerted"]
('box: 1 issue(s)', 'alert', {'disk': 'Disk /: 95% used'})
>>> evaluate([Check("disk", "Disk /", "crit", "95% used")], d.on_sent, now=60).notice is None
True
```

* **Return type:**
  [`Decision`](#beaconry.Decision)

### beaconry.gather_default(checks, , lines=50, since='30 min ago')

`{"journal": {unit: text}}` for the units the `checks` name, or `{}`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### beaconry.journal(unit, , lines=50, since='30 min ago', timeout=15)

The last `lines` journal lines of `unit` since `since`, or `None` off systemd.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### beaconry.json_store(rootdir)

A `MutableMapping` of JSON-serialisable values stored as `<key>.json` files.

Keys may contain `/` (subfolders are created on write). Files that are not
`.json` are ignored.

* **Return type:**
  [`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)

### beaconry.notify(notice, , send=None, history=None, scrub=None, secrets=())

Scrub, send and record one notice; return it with its `id` and `delivery`.

The building block for an alerter that decides for itself when to speak (one that
does not go through [`tick()`](#beaconry.tick)). The notice is recorded whether or not delivery
worked; a failure to record is reported on stderr, never raised, since the notice
may already have been delivered.

* **Return type:**
  [`Notice`](beaconry.model.html.md#beaconry.model.Notice)

### beaconry.ntfy_sender(, topic=None, topic_file=None, base_url=None, timeout=20)

A sender that POSTs a notice to an ntfy topic.

`base_url` defaults to `$NTFY_URL`, else `https://ntfy.sh`. The topic is
resolved at each send (see `read_topic()`), so a topic file edited
later is picked up. The title, priority and tags travel as ASCII headers (ntfy
renders emoji from tags); the body is sent as UTF-8.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Notice`](beaconry.model.html.md#beaconry.model.Notice)], [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`bool`](https://docs.python.org/3/builtins/functions.html#bool), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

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
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### beaconry.resolve_policy(policy=None, source='')

The [`Policy`](#beaconry.Policy) for `source`, from a policy, settings data, or nothing.

`policy` may be `None` (the defaults), a [`Policy`](#beaconry.Policy), or settings data: a
mapping of policy fields, optionally with per-source overrides under
`"sources"`.

```pycon
>>> resolve_policy().renotify_hours
6.0
>>> settings = {"renotify_hours": "2", "sources": {"tw": {"recover_ticks": 1}}}
>>> p = resolve_policy(settings, "tw")
>>> (p.renotify_hours, p.recover_ticks)
(2.0, 1)
>>> resolve_policy(settings, "mac").recover_ticks
3
>>> Policy(renotify_hours=0)
Traceback (most recent call last):
  ...
ValueError: Policy.renotify_hours must be > 0, not 0.0
```

* **Return type:**
  [`Policy`](beaconry.model.html.md#beaconry.model.Policy)

### beaconry.scrub(obj, , secrets=())

A copy of `obj` (str, mapping, list/tuple, or scalar) with secrets redacted.

A mapping value whose key sounds secret (`password`, `api_key`, `NTFY_TOPIC`)
is redacted whole. Other scalars are returned as they are.

```pycon
>>> scrub({"env": {"API_KEY": 12345}, "n": 3, "lines": ("ok", "Bearer abcdefghij")})
{'env': {'API_KEY': '[REDACTED]'}, 'n': 3, 'lines': ['ok', 'Bearer [REDACTED]']}
```

### beaconry.send_test(source, , history=None, send=None, scrub=None, now=None, secrets=(), label=None)

Send and record a “monitoring is live” test notice for `source`.

* **Return type:**
  [`Notice`](beaconry.model.html.md#beaconry.model.Notice)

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

### beaconry.tick(checks, , source, history=None, state_store=None, send=None, gather=None, scrub=None, policy=None, now=None, secrets=(), label=None)

Evaluate `checks` for `source`; send, record and return the notice due, if any.

`checks` are [`Check`](beaconry.model.html.md#beaconry.model.Check) objects or check dicts. `secrets`
are literal values to scrub from the notice (the sender’s own, such as the ntfy
topic, are added). `label` names the source in titles (default: `source`).

* **Return type:**
  [`Notice`](beaconry.model.html.md#beaconry.model.Notice) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### Modules

| [`channels`](beaconry.channels.html.md#module-beaconry.channels)   | Delivery channels: callables that take a [`Notice`](beaconry.model.html.md#beaconry.model.Notice) and send it.   |
|--------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------|
| [`evidence`](beaconry.evidence.html.md#module-beaconry.evidence)   | Evidence gathered when a notice is due: what an agent will want to read about it.                                                     |
| [`history`](beaconry.history.html.md#module-beaconry.history)     | The history of every notice: what was sent, when, why, with what evidence.                                                            |
| [`model`](beaconry.model.html.md#module-beaconry.model)         | The data beaconry speaks: a check result, a notice, and an alert policy.                                                              |
| [`monitor`](beaconry.monitor.html.md#module-beaconry.monitor)     | One monitoring step: evaluate, gather, scrub, send, record, persist.                                                                  |
| [`stores`](beaconry.stores.html.md#module-beaconry.stores)       | Where beaconry keeps its data by default: JSON files under one data root.                                                             |
| [`tools`](beaconry.tools.html.md#module-beaconry.tools)         | The agent-facing read tools: plain functions returning JSON-ready data.                                                               |
