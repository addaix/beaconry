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

| [`beaconry_home`](#beaconry.stores.beaconry_home)()                        | The data root: `$BEACONRY_HOME`, else `~/.local/share/beaconry`.                           |
|-----------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------|
| [`default_store`](#beaconry.stores.default_store)(kind)                    | The default store for `kind` (`"history"`, `"settings"` or `"state"`) under the data root. |
| [`json_store`](#beaconry.stores.json_store)(rootdir, \*[, atomic, ...]) | A `MutableMapping` of JSON-serialisable values stored as `<key>.json` files.               |
| [`process_lock`](#beaconry.stores.process_lock)(name)                     | Hold the lock `name` of the data root: one process at a time gets past it.                 |

### beaconry.stores.LOCK_WAIT_SECONDS *= 5.0*

How long to wait for another process’s change, which takes milliseconds.

### beaconry.stores.beaconry_home()

The data root: `$BEACONRY_HOME`, else `~/.local/share/beaconry`.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### beaconry.stores.default_store(kind)

The default store for `kind` (`"history"`, `"settings"` or `"state"`) under
the data root. On a full disk the state is written in place: a monitor that cannot save
it would send the same alert at every run.

* **Return type:**
  [`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.stores.json_store(rootdir, `*`, atomic=True, in_place_if_full=False)

A `MutableMapping` of JSON-serialisable values stored as `<key>.json` files.

Keys may contain `/` (subfolders are created on write). Files that are not
`.json` are ignored. A value is written beside its file, then renamed over it, so a
reader sees the old value or the new, never half of one. Only a file of another user or
group, one in a folder the writer may not write in, one that is a mount point where the
writer runs, and one that is no regular file are written in place. A file that is there
and cannot be read or written is an `OSError`, not a missing key.

The file that replaces another keeps its mode, not its access control list, and the
hard links to the old one keep the old value. So does a container into which the file
alone is mounted: mount the folder.

`in_place_if_full=True` writes over the old value when there is no room for a second
copy: a write on a full disk can then still succeed. `atomic=False` writes every file
in place. A write in place that finds no room to grow leaves the old value, or no file
where there was none. One that is killed half way can leave a mixture; so can one on a
file system that needs new room to write over what is there.

* **Return type:**
  [`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### beaconry.stores.process_lock(name)

Hold the lock `name` of the data root: one process at a time gets past it.

A lock that cannot be had (no `fcntl`, a file system without locks, a holder that
does not let go) is reported and passed: losing a race is rare, and refusing every
change would be worse.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`None`](https://docs.python.org/3/builtins/constants.html#None)]
