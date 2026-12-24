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
from collections.abc import Iterator, MutableMapping
from contextlib import contextmanager
from pathlib import Path

from beaconry.util import warn

_SUFFIX = ".json"


def beaconry_home() -> Path:
    """The data root: ``$BEACONRY_HOME``, else ``~/.local/share/beaconry``."""
    root = os.environ.get("BEACONRY_HOME")
    return (
        Path(root).expanduser() if root else Path.home() / ".local" / "share" / "beaconry"
    )


def json_store(rootdir: str | os.PathLike[str]) -> MutableMapping[str, Any]:
    """A ``MutableMapping`` of JSON-serialisable values stored as ``<key>.json`` files.

    Keys may contain ``/`` (subfolders are created on write). Files that are not
    ``.json`` are ignored.
    """
    from dol import JsonFiles, filt_iter, mk_dirs_if_missing, wrap_kvs

    os.makedirs(rootdir, exist_ok=True)
    store = mk_dirs_if_missing(JsonFiles(str(rootdir)))
    store = filt_iter(store, filt=lambda k: k.endswith(_SUFFIX))
    return wrap_kvs(
        store,
        key_encoder=lambda k: k.replace("/", os.sep) + _SUFFIX,
        key_decoder=lambda i: i[: -len(_SUFFIX)].replace(os.sep, "/"),
    )


def default_store(kind: str) -> MutableMapping[str, Any]:
    """The default store for ``kind`` (``"history"`` or ``"state"``) under the data root."""
    return json_store(beaconry_home() / kind)


@contextmanager
def process_lock(name: str) -> Iterator[None]:
    """Hold the lock ``name`` of the data root: one process at a time gets past it.

    A lock that cannot be had (no ``fcntl``, a file system without locks) is reported and
    passed: losing a race is rare, and refusing every change would be worse.
    """
    path = beaconry_home() / "locks" / f"{name}.lock"
    try:
        import fcntl

        path.parent.mkdir(parents=True, exist_ok=True)
        file = open(path, "a")
    except (ImportError, OSError) as e:
        warn(f"no lock on {name!r}, going on without: {type(e).__name__}: {e}")
        yield
        return
    with file:  # closing it releases the lock
        try:
            fcntl.flock(file, fcntl.LOCK_EX)
        except OSError as e:
            warn(f"no lock on {name!r}, going on without: {type(e).__name__}: {e}")
        yield
