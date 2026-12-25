"""Where beaconry keeps its data by default: JSON files under one data root.

The root is ``$BEACONRY_HOME`` if set, else ``~/.local/share/beaconry``. Each kind of
data has its own folder (``history/``, ``state/``), addressed through a ``dol``
``MutableMapping`` whose keys are ``/``-separated relative paths without the ``.json``
extension. Any other ``MutableMapping`` (a dict in tests, an S3 store later) can stand in
wherever a store is taken.
"""

from __future__ import annotations

from typing import Any
import os
import stat
import sys
import time
from collections.abc import Iterator, MutableMapping
from contextlib import contextmanager, suppress
from pathlib import Path

from beaconry.util import warn

_SUFFIX = ".json"


def beaconry_home() -> Path:
    """The data root: ``$BEACONRY_HOME``, else ``~/.local/share/beaconry``."""
    root = os.environ.get("BEACONRY_HOME")
    return (
        Path(root).expanduser() if root else Path.home() / ".local" / "share" / "beaconry"
    )


def json_store(
    rootdir: str | os.PathLike[str], *, atomic: bool = True
) -> MutableMapping[str, Any]:
    """A ``MutableMapping`` of JSON-serialisable values stored as ``<key>.json`` files.

    Keys may contain ``/`` (subfolders are created on write). Files that are not
    ``.json`` are ignored. A value is written beside its file, then renamed over it, so a
    reader sees the old value or the new, never half of one. Only a file of another user or
    group, or one in a folder the writer may not write in, is written in place. A file that
    is there and cannot be read or written is an ``OSError``, not a missing key.

    ``atomic=False`` writes every file in place, which needs no free space for a second
    copy: a write on a full disk can then still succeed.
    """
    from dol import JsonFiles, filt_iter, mk_dirs_if_missing, wrap_kvs

    os.makedirs(rootdir, exist_ok=True)
    write = _write_file if atomic else _write_in_place
    files = JsonFiles(str(rootdir), write_func=write, strict_key_errors=True)
    store = mk_dirs_if_missing(files)
    store = filt_iter(store, filt=lambda k: k.endswith(_SUFFIX))
    return wrap_kvs(
        store,
        key_encoder=lambda k: k.replace("/", os.sep) + _SUFFIX,
        key_decoder=lambda i: i[: -len(_SUFFIX)].replace(os.sep, "/"),
    )


def _write_file(path: str, data: bytes) -> None:
    """Write ``data`` beside ``path`` and rename it over, or in place when that would take
    the file from its owner or the folder takes no new file."""
    from dol.atomic import atomic_write

    if _may_replace(path):
        atomic_write(path, data)
    else:
        _write_in_place(path, data)


def _write_in_place(path: str, data: bytes) -> None:
    Path(path).write_bytes(data)


def _may_replace(path: str) -> bool:
    """Whether a new file can be made in place of ``path``, with the same owner and group.

    When root changes a setting, the file stays the monitor's user's.
    """
    if not hasattr(os, "geteuid"):
        return True
    try:
        file = os.stat(path)
    except FileNotFoundError:
        return True
    except OSError:  # not for this writer to see: writing in place says why
        return False
    folder = os.path.dirname(os.path.realpath(path))
    of_folder = os.stat(folder)
    inherits = sys.platform == "darwin" or of_folder.st_mode & stat.S_ISGID
    group = of_folder.st_gid if inherits else os.getegid()
    same_owner = (file.st_uid, file.st_gid) == (os.geteuid(), group)
    return same_owner and os.access(folder, os.W_OK | os.X_OK)


def default_store(kind: str) -> MutableMapping[str, Any]:
    """The default store for ``kind`` (``"history"``, ``"settings"`` or ``"state"``) under
    the data root. The state is written in place: a monitor that cannot save it on a full
    disk would send the same alert at every run."""
    return json_store(beaconry_home() / kind, atomic=kind != "state")


#: How long to wait for another process's change, which takes milliseconds.
LOCK_WAIT_SECONDS = 5.0


@contextmanager
def process_lock(name: str) -> Iterator[None]:
    """Hold the lock ``name`` of the data root: one process at a time gets past it.

    A lock that cannot be had (no ``fcntl``, a file system without locks, a holder that
    does not let go) is reported and passed: losing a race is rare, and refusing every
    change would be worse.
    """
    file = None
    try:
        file = _locked_file(beaconry_home() / "locks" / f"{name}.lock")
    except (ImportError, OSError) as e:
        warn(f"no lock on {name!r}, going on without: {type(e).__name__}: {e}")
    try:
        yield
    finally:
        if file is not None:
            import fcntl

            # Unlocked first: a child process may hold the file open too. The change is
            # made by now, so a failure here is not the caller's.
            with file, suppress(OSError):
                fcntl.flock(file, fcntl.LOCK_UN)


def _locked_file(path: Path):
    """``path`` opened and locked; ``OSError`` when it cannot be, or not soon enough."""
    import fcntl

    path.parent.mkdir(parents=True, exist_ok=True)
    # Reading is enough to lock it, and another user may own it.
    file = open(path) if path.exists() else open(path, "a")
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    try:
        while True:
            try:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return file
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.02)
    except BaseException:
        file.close()
        raise
