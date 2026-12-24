# beaconry.monitor

One monitoring step: evaluate, gather, scrub, send, record, persist.

[`tick()`](#beaconry.monitor.tick) is the one call a monitor makes after running its checks. Every step is a
keyword argument with a working default:

| `history=`        | where notices are recorded (default: JSON files on disk)                                                                                                                      |
|-------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `state_store=`    | where the alert state lives, keyed by source (default: JSON files)                                                                                                            |
| `send=`           | how a notice is delivered (default: [`default_sender()`](beaconry.channels.html.md#beaconry.channels.default_sender): notices)                              |
| `gather=`         | what evidence is gathered (default: [`gather_default()`](beaconry.evidence.html.md#beaconry.evidence.gather_default))                                       |
| `scrub=`          | how secrets are removed (default: `scrub()`)                                                                                                                                  |
| `policy=`         | alert policy or settings data, over the source’s stored settings                                                                                                              |
| `settings_store=` | the stored settings: policy overrides and silences (default: JSON<br/>files, see [`beaconry.settings`](beaconry.settings.html.md#module-beaconry.settings)) |

[`notify()`](#beaconry.monitor.notify) (scrub, send, record) is the same last half on its own, for an alerter
that decides for itself when to speak; [`adopt_state()`](#beaconry.monitor.adopt_state) imports the state a monitor
kept before it moved onto beaconry.

Every notice that is due is recorded, with its delivery outcome, including failed
deliveries: the history is what an agent reads, and “the alert never arrived” is part
of the story.

### Functions

| [`adopt_state`](#beaconry.monitor.adopt_state)(raw, \*, source[, state_store, ...])   | Import a monitor's existing alert state (JSON or legacy one-line text) for `source`.   |
|-----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------|
| [`notify`](#beaconry.monitor.notify)(notice, \*[, send, history, scrub, ...])    | Scrub, send and record one notice; return it with its `id` and `delivery`.             |
| [`read_state`](#beaconry.monitor.read_state)(state_store, source)                    | The persisted state, or `{}` when it is missing or unreadable (a torn write).          |
| [`send_test`](#beaconry.monitor.send_test)(source, \*[, history, send, scrub, ...]) | Send and record a "monitoring is live" test notice for `source`.                       |
| [`tick`](#beaconry.monitor.tick)(checks, \*, source[, history, ...])           | Evaluate `checks` for `source`; send, record and return the notice due, if any.        |

### beaconry.monitor.adopt_state(raw, `*`, source, state_store=None, replace=False)

Import a monitor’s existing alert state (JSON or legacy one-line text) for `source`.

For a monitor moving onto beaconry: the state it kept (`raw`: file text, bytes or a
dict) becomes the state [`tick()`](#beaconry.monitor.tick) starts from, so the move does not re-send the
alert that is already out. Does nothing when `source` already has a state, unless
`replace`. Returns the state now held.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.monitor.notify(notice, `*`, send=None, history=None, scrub=None, secrets=())

Scrub, send and record one notice; return it with its `id` and `delivery`.

The building block for an alerter that decides for itself when to speak (one that
does not go through [`tick()`](#beaconry.monitor.tick)). The notice is recorded whether or not delivery
worked; a failure to record is reported on stderr, never raised, since the notice
may already have been delivered.

* **Return type:**
  [`Notice`](beaconry.model.html.md#beaconry.model.Notice)

### beaconry.monitor.read_state(state_store, source)

The persisted state, or `{}` when it is missing or unreadable (a torn write).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.monitor.send_test(source, `*`, history=None, send=None, scrub=None, now=None, secrets=(), label=None)

Send and record a “monitoring is live” test notice for `source`.

* **Return type:**
  [`Notice`](beaconry.model.html.md#beaconry.model.Notice)

### beaconry.monitor.tick(checks, `*`, source, history=None, state_store=None, send=None, gather=None, scrub=None, policy=None, settings_store=None, now=None, secrets=(), label=None, level=None)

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
