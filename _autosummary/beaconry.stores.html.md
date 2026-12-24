# beaconry.stores

Where beaconry keeps its data by default: JSON files under one data root.

The root is `$BEACONRY_HOME` if set, else `~/.local/share/beaconry`. Each kind of
data has its own folder (`history/`, `state/`), addressed through a `dol`
`MutableMapping` whose keys are `/`-separated relative paths without the `.json`
extension. Any other `MutableMapping` (a dict in tests, an S3 store later) can stand in
wherever a store is taken.

### Module Attributes

| [`LOCK_WAIT_SECONDS`](#beaconry.stores.LOCK_WAIT_SECONDS)   | How long to wait for another process's change, which takes milliseconds.   |
|----------------------------------------------------------------------|----------------------------------------------------------------------------|

### Functions

| [`beaconry_home`](#beaconry.stores.beaconry_home)()     | The data root: `$BEACONRY_HOME`, else `~/.local/share/beaconry`.             |
|----------------------------------------------------------------------|------------------------------------------------------------------------------|
| [`default_store`](#beaconry.stores.default_store)(kind) | The default store for `kind` (`"history"` or `"state"`) under the data root. |
| [`json_store`](#beaconry.stores.json_store)(rootdir) | A `MutableMapping` of JSON-serialisable values stored as `<key>.json` files. |
| [`process_lock`](#beaconry.stores.process_lock)(name)  | Hold the lock `name` of the data root: one process at a time gets past it.   |

### beaconry.stores.LOCK_WAIT_SECONDS *= 5.0*

How long to wait for another process’s change, which takes milliseconds.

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

### beaconry.stores.process_lock(name)

Hold the lock `name` of the data root: one process at a time gets past it.

A lock that cannot be had (no `fcntl`, a file system without locks, a holder that
does not let go) is reported and passed: losing a race is rare, and refusing every
change would be worse.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`None`](https://docs.python.org/3/builtins/constants.html#None)]
