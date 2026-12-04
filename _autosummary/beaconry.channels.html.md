# beaconry.channels

Delivery channels: callables that take a [`Notice`](beaconry.model.html.md#beaconry.model.Notice) and send it.

A sender is any `Callable[[Notice], tuple[bool, str]]`: it returns whether delivery
worked and, if not, why. It may carry a `channel` attribute (its name in the
history) and a `secrets()` method (literal values to scrub from what is recorded, such
as the ntfy topic).

- [`ntfy_sender()`](#beaconry.channels.ntfy_sender) posts to an ntfy topic with the standard library alone.
- [`correspond_sender()`](#beaconry.channels.correspond_sender) sends through the `correspond` package (ntfy, and some 150
  services through Apprise), installed with `pip install beaconry[correspond]`.

### Functions

| [`correspond_sender`](#beaconry.channels.correspond_sender)([ref])                  | A sender that delivers through `correspond.send(ref, ...)`.               |
|--------------------------------------------------------------------------------------------|---------------------------------------------------------------------------|
| [`ntfy_sender`](#beaconry.channels.ntfy_sender)(\*[, topic, topic_file, ...]) | A sender that POSTs a notice to an ntfy topic.                            |
| [`read_topic`](#beaconry.channels.read_topic)(\*[, topic, topic_file])       | The ntfy topic: `topic`, else `$NTFY_TOPIC`, else read from `topic_file`. |

### beaconry.channels.correspond_sender(ref='ntfy:')

A sender that delivers through `correspond.send(ref, ...)`.

`ref` is a correspond conversation reference (`"ntfy:"` for its configured
topic, an Apprise URL reference, …). correspond is imported on first send.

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
