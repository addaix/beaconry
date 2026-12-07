# beaconry.channels

Delivery channels: callables that take a [`Notice`](beaconry.model.html.md#beaconry.model.Notice) and send it.

A sender is any `Callable[[Notice], tuple[bool, str]]`: it returns whether delivery
worked and, if not, why. It may carry a `channel` attribute (its name in the
history) and a `secrets()` method (literal values to scrub from what is recorded, such
as the ntfy topic).

- [`ntfy_sender()`](#beaconry.channels.ntfy_sender) posts to an ntfy topic with the standard library alone.
- [`correspond_sender()`](#beaconry.channels.correspond_sender) sends through the `correspond` package (ntfy, and some 150
  services through Apprise), installed with `pip install beaconry[correspond]`.
- [`notices_sender()`](#beaconry.channels.notices_sender) sends through the `notices` facade (ntfy, Apple Reminders,
  macOS, Slack, … routed by the notices settings), installed with
  `pip install beaconry[notices]` (Python 3.11+). Unlike [`ntfy_sender()`](#beaconry.channels.ntfy_sender), it keeps
  the title and text off public relays unless `reveal=True`.

### Functions

| [`correspond_sender`](#beaconry.channels.correspond_sender)([ref])                      | A sender that delivers through `correspond.send(ref, ...)`.                                                            |
|------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------|
| [`default_sender`](#beaconry.channels.default_sender)()                              | The sender used when `send=` is not given: notices when it is installed, else ntfy.                                    |
| [`notices_id`](#beaconry.channels.notices_id)(notice, \*[, prefix, thread])      | A fresh notices id for one beaconry notice: `<prefix>/<source>/<kind>/<ts>/<rand>`.                                    |
| [`notices_sender`](#beaconry.channels.notices_sender)(\*[, notifier, settings, ...]) | A sender that delivers through the `notices` facade (`beaconry[notices]`).                                             |
| [`ntfy_sender`](#beaconry.channels.ntfy_sender)(\*[, topic, topic_file, ...])     | A sender that POSTs a notice to an ntfy topic.                                                                         |
| [`read_topic`](#beaconry.channels.read_topic)(\*[, topic, topic_file])           | The ntfy topic: `topic`, else `$NTFY_TOPIC`, else read from `topic_file`.                                              |
| [`to_notices_notice`](#beaconry.channels.to_notices_notice)(notice, \*[, reveal, ...])  | The `notices.Notice` a beaconry [`Notice`](beaconry.model.html.md#beaconry.model.Notice) becomes. |

### beaconry.channels.correspond_sender(ref='ntfy:')

A sender that delivers through `correspond.send(ref, ...)`.

`ref` is a correspond conversation reference (`"ntfy:"` for its configured
topic, an Apprise URL reference, …). correspond is imported on first send.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Notice`](beaconry.model.html.md#beaconry.model.Notice)], [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`bool`](https://docs.python.org/3/builtins/functions.html#bool), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### beaconry.channels.default_sender()

The sender used when `send=` is not given: notices when it is installed, else ntfy.

With the `notices` extra (Python 3.11+) a notice goes through the notices routes.
A relay configured the old way (`$NTFY_TOPIC`) keeps showing the title and text
(`reveal=True`), as [`ntfy_sender()`](#beaconry.channels.ntfy_sender) always did; with no such topic, a public
relay gets only a generic line (see [`notices_sender()`](#beaconry.channels.notices_sender)). Without notices, or
when it cannot be imported, the stdlib [`ntfy_sender()`](#beaconry.channels.ntfy_sender) is used, as before. So it
is when `$NTFY_URL` is set: notices’ ntfy channel does not read it, and an alert for
a self-hosted server would go to the public relay instead.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Notice`](beaconry.model.html.md#beaconry.model.Notice)], [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`bool`](https://docs.python.org/3/builtins/functions.html#bool), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### beaconry.channels.notices_id(notice, , prefix='beaconry', thread=False)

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

### beaconry.channels.notices_sender(, notifier=None, settings=None, reveal=False, id_prefix='beaconry', thread=False)

A sender that delivers through the `notices` facade (`beaconry[notices]`).

`notifier` is a ready `notices.Notifier`; by default one is made on first send
from `settings` (a path or mapping, see `notices.config`; default: the notices
settings file, else the `ntfy` channel with `$NTFY_TOPIC`). The channels are the
ones the notices routes pick for the notice’s kind and source.

`reveal` is whether a *public* relay (ntfy.sh) may show the title and text. It is
off: a public relay then gets only a generic line, while private channels (Slack,
Apple Reminders, macOS, a self-hosted ntfy with `exposure = "private"`) get the full
notice. [`ntfy_sender()`](#beaconry.channels.ntfy_sender) still sends everything as before.

`thread=True` makes one source’s alert one notice for its whole life: a reminder
*updates* the push already on the phone (so does `resolved`, one issue fixed while
others still fail), and a `recovered` notice *withdraws* it. Where nothing could be
withdrawn (no push was sent, or a channel cannot retract) the recovery is pushed as a
new notice, and a withdrawal that fails is a failed delivery, so beaconry tries again.
A `test` notice is never threaded, so it cannot overwrite a live alert. Limit: the
notices routes judge a known id at its first send, so a time-of-day route is decided
once per source until notices prunes the record. The id is then `<prefix>/thread/<source>`,
so two sources never share one, and the default notifier keeps its ledger in the
shared notices ledger, since a withdrawal in a later run must find the push an
earlier run sent (one record per source, reused, and pruned by notices). It is off by
default: it changes what is seen on the phone.

Without it, each beaconry notice is a new notices id ([`notices_id()`](#beaconry.channels.notices_id)), so a reminder arrives
as a new push, as with [`ntfy_sender()`](#beaconry.channels.ntfy_sender). beaconry’s history is the record, so the
default notifier keeps its ledger in memory: one file per beaconry notice in the
shared notices ledger would never be pruned (beaconry never retracts). A copy the
facade holds (a test run) is not a delivery; when some channels fail and others
deliver, the failures are written to stderr. `send.secrets()` returns the resolved
topics and tokens, so the scrubber keeps them out of what is sent and recorded.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Notice`](beaconry.model.html.md#beaconry.model.Notice)], [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`bool`](https://docs.python.org/3/builtins/functions.html#bool), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### beaconry.channels.ntfy_sender(, topic=None, topic_file=None, base_url=None, timeout=20)

A sender that POSTs a notice to an ntfy topic.

`base_url` defaults to `$NTFY_URL`, else `https://ntfy.sh`. The topic is
resolved at each send (see [`read_topic()`](#beaconry.channels.read_topic)), so a topic file edited
later is picked up. The title, priority and tags travel as ASCII headers (ntfy
renders emoji from tags); the body is sent as UTF-8.

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`Notice`](beaconry.model.html.md#beaconry.model.Notice)], [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`bool`](https://docs.python.org/3/builtins/functions.html#bool), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### beaconry.channels.read_topic(, topic=None, topic_file=None)

The ntfy topic: `topic`, else `$NTFY_TOPIC`, else read from `topic_file`.

`topic_file` holds either a `NTFY_TOPIC=<topic>` line (an env file) or the bare
topic on its first line. Returns `""` when none is configured.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### beaconry.channels.to_notices_notice(notice, , reveal=False, prefix='beaconry', thread=False)

The `notices.Notice` a beaconry [`Notice`](beaconry.model.html.md#beaconry.model.Notice) becomes.

The kind (`alert`, `reminder`, `resolved`, …) is the notices `kind` and the
source is the `project` (`beaconry:<source>`), so notices routes can match on them.

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)
