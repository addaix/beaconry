"""One monitoring step: evaluate, gather, scrub, send, record, persist.

:func:`tick` is the one call a monitor makes after running its checks. Every step is a
keyword argument with a working default:

======================  ==================================================================
``history=``            where notices are recorded (default: JSON files on disk)
``state_store=``        where the alert state lives, keyed by source (default: JSON files)
``send=``               how a notice is delivered (default: :func:`~beaconry.channels.ntfy_sender`)
``gather=``             what evidence is gathered (default: :func:`~beaconry.evidence.gather_default`)
``scrub=``              how secrets are removed (default: :func:`~beaconry.scrub.scrub`)
``policy=``             alert policy or settings data (default: :class:`~beaconry.model.Policy`)
======================  ==================================================================

Every notice that is due is recorded, with its delivery outcome, including failed
deliveries: the history is what an agent reads, and "the alert never arrived" is part
of the story.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, MutableMapping

from beaconry.evaluate import evaluate, iso_utc, parse_state
from beaconry.history import History, check_source
from beaconry.model import OK, Check, Notice


def _history(history) -> History:
    if history is None:
        return History()
    return history if isinstance(history, History) else History(history)


def _deliver(notice: Notice, send) -> dict:
    """Send ``notice``; the delivery record, whatever happened."""
    channel = getattr(send, "channel", getattr(send, "__name__", "custom"))
    try:
        ok, error = send(notice)
    except Exception as e:  # noqa: BLE001 - a broken channel is a failed delivery
        ok, error = False, f"{type(e).__name__}: {e}"
    return {
        "ok": bool(ok),
        "channel": str(channel),
        "error": "" if ok else str(error or ""),
    }


def _scrubbed(notice: Notice, *, scrub, send, secrets) -> Notice:
    sender_secrets = getattr(send, "secrets", None)
    literal = (*secrets, *(sender_secrets() if callable(sender_secrets) else ()))
    return Notice.from_mapping(scrub(notice.to_dict(), secrets=literal))


def _defaults(send, gather, scrub):
    if send is None:
        from beaconry.channels import ntfy_sender

        send = ntfy_sender()
    if gather is None:
        from beaconry.evidence import gather_default as gather
    if scrub is None:
        from beaconry.scrub import scrub
    return send, gather, scrub


def tick(
    checks: Iterable,
    *,
    source: str,
    history: History | MutableMapping | None = None,
    state_store: MutableMapping | None = None,
    send: Callable | None = None,
    gather: Callable | None = None,
    scrub: Callable | None = None,
    policy=None,
    now: float | None = None,
    secrets: Iterable[str] = (),
    label: str | None = None,
) -> Notice | None:
    """Evaluate ``checks`` for ``source``; send, record and return the notice due, if any.

    ``checks`` are :class:`~beaconry.model.Check` objects or check dicts. ``secrets``
    are literal values to scrub from the notice (the sender's own, such as the ntfy
    topic, are added). ``label`` names the source in titles (default: ``source``).
    """
    check_source(source)
    send, gather, scrub = _defaults(send, gather, scrub)
    if state_store is None:
        from beaconry.stores import default_store

        state_store = default_store("state")
    now = time.time() if now is None else now
    checks = [Check.from_mapping(c) for c in checks]

    decision = evaluate(
        checks,
        parse_state(state_store.get(source)),
        now=now,
        policy=policy,
        source=source,
        label=label,
    )
    notice = decision.notice
    if notice is None:
        state_store[source] = decision.on_sent
        return None

    try:
        notice.evidence = dict(gather([c for c in checks if c.status != OK]) or {})
    except Exception as e:  # noqa: BLE001 - missing evidence must not stop the alert
        notice.evidence = {"gather_error": f"{type(e).__name__}: {e}"}
    notice = _scrubbed(notice, scrub=scrub, send=send, secrets=tuple(secrets))
    notice.delivery = _deliver(notice, send)
    _history(history).add(notice)
    state_store[source] = (
        decision.on_sent if notice.delivery["ok"] else decision.on_failed
    )
    return notice


def send_test(
    source: str,
    *,
    history: History | MutableMapping | None = None,
    send: Callable | None = None,
    scrub: Callable | None = None,
    now: float | None = None,
    secrets: Iterable[str] = (),
    label: str | None = None,
) -> Notice:
    """Send and record a "monitoring is live" test notice for ``source``."""
    check_source(source)
    send, _, scrub = _defaults(send, lambda checks: {}, scrub)
    ts = iso_utc(time.time() if now is None else now)
    notice = Notice(
        source=source,
        ts=ts,
        kind="test",
        title=f"{label or source} monitor test",
        body=f"Monitoring is live at {ts}.",
        priority="default",
        tags=("white_check_mark",),
    )
    notice = _scrubbed(notice, scrub=scrub, send=send, secrets=tuple(secrets))
    notice.delivery = _deliver(notice, send)
    _history(history).add(notice)
    return notice
