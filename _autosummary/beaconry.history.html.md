# beaconry.history

The history of every notice: what was sent, when, why, with what evidence.

A [`History`](#beaconry.history.History) wraps any `MutableMapping` (by default JSON files under
`~/.local/share/beaconry/history/`). Keys sort by time within a source:
`<source>/<YYYYmmddTHHMMSSZ>-<6 hex>`, so the newest notice is the largest key.

```pycon
>>> h = History({})
>>> nid = h.add(Notice(source="box", ts="2026-12-04T10:00:00Z", title="box: 1 issue(s)"))
>>> nid.startswith("box/20261204T100000Z-")
True
>>> h.latest("box").title
'box: 1 issue(s)'
>>> h.sources()
['box']
```

### Functions

| [`check_source`](#beaconry.history.check_source)(source)          | `source` if it is a valid source name (letters, digits, `_.-`), else raise.          |
|--------------------------------------------------------------------------------|--------------------------------------------------------------------------------------|
| [`parse_duration`](#beaconry.history.parse_duration)(text)          | Seconds in a duration like `"90s"`, `"30m"`, `"4h"`, `"2d"` or `"1w"`.               |
| [`parse_since`](#beaconry.history.parse_since)(since, \*[, now]) | An ISO-UTC lower bound from a duration (`"2d"`, `"6h"`), an ISO time, or a datetime. |

### Classes

| [`History`](#beaconry.history.History)([store])   | Notices, newest first, in a `MutableMapping` (default: JSON files on disk).   |
|---------------------------------------------------------------------|-------------------------------------------------------------------------------|

### *class* beaconry.history.History(store=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Notices, newest first, in a `MutableMapping` (default: JSON files on disk).

#### add(notice)

Record `notice` (a `Notice` or dict); return its new id.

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

### beaconry.history.check_source(source)

`source` if it is a valid source name (letters, digits, `_.-`), else raise.

```pycon
>>> check_source("tw")
'tw'
>>> check_source("a/b")
Traceback (most recent call last):
  ...
ValueError: invalid source name 'a/b': use letters, digits, '_', '.', '-'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### beaconry.history.parse_duration(text)

Seconds in a duration like `"90s"`, `"30m"`, `"4h"`, `"2d"` or `"1w"`.

```pycon
>>> parse_duration("4h"), parse_duration("1.5d")
(14400.0, 129600.0)
>>> parse_duration("soon")
Traceback (most recent call last):
  ...
ValueError: a duration looks like '30m', '4h', '2d' or '1w', not 'soon'
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

### beaconry.history.parse_since(since, `*`, now=None)

An ISO-UTC lower bound from a duration (`"2d"`, `"6h"`), an ISO time, or a datetime.

```pycon
>>> parse_since("2d", now=2 * 86400)
'1970-01-01T00:00:00Z'
>>> parse_since("2026-12-04T10:00:00Z")
'2026-12-04T10:00:00Z'
>>> parse_since("2026-12-04")
'2026-12-04T00:00:00Z'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)
