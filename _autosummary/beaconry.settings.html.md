# beaconry.settings

How a source alerts, as data: declared knobs, policy overrides, silences, and an audit.

Adding a check is code; tuning one is data. A monitor DECLARES what may be tuned
([`declare()`](#beaconry.settings.declare)), reads the current values ([`knob()`](#beaconry.settings.knob), [`knobs()`](#beaconry.settings.knobs)), and anyone with
access to the data (an agent, through the CLI or MCP) can change them within the
declaration ([`set_knob()`](#beaconry.settings.set_knob)), silence a failing check for a while ([`silence()`](#beaconry.settings.silence),
[`unsilence()`](#beaconry.settings.unsilence)), and read back who changed what and why ([`audit()`](#beaconry.settings.audit)).

Every source has the five [`Policy`](beaconry.model.html.md#beaconry.model.Policy) fields built in as knobs
(`renotify_hours`, `renotify_max_hours`, `recover_ticks`, `retry_minutes`,
`group_minutes`), with
the ranges in [`POLICY_KNOBS`](#beaconry.settings.POLICY_KNOBS); [`tick()`](beaconry.monitor.html.md#beaconry.monitor.tick) reads them, so the
merge order is code defaults < stored settings < an explicit `policy=` argument.

Everything lives in one store (default: JSON files under `$BEACONRY_HOME/settings/`):

Critical checks repeat on every run until they clear or are acknowledged ([`ack()`](#beaconry.settings.ack)).

Every change is validated before it is written and recorded in the audit. Knobs and
silences are reversible: set a knob back (setting it to its default removes the
override), or [`unsilence()`](#beaconry.settings.unsilence).

```pycon
>>> store = {}
>>> _ = declare("box", {"disk_warn_pct": {"default": 85, "type": "int", "min": 50,
...     "max": 99, "help": "warn above this disk use", "unit": "%"}}, store=store)
>>> knob("box", "disk_warn_pct", store=store)
85
>>> set_knob("box", "disk_warn_pct", "90", by="ops", store=store, now=0)["new"]
90
>>> knobs("box", store=store)
{'disk_warn_pct': 90}
>>> set_knob("box", "disk_warn_pct", 120, by="ops", store=store)
Traceback (most recent call last):
  ...
ValueError: box: disk_warn_pct must be <= 99, not 120
>>> sid = silence("box", "svc:*", for_="4h", reason="planned upgrade", by="ops",
...               store=store, now=0)
>>> [s["match"] for s in silences("box", store=store, now=60)]
['svc:*']
>>> [r["what"] for r in audit("box", store=store)]
['silence', 'knob']
```

### Module Attributes

| [`KNOB_TYPES`](#beaconry.settings.KNOB_TYPES)                | The value types a knob may declare.                                                                                                                                                        |
|----------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`SPEC_KEYS`](#beaconry.settings.SPEC_KEYS)                 | The keys a knob declaration may hold (`default` and `type` are required).                                                                                                                  |
| [`POLICY_KNOBS`](#beaconry.settings.POLICY_KNOBS)              | the [`Policy`](beaconry.model.html.md#beaconry.model.Policy) fields, with the ranges a stored change must stay within (wider is possible in code, through `policy=`). |
| [`MAX_SILENCE_SECONDS`](#beaconry.settings.MAX_SILENCE_SECONDS)       | past this, change the check or its knobs instead.                                                                                                                                          |
| [`SILENCE_RETENTION_SECONDS`](#beaconry.settings.SILENCE_RETENTION_SECONDS) | Ended or expired silences are kept in the source's document this long (the audit keeps them for good).                                                                                     |
| [`MAX_BY`](#beaconry.settings.MAX_BY)                    | `by` is a name, `reason` a sentence or two, `match` a glob.                                                                                                                                |
| [`MAX_REASON`](#beaconry.settings.MAX_REASON)                | `by` is a name, `reason` a sentence or two, `match` a glob.                                                                                                                                |
| [`MAX_MATCH`](#beaconry.settings.MAX_MATCH)                 | `by` is a name, `reason` a sentence or two, `match` a glob.                                                                                                                                |

### Functions

| [`ack`](#beaconry.settings.ack)(source, keys, \*, by[, reason, store, now])    | Acknowledge critical checks of `source`: they stop repeating on every run.                                                                                                                                                                            |
|-----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`ack_epoch`](#beaconry.settings.ack_epoch)(a)                                       | The time of acknowledgement `a` (epoch seconds; 0 if unreadable).                                                                                                                                                                                     |
| [`acks`](#beaconry.settings.acks)(source, \*[, store])                          | The acknowledgements of `source` (`{"id", "keys", "ts", "by", "reason"}`), as they are stored: [`view()`](#beaconry.settings.view) and [`as_shown()`](#beaconry.settings.as_shown) name checks as the notices do. |
| [`as_shown`](#beaconry.settings.as_shown)(value, names)                             | `value` with each text of `names` ([`shown_names()`](#beaconry.settings.shown_names)) replaced by how it is shown: a text, a list of them, or a silence, an acknowledgement or a record of the audit.                                    |
| [`audit`](#beaconry.settings.audit)([source, since, limit, store])               | Settings changes, newest first: ts, source, what, name, old, new, by, reason.                                                                                                                                                                         |
| [`check_ack_key`](#beaconry.settings.check_ack_key)(key)                                 | `ValueError` when `key` is not one check key, or looks like a secret.                                                                                                                                                                                 |
| [`check_match`](#beaconry.settings.check_match)(match)                                 | `match` as [`silence()`](#beaconry.settings.silence) stores it, or `ValueError`.                                                                                                                                                     |
| [`configured_sources`](#beaconry.settings.configured_sources)(\*[, store])                    | The sources that have declared knobs or stored settings.                                                                                                                                                                                              |
| [`declarations`](#beaconry.settings.declarations)(source, \*[, store])                  | The knobs declared for `source` (name -> spec); `{}` when none are.                                                                                                                                                                                   |
| [`declare`](#beaconry.settings.declare)(source, knobs, \*[, store])                | Declare what may be tuned for `source`; returns the normalised declaration.                                                                                                                                                                           |
| [`is_active`](#beaconry.settings.is_active)(s, now)                                  | Whether silence `s` applies at `now` (not ended, not expired).                                                                                                                                                                                        |
| [`keep_names`](#beaconry.settings.keep_names)(source, show, texts, \*[, afresh, ...]) | Record how the notices show `texts`, the check keys of a run and what the settings name checks by ([`named_texts()`](#beaconry.settings.named_texts)), for [`shown_names()`](#beaconry.settings.shown_names).               |
| [`knob`](#beaconry.settings.knob)(source, name, \*[, store])                    | The current value of a declared knob (or policy field) of `source`: its default, with a warning, when the stored settings cannot be read.                                                                                                             |
| [`knobs`](#beaconry.settings.knobs)(source, \*[, store])                         | The current value of every declared knob of `source` (override or default; the defaults, with a warning, when the stored settings cannot be read).                                                                                                    |
| [`named_texts`](#beaconry.settings.named_texts)(source, \*[, store])                   | What the silences and acknowledgements of `source` name checks by.                                                                                                                                                                                    |
| [`set_knob`](#beaconry.settings.set_knob)(source, name, value, \*, by[, ...])       | Set a declared knob (or a policy field) of `source`; returns the audit record.                                                                                                                                                                        |
| [`shown_names`](#beaconry.settings.shown_names)(source, \*[, store])                   | `{text: shown}`: how the notices of `source` show the check keys, and the matches and keys in its settings, that they do not show as they are (as of the last run).                                                                                   |
| [`silence`](#beaconry.settings.silence)(source, match, \*[, until, for_, ...])     | Silence the failing checks of `source` that `match` covers; returns its id.                                                                                                                                                                           |
| [`silenced_by`](#beaconry.settings.silenced_by)(key, silences, now)                    | The id of the first active silence whose `match` covers check `key`, if any.                                                                                                                                                                          |
| [`silences`](#beaconry.settings.silences)(source, \*[, active_only, store, now])    | The silences of `source` (each with `active`), oldest first, as they are stored: [`view()`](#beaconry.settings.view) and [`as_shown()`](#beaconry.settings.as_shown) name checks as the notices do.               |
| [`source_policy`](#beaconry.settings.source_policy)(source, \*[, store])                 | The [`Policy`](beaconry.model.html.md#beaconry.model.Policy) of `source`: code defaults < stored settings.                                                                                                                       |
| [`stored_policy`](#beaconry.settings.stored_policy)(source, \*[, store])                 | The policy fields stored for `source` (only the valid overrides).                                                                                                                                                                                     |
| [`unsilence`](#beaconry.settings.unsilence)(source, id, \*, by[, reason, ...])       | End silence `id` of `source` now; returns it.                                                                                                                                                                                                         |
| [`view`](#beaconry.settings.view)(source, \*[, store, now])                     | Everything about how `source` alerts: knobs, policy, active silences.                                                                                                                                                                                 |

### beaconry.settings.KNOB_TYPES *= ('int', 'float', 'str', 'bool')*

The value types a knob may declare.

### beaconry.settings.MAX_BY *= 100*

`by` is a name, `reason` a sentence or two, `match` a glob.

* **Type:**
  Free-text limits

### beaconry.settings.MAX_MATCH *= 200*

`by` is a name, `reason` a sentence or two, `match` a glob.

* **Type:**
  Free-text limits

### beaconry.settings.MAX_REASON *= 1000*

`by` is a name, `reason` a sentence or two, `match` a glob.

* **Type:**
  Free-text limits

### beaconry.settings.MAX_SILENCE_SECONDS *= 2592000*

past this, change the check or its knobs instead.

* **Type:**
  The longest a silence may last

### beaconry.settings.POLICY_KNOBS *= {'group_minutes': {'default': 60, 'help': 'news with no crit waits until the last push is this old (0: never)', 'max': 1440, 'min': 0, 'type': 'float', 'unit': 'min'}, 'recover_ticks': {'default': 3, 'help': 'runs a check must stay ok before it counts as resolved', 'max': 100, 'min': 1, 'type': 'int', 'unit': 'runs'}, 'renotify_hours': {'default': 6, 'help': 're-send an unchanged alert after this long (then doubling)', 'max': 168, 'min': 0.25, 'type': 'float', 'unit': 'h'}, 'renotify_max_hours': {'default': 24, 'help': 'the longest gap between reminders', 'max': 720, 'min': 0.25, 'type': 'float', 'unit': 'h'}, 'retry_minutes': {'default': 30, 'help': 'retry a failed delivery at most this often', 'max': 1440, 'min': 1, 'type': 'float', 'unit': 'min'}}*

the [`Policy`](beaconry.model.html.md#beaconry.model.Policy) fields, with the ranges a
stored change must stay within (wider is possible in code, through `policy=`).
The bounds keep a tuning change from becoming a silence in disguise.

* **Type:**
  The built-in knobs

### beaconry.settings.SILENCE_RETENTION_SECONDS *= 2592000*

Ended or expired silences are kept in the source’s document this long (the audit
keeps them for good).

### beaconry.settings.SPEC_KEYS *= ('default', 'type', 'min', 'max', 'help', 'unit')*

The keys a knob declaration may hold (`default` and `type` are required).

### beaconry.settings.ack(source, keys, `*`, by, reason=None, store=None, now=None)

Acknowledge critical checks of `source`: they stop repeating on every run.

`keys` is a check key, a list of them, or `"all"` (alone, or beside named keys). An
acknowledgement covers the checks recorded as critical by the last run that did not read
it yet, the one under way when it is made included (`"all"`: those
whose alert was delivered; one whose push got no answer is covered by its key), while
each stays critical: it then falls back to reminders, and if it turns critical again
later it repeats again. Returns the acknowledgement (recorded in the audit).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.settings.ack_epoch(a)

The time of acknowledgement `a` (epoch seconds; 0 if unreadable).

```pycon
>>> ack_epoch({"keys": ["all"], "ts": "1970-01-01T00:01:00Z"})
60.0
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

### beaconry.settings.acks(source, `*`, store=None)

The acknowledgements of `source` (`{"id", "keys", "ts", "by", "reason"}`), as
they are stored: [`view()`](#beaconry.settings.view) and [`as_shown()`](#beaconry.settings.as_shown) name checks as the notices do.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.settings.as_shown(value, names)

`value` with each text of `names` ([`shown_names()`](#beaconry.settings.shown_names)) replaced by how it is shown:
a text, a list of them, or a silence, an acknowledgement or a record of the audit.

```pycon
>>> as_shown({"id": "s-1", "match": "q:red"}, {"q:red": "q:[REDACTED]"})
{'id': 's-1', 'match': 'q:[REDACTED]'}
>>> as_shown({"id": "s-1", "match": "q:red"}, None)
{'id': 's-1', 'match': '[REDACTED]'}
```

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

### beaconry.settings.audit(source=None, `*`, since=None, limit=50, store=None)

Settings changes, newest first: ts, source, what, name, old, new, by, reason. They
name checks as the notices do.

`since` is a duration (`"2d"`) or an ISO time.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.settings.check_ack_key(key)

`ValueError` when `key` is not one check key, or looks like a secret.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### beaconry.settings.check_match(match)

`match` as [`silence()`](#beaconry.settings.silence) stores it, or `ValueError`.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### beaconry.settings.configured_sources(`*`, store=None)

The sources that have declared knobs or stored settings.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.settings.declarations(source, `*`, store=None)

The knobs declared for `source` (name -> spec); `{}` when none are.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.settings.declare(source, knobs, `*`, store=None)

Declare what may be tuned for `source`; returns the normalised declaration.

`knobs` maps each name to `{"default": v, "type": "int|float|str|bool", "min": ?,
"max": ?, "help": "...", "unit": ?}`. The declaration is stored (only when it
changed), so another process (the CLI, an MCP server) can list and validate against
it. It replaces the previous declaration: a knob no longer declared keeps its stored
value, unused, until it is declared again. A monitor calls this on every run.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.settings.is_active(s, now)

Whether silence `s` applies at `now` (not ended, not expired).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### beaconry.settings.keep_names(source, show, texts, `*`, afresh=True, store=None)

Record how the notices show `texts`, the check keys of a run and what the settings
name checks by ([`named_texts()`](#beaconry.settings.named_texts)), for [`shown_names()`](#beaconry.settings.shown_names).

`show` gives a text as the notices show it, or `None` when it cannot say. Written only
when it changes, and never when nothing is hidden. A name once hidden stays so, since a
run may know fewer secrets than another: after a wrong secret, delete the record
`_shown/<source>`, which the next run writes again. A record that is no JSON is written
`afresh`, or left as it is; one that cannot be read is an `OSError`.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### beaconry.settings.knob(source, name, `*`, store=None)

The current value of a declared knob (or policy field) of `source`: its default,
with a warning, when the stored settings cannot be read.

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

### beaconry.settings.knobs(source, `*`, store=None)

The current value of every declared knob of `source` (override or default; the
defaults, with a warning, when the stored settings cannot be read).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.settings.named_texts(source, `*`, store=None)

What the silences and acknowledgements of `source` name checks by.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### beaconry.settings.set_knob(source, name, value, `*`, by, reason=None, store=None, now=None)

Set a declared knob (or a policy field) of `source`; returns the audit record.

`value` is validated against the declaration (type, `min`, `max`); text is
converted (`"12"` for an int, `"yes"` for a bool). An undeclared name is refused.
Setting a knob to its default removes the override. `by` says who made the
change, `reason` why; both go to the audit.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.settings.shown_names(source, `*`, store=None)

`{text: shown}`: how the notices of `source` show the check keys, and the matches
and keys in its settings, that they do not show as they are (as of the last run).
`None`, and a line on stderr, when that cannot be read: [`as_shown()`](#beaconry.settings.as_shown) then hides
all names, and nothing else stops.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### beaconry.settings.silence(source, match, `*`, until=None, for_=None, reason, by, store=None, now=None, max_seconds=2592000)

Silence the failing checks of `source` that `match` covers; returns its id.

`match` is a check key or an `fnmatch` glob (`"svc:*"`). Give exactly one end:
`for_` (a duration: `"4h"`, `"2d"`) or `until` (an ISO time), at most
`max_seconds` ahead. While active, a matching failing check is left out of what
is sent and out of the alert’s signature (so adding the silence sends nothing, and
its expiry while the check still fails is news); recorded notices list it under
`silenced`.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### beaconry.settings.silenced_by(key, silences, now)

The id of the first active silence whose `match` covers check `key`, if any.

`match` is a check key or an `fnmatch` glob (`"svc:*"`).

```pycon
>>> s = [{"id": "s-1", "match": "svc:*", "until": "2100-01-01T00:00:00Z"}]
>>> silenced_by("svc:web", s, 0), silenced_by("disk", s, 0)
('s-1', None)
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### beaconry.settings.silences(source, `*`, active_only=True, store=None, now=None)

The silences of `source` (each with `active`), oldest first, as they are stored:
[`view()`](#beaconry.settings.view) and [`as_shown()`](#beaconry.settings.as_shown) name checks as the notices do.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.settings.source_policy(source, `*`, store=None)

The [`Policy`](beaconry.model.html.md#beaconry.model.Policy) of `source`: code defaults < stored settings.

* **Return type:**
  [`Policy`](beaconry.model.html.md#beaconry.model.Policy)

### beaconry.settings.stored_policy(source, `*`, store=None)

The policy fields stored for `source` (only the valid overrides).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.settings.unsilence(source, id, `*`, by, reason=None, store=None, now=None)

End silence `id` of `source` now; returns it. It stays listed, as ended.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.settings.view(source, `*`, store=None, now=None)

Everything about how `source` alerts: knobs, policy, active silences.

Each knob and policy field comes with its `value`, `default`, `overridden`
and its declaration (type, range, help, unit). `stale` lists stored values of
knobs no longer declared (unused), when there are any.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]
