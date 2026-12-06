"""Delivery channels: callables that take a :class:`~beaconry.model.Notice` and send it.

A sender is any ``Callable[[Notice], tuple[bool, str]]``: it returns whether delivery
worked and, if not, why. It may carry a ``channel`` attribute (its name in the
history) and a ``secrets()`` method (literal values to scrub from what is recorded, such
as the ntfy topic).

- :func:`ntfy_sender` posts to an ntfy topic with the standard library alone.
- :func:`correspond_sender` sends through the ``correspond`` package (ntfy, and some 150
  services through Apprise), installed with ``pip install beaconry[correspond]``.
- :func:`notices_sender` sends through the ``notices`` facade (ntfy, Apple Reminders,
  macOS, Slack, ... routed by the notices settings), installed with
  ``pip install beaconry[notices]`` (Python 3.11+). Unlike :func:`ntfy_sender`, it keeps
  the title and text off public relays unless ``reveal=True``.
"""

from __future__ import annotations

import os
import urllib.request
import uuid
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


#: beaconry's (ntfy-style) priorities, in the notices urgency scale.
_NOTICES_URGENCY = {
    "min": "min",
    "low": "low",
    "default": "normal",
    "high": "high",
    "max": "urgent",
    "urgent": "urgent",
}
#: Receipt statuses that mean the notice is out, or will go out at its time.
_NOTICES_DELIVERED = ("sent", "scheduled", "deferred")


def notices_id(notice: Notice, *, prefix: str = "beaconry") -> str:
    """A fresh notices id for one beaconry notice: ``<prefix>/<source>/<kind>/<ts>/<rand>``.

    beaconry decides when to speak (reminders, retries), so every send is a new notice
    to the facade, never a re-send its ledger would swallow as already delivered.

    >>> i = notices_id(Notice(source="box", kind="reminder", ts="2026-12-04T00:00:00Z"))
    >>> i.startswith("beaconry/box/reminder/2026-12-04T00:00:00Z/")
    True
    >>> notices_id(Notice(source="box")) != notices_id(Notice(source="box"))
    True
    """
    parts = (prefix, notice.source or "-", notice.kind, notice.ts or "-")
    return "/".join((*parts, uuid.uuid4().hex[:8]))


def to_notices_notice(notice: Notice, *, reveal: bool = False, prefix: str = "beaconry"):
    """The ``notices.Notice`` a beaconry :class:`~beaconry.model.Notice` becomes.

    The kind (``alert``, ``reminder``, ``resolved``, ...) is the notices ``kind`` and the
    source is the ``project`` (``beaconry:<source>``), so notices routes can match on them.
    """
    from notices import Notice as NoticesNotice

    return NoticesNotice(
        id=notices_id(notice, prefix=prefix),
        title=notice.title or f"{notice.source or 'beaconry'}: {notice.kind}",
        description=notice.body,
        urgency=_NOTICES_URGENCY.get(notice.priority, "normal"),
        kind=notice.kind,
        project=f"beaconry:{notice.source}" if notice.source else "beaconry",
        tags=tuple(notice.tags),
        reveal=reveal,
    )


def _delivery(receipts) -> tuple[bool, str]:
    """``(ok, error)`` from the facade's receipts: ok when any copy is out (or due)."""
    receipts = list(receipts or ())
    if not receipts:
        return False, "notices routed this notice to no channel"
    if any(r.status in _NOTICES_DELIVERED for r in receipts):
        return True, ""
    return False, "; ".join(
        f"{r.channel}: {r.error or ', '.join(r.notes) or r.status}" for r in receipts
    )


def notices_sender(
    *,
    notifier=None,
    settings=None,
    reveal: bool = False,
    id_prefix: str = "beaconry",
) -> Sender:
    """A sender that delivers through the ``notices`` facade (``beaconry[notices]``).

    ``notifier`` is a ready ``notices.Notifier``; by default one is made on first send
    from ``settings`` (a path or mapping, see ``notices.config``; default: the notices
    settings file, else the ``ntfy`` channel with ``$NTFY_TOPIC``). The channels are the
    ones the notices routes pick for the notice's kind and source.

    ``reveal`` is whether a *public* relay (ntfy.sh) may show the title and text. It is
    off: a public relay then gets only a generic line, while private channels (Slack,
    Apple Reminders, macOS, a self-hosted ntfy with ``exposure = "private"``) get the full
    notice. :func:`ntfy_sender`, the default ``send=``, still sends everything as before.

    Each beaconry notice is a new notices id (:func:`notices_id`), so a reminder arrives
    as a new push, as with :func:`ntfy_sender`. A copy the facade holds (a test run) is
    not a delivery.
    """
    made = []

    def get_notifier():
        if notifier is not None:
            return notifier
        if not made:
            from notices import Notifier

            made.append(Notifier(settings))
        return made[0]

    def send(notice: Notice) -> tuple[bool, str]:
        try:
            note = to_notices_notice(notice, reveal=reveal, prefix=id_prefix)
        except ImportError:
            return False, "notices is not installed: pip install beaconry[notices]"
        try:
            return _delivery(get_notifier().send(note))
        except Exception as e:  # noqa: BLE001 - bad settings are a failed delivery
            return False, f"{type(e).__name__}: {e}"

    send.channel = "notices"
    return send
