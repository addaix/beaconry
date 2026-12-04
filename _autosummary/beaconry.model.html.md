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

### Functions

| [`resolve_policy`](#beaconry.model.resolve_policy)([policy, source])   | The [`Policy`](#beaconry.model.Policy) for `source`, from a policy, settings data, or nothing.   |
|-------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------|

### Classes

| [`Check`](#beaconry.model.Check)(key, label[, status, value, detail, ...])   | One measurement of one thing, and whether it is ok, a warning, or critical.       |
|----------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|
| [`Notice`](#beaconry.model.Notice)([source, ts, kind, title, body, ...])      | One notification: what was said, why, with what evidence, and whether it arrived. |
| [`Policy`](#beaconry.model.Policy)([renotify_hours, renotify_max_hours, ...]) | How alerts are repeated, held and retried.                                        |

### *class* beaconry.model.Check(key, label, status='ok', value='', detail='', remedy='', cause='', volatile=False, evidence_units=())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One measurement of one thing, and whether it is ok, a warning, or critical.

`value` is the short current reading, `detail` a one-line explanation, and
`remedy` a ready-to-act instruction (often a prompt for an agent), set when not ok.

Two fields steer deduplication (see `beaconry.evaluate.alert_part()`):
`cause` names what is wrong with no measurement in it, and `volatile` marks a
measurement that drifts while the problem stays the same. `evidence_units` names
the system units whose recent journal is worth gathering when this check alerts.

#### *classmethod* from_mapping(obj)

A [`Check`](#beaconry.model.Check) from a dict, another check-like object, or a [`Check`](#beaconry.model.Check).

Unknown keys are ignored, so a richer record from another monitor is accepted.

* **Return type:**
  [`Check`](#beaconry.model.Check)

#### to_dict()

The check as a JSON-ready dict.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### *class* beaconry.model.Notice(source='', ts='', kind='alert', title='', body='', priority='default', tags=(), checks=list(), evidence=dict(), delivery=dict(), id='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One notification: what was said, why, with what evidence, and whether it arrived.

`kind` is one of `NOTICE_KINDS`. `checks` are the check dicts the notice is
about, `evidence` what was gathered when it was sent (already scrubbed of secrets),
and `delivery` the outcome: `{"ok": bool, "channel": str, "error": str}`.
`id` is assigned when the notice is recorded in a [`History`](beaconry.history.html.md#beaconry.history.History).

#### *classmethod* from_mapping(obj)

A [`Notice`](#beaconry.model.Notice) from a dict (unknown keys ignored) or a [`Notice`](#beaconry.model.Notice).

* **Return type:**
  [`Notice`](#beaconry.model.Notice)

#### to_dict()

The notice as a JSON-ready dict.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### *class* beaconry.model.Policy(renotify_hours=6, renotify_max_hours=24, recover_ticks=3, retry_minutes=30)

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
  [`Policy`](#beaconry.model.Policy)

### beaconry.model.resolve_policy(policy=None, source='')

The [`Policy`](#beaconry.model.Policy) for `source`, from a policy, settings data, or nothing.

`policy` may be `None` (the defaults), a [`Policy`](#beaconry.model.Policy), or settings data: a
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
  [`Policy`](#beaconry.model.Policy)
