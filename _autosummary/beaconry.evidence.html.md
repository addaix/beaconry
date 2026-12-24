# beaconry.evidence

Evidence gathered when a notice is due: what an agent will want to read about it.

A gatherer is any `Callable[[list[Check]], dict]`, called with the failing checks
only when a notice is about to be sent. The checks themselves (value, detail, remedy)
already travel in the notice; [`gather_default()`](#beaconry.evidence.gather_default) adds the recent journal of every
system unit a check names in `evidence_units`. Off Linux, or where `journalctl` is
missing, it gathers nothing rather than failing.

### Functions

| [`gather_default`](#beaconry.evidence.gather_default)(checks, \*[, lines, since])   | `{"journal": {unit: text}}` for the units the `checks` name, or `{}`.          |
|-----------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------|
| [`journal`](#beaconry.evidence.journal)(unit, \*[, lines, since, timeout])   | The last `lines` journal lines of `unit` since `since`, or `None` off systemd. |

### beaconry.evidence.gather_default(checks, `*`, lines=50, since='30 min ago')

`{"journal": {unit: text}}` for the units the `checks` name, or `{}`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.evidence.journal(unit, `*`, lines=50, since='30 min ago', timeout=15)

The last `lines` journal lines of `unit` since `since`, or `None` off systemd.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)
