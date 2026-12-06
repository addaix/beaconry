"""Evidence gathered when a notice is due: what an agent will want to read about it.

A gatherer is any ``Callable[[list[Check]], dict]``, called with the failing checks
only when a notice is about to be sent. The checks themselves (value, detail, remedy)
already travel in the notice; :func:`gather_default` adds the recent journal of every
system unit a check names in ``evidence_units``. Off Linux, or where ``journalctl`` is
missing, it gathers nothing rather than failing.
"""

from __future__ import annotations

from typing import Any
import shutil
import subprocess
import sys
from collections.abc import Iterable

from beaconry.model import Check


def journal(
    unit: str, *, lines: int = 50, since: str = "30 min ago", timeout: float = 15
) -> str | None:
    """The last ``lines`` journal lines of ``unit`` since ``since``, or ``None`` off systemd."""
    if not sys.platform.startswith("linux") or shutil.which("journalctl") is None:
        return None
    cmd = [
        "journalctl",
        "-u",
        unit,
        "-n",
        str(lines),
        "--since",
        since,
        "--no-pager",
        "-q",
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"(journalctl failed: {type(e).__name__})"
    return (
        r.stdout
        if r.returncode == 0
        else f"(journalctl exited {r.returncode}: {r.stderr.strip()})"
    )


def gather_default(
    checks: Iterable[Any], *, lines: int = 50, since: str = "30 min ago"
) -> dict[str, Any]:
    """``{"journal": {unit: text}}`` for the units the ``checks`` name, or ``{}``."""
    units: list[str] = []
    for c in checks:
        for u in Check.from_mapping(c).evidence_units:
            if u not in units:
                units.append(u)
    logs = {u: journal(u, lines=lines, since=since) for u in units}
    logs = {u: text for u, text in logs.items() if text is not None}
    return {"journal": logs} if logs else {}
