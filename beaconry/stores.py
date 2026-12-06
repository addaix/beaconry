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
from collections.abc import MutableMapping
from pathlib import Path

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
