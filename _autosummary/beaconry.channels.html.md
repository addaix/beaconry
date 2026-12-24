# beaconry.channels

Delivery channels: callables that take a [`Notice`](beaconry.model.html.md#beaconry.model.Notice) and send it.

A sender is any `Callable[[Notice], tuple[bool, str]]`: it returns whether delivery
worked and, if not, why. It may carry a `channel` attribute (its name in the
history) and a `secrets()` method (literal values to scrub from what is recorded, such
as the ntfy topic).

- [`notices_sender()`](#beaconry.channels.notices_sender) sends through the `notices` facade (ntfy, Apple Reminders,
  macOS, Slack, … routed by the notices settings). It is the default
  ([`default_sender()`](#beaconry.channels.default_sender)) and keeps the title and text off public relays unless
  `reveal=True`.
- [`correspond_sender()`](#beaconry.channels.correspond_sender) sends through the `correspond` package (ntfy, and some 150
  services through Apprise), installed with `pip install beaconry[correspond]`.

### Functions

| [`correspond_sender`](#beaconry.channels.correspond_sender)([ref])                      | A sender that delivers through `correspond.send(ref, ...)`.                                                            |
|------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------|
| [`default_sender`](#beaconry.channels.default_sender)(\*[, reveal])                  | The sender used when `send=` is not given: [`notices_sender()`](#beaconry.channels.notices_sender).          |
| [`notices_id`](#beaconry.channels.notices_id)(notice, \*[, prefix, thread])      | A fresh notices id for one beaconry notice: `<prefix>/<source>/<kind>/<ts>/<rand>`.                                    |
| [`notices_sender`](#beaconry.channels.notices_sender)(\*[, notifier, settings, ...]) | A sender that delivers through the `notices` facade.                                                                   |
| [`to_notices_notice`](#beaconry.channels.to_notices_notice)(notice, \*[, reveal, ...])  | The `notices.Notice` a beaconry [`Notice`](beaconry.model.html.md#beaconry.model.Notice) becomes. |

### beaconry.channels.correspond_sender(ref='ntfy:')

A sender that delivers through `correspond.send(ref, ...)`.

`ref` is a correspond conversation reference (`"ntfy:"` for its configured
topic, an Apprise URL reference, …). correspond is imported on first send.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Notice`](beaconry.model.html.md#beaconry.model.Notice)], [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`bool`](https://docs.python.org/3/builtins/functions.html#bool), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### beaconry.channels.default_sender(`*`, reveal=None)

The sender used when `send=` is not given: [`notices_sender()`](#beaconry.channels.notices_sender).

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

### beaconry.channels.notices_id(notice, `*`, prefix='beaconry', thread=False)

A fresh notices id for one beaconry notice: `<prefix>/<source>/<kind>/<ts>/<rand>`.

beaconry decides when to speak (reminders, retries), so every send is a new notice
to the facade, never a re-send its ledger would swallow as already delivered.

```pycon
>>> i = notices_id(Notice(source="box", kind="reminder", ts="2026-12-04T00:00:00Z"))
>>> i.startswith("beaconry/box/reminder/2026-12-04T00:00:00Z/")
True
>>> notices_id(Notice(source="box")) != notices_id(Notice(source="box"))
True
```

With `thread=True` the id is the same for every notice of one source, so the facade
treats them as one notice that is updated, and withdrawn when the alert ends:

```pycon
>>> a = notices_id(Notice(source="box", kind="alert"), prefix="b", thread=True)
>>> a == notices_id(Notice(source="box", kind="reminder", ts="t"), prefix="b", thread=True)
True
>>> a != notices_id(Notice(source="web"), prefix="b", thread=True)
True
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### beaconry.channels.notices_sender(`*`, notifier=None, settings=None, reveal=False, id_prefix='beaconry', thread=False)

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
failed delivery, so beaconry tries again ([`tick()`](beaconry.html.md#beaconry.tick): the same message at
most every `retry_minutes`).
A `test` notice is never threaded, so it cannot overwrite a live alert. Limit: the
notices routes judge a known id at its first send, so a time-of-day route is decided
once per source until notices prunes the record. The id is then `<prefix>/thread/<source>`,
so two sources never share one, and the default notifier keeps its ledger in the
shared notices ledger, since a withdrawal in a later run must find the push an
earlier run sent (one record per source, reused, and pruned by notices). It is off by
default: it changes what is seen on the phone.

Without it, each beaconry notice is a new notices id ([`notices_id()`](#beaconry.channels.notices_id)), so a reminder arrives
as a new push. beaconry’s history is the record, so the
default notifier keeps its ledger in memory: one file per beaconry notice in the
shared notices ledger would never be pruned (beaconry never retracts). A copy the
facade holds (a test run) is not a delivery; when some channels fail and others
deliver, the failures are written to stderr. `send.secrets()` returns the resolved
topics and tokens, so the scrubber keeps them out of what is sent and recorded.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Notice`](beaconry.model.html.md#beaconry.model.Notice)], [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`bool`](https://docs.python.org/3/builtins/functions.html#bool), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### beaconry.channels.to_notices_notice(notice, `*`, reveal=False, prefix='beaconry', thread=False)

The `notices.Notice` a beaconry [`Notice`](beaconry.model.html.md#beaconry.model.Notice) becomes.

The kind (`alert`, `reminder`, `resolved`, …) is the notices `kind` and the
source is the `project` (`beaconry:<source>`), so notices routes can match on them.

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)
