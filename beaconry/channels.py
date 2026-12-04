"""Delivery channels: callables that take a :class:`~beaconry.model.Notice` and send it.

A sender is any ``Callable[[Notice], tuple[bool, str]]``: it returns whether delivery
worked and, if not, why. It may carry a ``channel`` attribute (its name in the
history) and a ``secrets()`` method (literal values to scrub from what is recorded, such
as the ntfy topic).

- :func:`ntfy_sender` posts to an ntfy topic with the standard library alone.
- :func:`correspond_sender` sends through the ``correspond`` package (ntfy, and some 150
  services through Apprise), installed with ``pip install beaconry[correspond]``.
"""

from __future__ import annotations

import os
import urllib.request
from collections.abc import Callable

from beaconry.model import Notice

Sender = Callable[[Notice], "tuple[bool, str]"]


def _ascii(s: str) -> str:
    """HTTP header values are latin-1: keep them ASCII so a header can never fail to encode."""
    return s.encode("ascii", "ignore").decode()


def read_topic(*, topic: str | None = None, topic_file=None) -> str:
    """The ntfy topic: ``topic``, else ``$NTFY_TOPIC``, else read from ``topic_file``.

    ``topic_file`` holds either a ``NTFY_TOPIC=<topic>`` line (an env file) or the bare
    topic on its first line. Returns ``""`` when none is configured.
    """
    if topic:
        return topic
    if os.environ.get("NTFY_TOPIC"):
        return os.environ["NTFY_TOPIC"]
    if not topic_file:
        return ""
    try:
        with open(os.path.expanduser(str(topic_file))) as f:
            lines = [
                ln.strip() for ln in f if ln.strip() and not ln.lstrip().startswith("#")
            ]
    except OSError:
        return ""
    for ln in lines:
        if ln.startswith("NTFY_TOPIC="):
            return ln.split("=", 1)[1].strip().strip("'\"")
    return lines[0] if lines and "=" not in lines[0] else ""


def ntfy_sender(
    *,
    topic: str | None = None,
    topic_file=None,
    base_url: str | None = None,
    timeout: float = 20,
) -> Sender:
    """A sender that POSTs a notice to an ntfy topic.

    ``base_url`` defaults to ``$NTFY_URL``, else ``https://ntfy.sh``. The topic is
    resolved at each send (see :func:`read_topic`), so a topic file edited
    later is picked up. The title, priority and tags travel as ASCII headers (ntfy
    renders emoji from tags); the body is sent as UTF-8.
    """

    base_url = base_url or os.environ.get("NTFY_URL") or "https://ntfy.sh"

    def topic_now() -> str:
        return read_topic(topic=topic, topic_file=topic_file)

    def send(notice: Notice) -> tuple[bool, str]:
        t = topic_now()
        if not t:
            return False, "no ntfy topic configured"
        req = urllib.request.Request(
            f"{base_url.rstrip('/')}/{t}",
            data=notice.body.encode(),
            headers={
                "Title": _ascii(notice.title),
                "Priority": notice.priority or "default",
                "Tags": _ascii(",".join(notice.tags)),
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                resp.read()
            return True, ""
        except Exception as e:  # noqa: BLE001 - any failure is a failed delivery
            return False, f"{type(e).__name__}: {e}"

    send.channel = "ntfy"
    send.secrets = lambda: (topic_now(),)
    return send


#: beaconry's (ntfy-style) priorities, in correspond's vocabulary.
_CORRESPOND_PRIORITY = {
    "min": "low",
    "low": "low",
    "default": "normal",
    "high": "high",
    "max": "urgent",
    "urgent": "urgent",
}


def correspond_sender(ref: str = "ntfy:") -> Sender:
    """A sender that delivers through ``correspond.send(ref, ...)``.

    ``ref`` is a correspond conversation reference (``"ntfy:"`` for its configured
    topic, an Apprise URL reference, ...). correspond is imported on first send.
    """

    def send(notice: Notice) -> tuple[bool, str]:
        try:
            import correspond
        except ImportError:
            return False, "correspond is not installed: pip install beaconry[correspond]"
        try:
            r = correspond.send(
                ref,
                notice.body,
                title=notice.title,
                priority=_CORRESPOND_PRIORITY.get(notice.priority, "normal"),
            )
        except Exception as e:  # noqa: BLE001
            return False, f"{type(e).__name__}: {e}"
        return bool(r.ok), r.error or ""

    send.channel = f"correspond:{ref}"
    return send
