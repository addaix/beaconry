"""Where beaconry keeps its data by default: JSON files under one data root.

The root is ``$BEACONRY_HOME`` if set, else ``~/.local/share/beaconry``. Each kind of
data has its own folder (``history/``, ``state/``), addressed through a ``dol``
``MutableMapping`` whose keys are ``/``-separated relative paths without the ``.json``
extension. Any other ``MutableMapping`` (a dict in tests, an S3 store later) can stand in
wherever a store is taken.
"""

from __future__ import annotations

from typing import Any
import errno
import os
import stat
import sys
import time
from collections.abc import Collection, Iterator, MutableMapping
from contextlib import contextmanager, suppress
from functools import partial
from pathlib import Path

from beaconry.util import warn

_SUFFIX = ".json"
#: What a write beside the file fails with where one in place may succeed: the file is a
#: mount point, or the folder takes no new file though its mode says so (AppArmor, chattr).
_NOT_BESIDE = (errno.EBUSY, errno.EACCES, errno.EPERM)
#: What a write beside the file fails with when there is no room for a second copy.
_NO_ROOM = (errno.ENOSPC, errno.EDQUOT)


def beaconry_home() -> Path:
    """The data root: ``$BEACONRY_HOME``, else ``~/.local/share/beaconry``."""
    root = os.environ.get("BEACONRY_HOME")
    return (
        Path(root).expanduser() if root else Path.home() / ".local" / "share" / "beaconry"
    )


def json_store(
    rootdir: str | os.PathLike[str],
    *,
    atomic: bool = True,
    in_place_if_full: bool = False,
) -> MutableMapping[str, Any]:
    """A ``MutableMapping`` of JSON-serialisable values stored as ``<key>.json`` files.

    Keys may contain ``/`` (subfolders are created on write). Files that are not
    ``.json`` are ignored. A value is written beside its file, then renamed over it, so a
    reader sees the old value or the new, never half of one. Only a file of another user or
    group, one in a folder the writer may not write in, one that is a mount point where the
    writer runs, and one that is no regular file are written in place. A file that is there
    and cannot be read or written is an ``OSError``, not a missing key.

    The file that replaces another keeps its mode, not its access control list, and the
    hard links to the old one keep the old value. So does a container into which the file
    alone is mounted: mount the folder.

    ``in_place_if_full=True`` writes over the old value when there is no room for a second
    copy: a write on a full disk can then still succeed. ``atomic=False`` writes every file
    in place. A write in place that finds no room to grow leaves the old value, or no file
    where there was none. One that is killed half way can leave a mixture; so can one on a
    file system that needs new room to write over what is there.
    """
    from dol import JsonFiles, filt_iter, mk_dirs_if_missing, wrap_kvs

    os.makedirs(rootdir, exist_ok=True)
    in_place_on = (*_NOT_BESIDE, *(_NO_ROOM if in_place_if_full else ()))
    write = partial(_write_file, in_place_on=in_place_on) if atomic else _write_in_place
    files = JsonFiles(str(rootdir), write_func=write, strict_key_errors=True)
    store = mk_dirs_if_missing(files)
    store = filt_iter(store, filt=lambda k: k.endswith(_SUFFIX))
    return wrap_kvs(
        store,
        key_encoder=lambda k: k.replace("/", os.sep) + _SUFFIX,
        key_decoder=lambda i: i[: -len(_SUFFIX)].replace(os.sep, "/"),
    )


def _write_file(path: str, data: bytes, *, in_place_on: Collection[int]) -> None:
    """Write ``data`` beside ``path`` and rename it over, or in place when that would take
    the file from its owner, the folder takes no new file, or it fails with an error number
    of ``in_place_on``."""
    from dol.atomic import atomic_write

    if _may_replace(path):
        try:
            return atomic_write(path, data)
        except OSError as e:
            if e.errno not in in_place_on:
                raise
    _write_in_place(path, data)


def _write_in_place(path: str, data: bytes) -> None:
    """Write ``data`` over what ``path`` holds, what needs new room first: when there is
    none, the old value is still whole."""
    first = not os.path.exists(path)
    with open(path, "wb", buffering=0, opener=_open_untruncated) as file:
        old = os.fstat(file.fileno())
        if not stat.S_ISREG(old.st_mode):  # a pipe or a device has no old value
            return _write_all(file, data)
        try:
            file.seek(old.st_size)
            _write_all(file, data[old.st_size :])
        except BaseException:
            file.truncate(old.st_size)
            if first and not old.st_size:  # else another process made it meanwhile
                _remove_if_still(path, old)
            raise
        file.seek(0)
        _write_all(file, data[: old.st_size])
        file.truncate(len(data))


def _open_untruncated(path: str, flags: int) -> int:
    return os.open(path, flags & ~os.O_TRUNC, 0o666)


def _write_all(file, data: bytes) -> None:
    """Write all of ``data`` to an unbuffered ``file``, which may take it in parts."""
    rest = memoryview(data)
    while rest:
        rest = rest[file.write(rest) :]


def _remove_if_still(path: str, file: os.stat_result) -> None:
    """Remove the empty ``file`` made at ``path``, unless another one took its place."""
    with suppress(OSError):
        if os.path.samestat(os.stat(path), file):
            os.unlink(os.path.realpath(path))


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
    if not stat.S_ISREG(file.st_mode):  # a link to a device, say
        return False
    folder = os.path.dirname(os.path.realpath(path))
    of_folder = os.stat(folder)
    inherits = sys.platform == "darwin" or of_folder.st_mode & stat.S_ISGID
    group = of_folder.st_gid if inherits else os.getegid()
    same_owner = (file.st_uid, file.st_gid) == (os.geteuid(), group)
    return same_owner and os.access(folder, os.W_OK | os.X_OK)


def default_store(kind: str) -> MutableMapping[str, Any]:
    """The default store for ``kind`` (``"history"``, ``"settings"`` or ``"state"``) under
    the data root. On a full disk the state is written in place: a monitor that cannot save
    it would send the same alert at every run."""
    return json_store(beaconry_home() / kind, in_place_if_full=kind == "state")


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
