"""What several modules share: the one time format of every record, and the warning line."""

from __future__ import annotations

import sys
from datetime import datetime, timezone


def iso_utc(ts: float) -> str:
    """An epoch time as ISO-8601 UTC with a ``Z``.

    >>> iso_utc(0)
    '1970-01-01T00:00:00Z'
    """
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def warn(msg: str) -> None:
    """Say on stderr that something went wrong without stopping the monitor."""
    print(f"beaconry: {msg}", file=sys.stderr, flush=True)
