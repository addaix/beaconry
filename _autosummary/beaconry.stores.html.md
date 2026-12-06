# beaconry.stores

Where beaconry keeps its data by default: JSON files under one data root.

The root is `$BEACONRY_HOME` if set, else `~/.local/share/beaconry`. Each kind of
data has its own folder (`history/`, `state/`), addressed through a `dol`
`MutableMapping` whose keys are `/`-separated relative paths without the `.json`
extension. Any other `MutableMapping` (a dict in tests, an S3 store later) can stand in
wherever a store is taken.

### Functions

| [`beaconry_home`](#beaconry.stores.beaconry_home)()     | The data root: `$BEACONRY_HOME`, else `~/.local/share/beaconry`.             |
|----------------------------------------------------------------------|------------------------------------------------------------------------------|
| [`default_store`](#beaconry.stores.default_store)(kind) | The default store for `kind` (`"history"` or `"state"`) under the data root. |
| [`json_store`](#beaconry.stores.json_store)(rootdir) | A `MutableMapping` of JSON-serialisable values stored as `<key>.json` files. |

### beaconry.stores.beaconry_home()

The data root: `$BEACONRY_HOME`, else `~/.local/share/beaconry`.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### beaconry.stores.default_store(kind)

The default store for `kind` (`"history"` or `"state"`) under the data root.

* **Return type:**
  [`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.stores.json_store(rootdir)

A `MutableMapping` of JSON-serialisable values stored as `<key>.json` files.

Keys may contain `/` (subfolders are created on write). Files that are not
`.json` are ignored.

* **Return type:**
  [`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]
