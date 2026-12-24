# beaconry.model

The data beaconry speaks: a check result, a notice, and an alert policy.

A [`Check`](#beaconry.model.Check) is one measurement of one thing, as a monitor produced it. A
[`Notice`](#beaconry.model.Notice) is one notification, as it was (or would have been) delivered, with the
checks that caused it and the evidence gathered when it was sent. A [`Policy`](#beaconry.model.Policy) holds
the knobs of alert evaluation (reminder spacing, recovery hysteresis, retry backoff).

All three round-trip through plain dicts (`to_dict` / `from_mapping`), so they can be
stored as JSON and passed over any surface.

```pycon
>>> c = Check.from_mapping({"key": "disk", "label": "Disk /", "status": "warn", "extra": 1})
>>> (c.key, c.status, c.evidence_units)
('disk', 'warn', ())
>>> Policy.from_mapping({"recover_ticks": 1}).recover_ticks
1
```

### Module Attributes

| [`INFO`](#beaconry.model.INFO)         | never pushed (an agent handles it, or it calls for nothing).   |
|---------------------------------------------------------------|----------------------------------------------------------------|
| [`NEEDS_ACTION`](#beaconry.model.NEEDS_ACTION) | never pushed (an agent handles it, or it calls for nothing).   |
| [`CRITICAL`](#beaconry.model.CRITICAL)     | never pushed (an agent handles it, or it calls for nothing).   |

### Functions

| [`default_level`](#beaconry.model.default_level)(c)                       | The level of a check: its own `level` if set, else crit is critical, warn is needs-action (and ok is info).           |
|-----------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------|
| [`notice_level`](#beaconry.model.notice_level)(notice)                   | The level of a notice: the highest [`default_level()`](#beaconry.model.default_level) among its checks. |
| [`resolve_policy`](#beaconry.model.resolve_policy)([policy, source, base]) | The [`Policy`](#beaconry.model.Policy) for `source`, from a policy, settings data, or nothing.   |

### Classes

| [`Check`](#beaconry.model.Check)(key, label[, status, value, detail, ...])   | One measurement of one thing, and whether it is ok, a warning, or critical.       |
|----------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|
| [`Notice`](#beaconry.model.Notice)([source, ts, kind, title, body, ...])      | One notification: what was said, why, with what evidence, and whether it arrived. |
| [`Policy`](#beaconry.model.Policy)([renotify_hours, renotify_max_hours, ...]) | How alerts are repeated, held and retried.                                        |

### beaconry.model.CRITICAL *= 'critical'*

never pushed (an
agent handles it, or it calls for nothing). `needs-action`: pushed once when it
starts, reminded slowly, announced when resolved. `critical`: the system risks
stopping; pushed on every run until it clears or is acknowledged.

* **Type:**
  How much a failing check matters to the person alerted. `info`

### *class* beaconry.model.Check(key, label, status='ok', value='', detail='', remedy='', cause='', volatile=False, evidence_units=(), level='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One measurement of one thing, and whether it is ok, a warning, or critical.

`value` is the short current reading, `detail` a one-line explanation, and
`remedy` a ready-to-act instruction (often a prompt for an agent), set when not ok.

Two fields steer deduplication (see `beaconry.evaluate.alert_part()`):
`cause` names what is wrong with no measurement in it, and `volatile` marks a
measurement that drifts while the problem stays the same. `evidence_units` names
the system units whose recent journal is worth gathering when this check alerts.
`level` (one of `LEVELS`, or empty for the default) overrides how much the
check matters when it fails; see [`default_level()`](#beaconry.model.default_level).

#### *classmethod* from_mapping(obj)

A [`Check`](#beaconry.model.Check) from a dict, another check-like object, or a [`Check`](#beaconry.model.Check).

Unknown keys are ignored, so a richer record from another monitor is accepted.

* **Return type:**
  [`Check`](#beaconry.model.Check)

#### to_dict()

The check as a JSON-ready dict.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.model.INFO *= 'info'*

never pushed (an
agent handles it, or it calls for nothing). `needs-action`: pushed once when it
starts, reminded slowly, announced when resolved. `critical`: the system risks
stopping; pushed on every run until it clears or is acknowledged.

* **Type:**
  How much a failing check matters to the person alerted. `info`

### beaconry.model.NEEDS_ACTION *= 'needs-action'*

never pushed (an
agent handles it, or it calls for nothing). `needs-action`: pushed once when it
starts, reminded slowly, announced when resolved. `critical`: the system risks
stopping; pushed on every run until it clears or is acknowledged.

* **Type:**
  How much a failing check matters to the person alerted. `info`

### *class* beaconry.model.Notice(source='', ts='', kind='alert', title='', body='', priority='default', tags=(), checks=list(), silenced=list(), evidence=dict(), delivery=dict(), id='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One notification: what was said, why, with what evidence, and whether it arrived.

`kind` is one of `NOTICE_KINDS`. `checks` are the check dicts the notice is
about, `silenced` the failing checks a silence kept out of it (each with the
`silence` id that matched), `evidence` what was gathered when it was sent
(already scrubbed of secrets), and `delivery` the outcome:
`{"ok": bool, "channel": str, "error": str}`.
`id` is assigned when the notice is recorded in a [`History`](beaconry.history.html.md#beaconry.history.History).

#### *classmethod* from_mapping(obj)

A [`Notice`](#beaconry.model.Notice) from a dict (unknown keys ignored) or a [`Notice`](#beaconry.model.Notice).

* **Return type:**
  [`Notice`](#beaconry.model.Notice)

#### to_dict()

The notice as a JSON-ready dict.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* beaconry.model.Policy(renotify_hours=6, renotify_max_hours=24, recover_ticks=3, retry_minutes=30, group_minutes=60)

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
  [`Policy`](#beaconry.model.Policy)

### beaconry.model.default_level(c)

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

### beaconry.model.notice_level(notice)

The level of a notice: the highest [`default_level()`](#beaconry.model.default_level) among its checks.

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

### beaconry.model.resolve_policy(policy=None, source='', `*`, base=None)

The [`Policy`](#beaconry.model.Policy) for `source`, from a policy, settings data, or nothing.

`policy` may be `None` (`base`), a [`Policy`](#beaconry.model.Policy) (used as is), or settings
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
  [`Policy`](#beaconry.model.Policy)
