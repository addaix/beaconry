"""One monitoring step: evaluate, gather, scrub, send, record, persist.

:func:`tick` is the one call a monitor makes after running its checks. Every step is a
keyword argument with a working default:

======================  ==================================================================
``history=``            where notices are recorded (default: JSON files on disk)
``state_store=``        where the alert state lives, keyed by source (default: JSON files)
``send=``               how a notice is delivered (default: :func:`~beaconry.channels.default_sender`: notices)
``gather=``             what evidence is gathered (default: :func:`~beaconry.evidence.gather_default`)
``scrub=``              how secrets are removed (default: :func:`~beaconry.scrub.scrub`)
``policy=``             alert policy or settings data, over the source's stored settings
``settings_store=``     the stored settings: policy overrides and silences (default: JSON
                        files, see :mod:`beaconry.settings`)
======================  ==================================================================

:func:`notify` (scrub, send, record) is the same last half on its own, for an alerter
that decides for itself when to speak; :func:`adopt_state` imports the state a monitor
kept before it moved onto beaconry.

Every notice that is due is recorded, with its delivery outcome, including failed
deliveries: the history is what an agent reads, and "the alert never arrived" is part
of the story.
"""

from __future__ import annotations

from typing import Any
import time
from collections.abc import Callable, Iterable, Mapping, MutableMapping
from contextlib import suppress
from functools import cache, partial

from beaconry import settings
from beaconry.evaluate import evaluate, parse_state, signature
from beaconry.history import History, check_source
from beaconry.model import OK, Check, Notice, Policy, resolve_policy
from beaconry.scrub import REDACTED
from beaconry.util import iso_utc, warn


def _history(history) -> History:
    if history is None:
        return History()
    return history if isinstance(history, History) else History(history)


def _deliver(notice: Notice, send) -> dict[str, Any]:
    """Send ``notice``; the delivery record, whatever happened.

    A sender may return ``(ok, error)`` or a bare ``ok``; only an exception or a false
    ``ok`` is a failed delivery.
    """
    channel = getattr(send, "channel", getattr(send, "__name__", "custom"))
    try:
        result = send(notice)
    except Exception as e:  # noqa: BLE001 - a broken channel is a failed delivery
        result = (False, f"{type(e).__name__}: {e}")
    ok, error = result if isinstance(result, tuple) else (result, "")
    return {
        "ok": bool(ok),
        "channel": str(channel),
        "error": "" if ok else str(error or "delivery failed"),
    }


def _literal_secrets(send, secrets) -> tuple[Any, ...]:
    sender_secrets = getattr(send, "secrets", None)
    return (*secrets, *(sender_secrets() if callable(sender_secrets) else ()))


def _defaults(send, gather, scrub):
    if send is None:
        from beaconry.channels import default_sender

        send = default_sender()
    if gather is None:
        from beaconry.evidence import gather_default as gather
    if scrub is None:
        from beaconry.scrub import scrub
    return send, gather, scrub


def notify(
    notice,
    *,
    send: Callable[..., Any] | None = None,
    history: History | MutableMapping[str, Any] | None = None,
    scrub: Callable[..., Any] | None = None,
    secrets: Iterable[str] = (),
) -> Notice:
    """Scrub, send and record one notice; return it with its ``id`` and ``delivery``.

    The building block for an alerter that decides for itself when to speak (one that
    does not go through :func:`tick`). The notice is recorded whether or not delivery
    worked; a failure to record is reported on stderr, never raised, since the notice
    may already have been delivered.
    """
    send, _, scrub = _defaults(send, False, scrub)
    literal = _literal_secrets(send, tuple(secrets))
    return _scrub_send_record(notice, send, history, scrub, literal)


def _scrub_send_record(notice, send, history, scrub, literal) -> Notice:
    """:func:`notify`, once the defaults and the ``literal`` secrets are known."""
    notice = Notice.from_mapping(
        scrub(Notice.from_mapping(notice).to_dict(), secrets=literal)
    )
    notice.delivery = scrub(_deliver(notice, send), secrets=literal)
    try:
        _history(history).add(notice)
    except Exception as e:  # noqa: BLE001
        warn(f"could not record the notice in the history: {type(e).__name__}: {e}")
    return notice


def read_state(state_store, source) -> dict[str, Any]:
    """The persisted state, or ``{}`` when it is missing or unreadable (a torn write)."""
    try:
        return parse_state(state_store.get(source))
    except Exception as e:  # noqa: BLE001 - a corrupt state costs one re-send, not the monitor
        warn(f"unreadable state for {source!r}, starting afresh: {type(e).__name__}: {e}")
        return {}


def _write_state(state_store, source, state) -> None:
    try:
        state_store[source] = state
    except Exception as e:  # noqa: BLE001 - a full disk must not stop the alert
        warn(f"could not save the state for {source!r}: {type(e).__name__}: {e}")


def _namer(scrub, secrets) -> Callable[[str], str]:
    """How the notices show a check key; ``[REDACTED]`` when ``scrub`` cannot say."""

    def name(key) -> str:
        try:
            shown = scrub({"key": key}, secrets=secrets)["key"]
        except Exception:  # noqa: BLE001 - the alert is out: the state must be saved
            shown = None
        return shown if isinstance(shown, str) else REDACTED

    return name


def _with_shown(state: dict[str, Any], name: Callable[[str], str]) -> dict[str, Any]:
    """``state``, saying under ``"shown"`` how its notices show each alerted check key that
    they do not show as it is.

    For whoever reads the state to name a check, knowing none of the secrets. A name given
    before stays when those of this run (in ``name``) hide nothing. Empty when all are shown
    as they are: a state without it does not say.
    """
    before = state.get("shown")
    before = before if isinstance(before, Mapping) else {}
    keys = [*(state.get("alerted") or ()), *(state.get("unanswered") or ())]
    shown = {k: before.get(k, k) if (new := name(k)) == k else new for k in keys}
    shown = {k: v for k, v in shown.items() if v != k}
    return {**state, "shown": shown}


def _with_names_kept(
    state: dict[str, Any], source, checks, name, *, due: bool, settings_store
) -> dict[str, Any]:
    """``state``, once the settings hold how the notices show the checks of this run and what
    the settings name checks by (:func:`beaconry.settings.keep_names`).

    Looked at when a notice is ``due``, or when these texts are not those of the last look
    (their hash is in ``"named"``): a quiet run then asks nobody for a secret. ``name()``
    gives the namer. The alert never depends on any of it.
    """
    told = [*(state.get("alerted") or ()), *(state.get("unanswered") or ())]
    keys = list(dict.fromkeys([*(c.key for c in checks), *told]))
    try:
        texts = settings.named_texts(source, store=settings_store)
    except Exception:  # noqa: BLE001 - reported when the settings were read
        return state
    looked = signature([*keys, "", *texts])
    if not due and state.get("named") == looked:
        return state
    try:
        show = name()
    except Exception:  # noqa: BLE001 - the sender cannot say its secrets: at another run
        return state
    try:
        settings.keep_names(source, show, keys=keys, texts=texts, store=settings_store)
    except Exception as e:  # noqa: BLE001 - reported once: no later quiet run tries again
        warn(f"could not keep the shown names of {source!r}: {type(e).__name__}")
    return {**state, "named": looked}


def _state_store(state_store):
    if state_store is None:
        from beaconry.stores import default_store

        return default_store("state")
    return state_store


def _stored_settings(
    settings_store, source, now
) -> tuple[Policy, list[Any], list[Any] | None]:
    """The source's stored policy, silences and acks; if unreadable the defaults, and
    ``None`` for the acks."""
    try:
        base = settings.source_policy(source, store=settings_store)
        active = settings.silences(source, store=settings_store, now=now)
        acks = settings.acks(source, store=settings_store)
    except Exception as e:  # noqa: BLE001 - broken settings must not stop the alert
        warn(
            f"unreadable settings for {source!r}, using the defaults: {type(e).__name__}: {e}"
        )
        return Policy(), [], None
    return base, active, acks


def tick(
    checks: Iterable[Any],
    *,
    source: str,
    history: History | MutableMapping[str, Any] | None = None,
    state_store: MutableMapping[str, Any] | None = None,
    send: Callable[..., Any] | None = None,
    gather: Callable[..., Any] | None = None,
    scrub: Callable[..., Any] | None = None,
    policy=None,
    settings_store: MutableMapping[str, Any] | None = None,
    now: float | None = None,
    secrets: Iterable[str] = (),
    label: str | None = None,
    level: Callable[..., Any] | None = None,
) -> Notice | None:
    """Evaluate ``checks`` for ``source``; send, record and return the notice due, if any.

    ``checks`` are :class:`~beaconry.model.Check` objects or check dicts. ``secrets``
    are literal values to scrub from the notice (the sender's own, such as the ntfy
    topic, are added). ``label`` names the source in titles (default: ``source``).
    ``level`` maps a failing check to info, needs-action or critical (default:
    :func:`~beaconry.model.default_level`: crit is critical, warn needs-action, unless
    the check sets its own ``level``).

    The policy is the code defaults, then the source's stored settings
    (:mod:`beaconry.settings`), then ``policy`` (a :class:`~beaconry.model.Policy`
    replaces both; settings data overrides only the fields it names). The source's
    active silences keep matching failing checks out of what is sent.
    """
    check_source(source)
    send, gather, scrub = _defaults(send, gather, scrub)
    # Asked once in a run, and only when needed.
    literal = cache(partial(_literal_secrets, send, tuple(secrets)))
    state_store = _state_store(state_store)
    now = time.time() if now is None else now
    checks = [Check.from_mapping(c) for c in checks]
    base, active, acks = _stored_settings(settings_store, source, now)

    decision = evaluate(
        checks,
        read_state(state_store, source),
        now=now,
        policy=resolve_policy(policy, source, base=base),
        source=source,
        label=label,
        silences=active,
        acks=acks,
        level=level,
    )
    keep_names = partial(
        _with_names_kept,
        source=source,
        checks=checks,
        name=lambda: _namer(scrub, literal()),
        settings_store=settings_store,
    )
    notice = decision.notice
    if notice is None:
        state = decision.on_sent
        if "shown" not in state and (state.get("alerted") or state.get("unanswered")):
            with suppress(Exception):  # nothing is due: the sender may fail another day
                state = _with_shown(state, _namer(scrub, literal()))
        _write_state(state_store, source, keep_names(state, due=False))
        return None

    try:
        about = {c["key"] for c in notice.checks}
        failing = [c for c in checks if c.status != OK and c.key in about]
        notice.evidence = dict(gather(failing) or {})
    except Exception as e:  # noqa: BLE001 - missing evidence must not stop the alert
        notice.evidence = {"gather_error": f"{type(e).__name__}: {e}"}
    notice = _scrub_send_record(notice, send, history, scrub, literal())
    state = decision.on_sent if notice.delivery["ok"] else decision.on_failed
    state = _with_shown(state, _namer(scrub, literal()))
    _write_state(state_store, source, keep_names(state, due=True))
    return notice


def adopt_state(
    raw,
    *,
    source: str,
    state_store: MutableMapping[str, Any] | None = None,
    replace: bool = False,
) -> dict[str, Any]:
    """Import a monitor's existing alert state (JSON or legacy one-line text) for ``source``.

    For a monitor moving onto beaconry: the state it kept (``raw``: file text, bytes or a
    dict) becomes the state :func:`tick` starts from, so the move does not re-send the
    alert that is already out. Does nothing when ``source`` already has a state, unless
    ``replace``. Returns the state now held.
    """
    check_source(source)
    state_store = _state_store(state_store)
    current = read_state(state_store, source)
    if current and not replace:
        return current
    state = parse_state(raw)
    for of_other_settings in ("acks_read", "named"):  # perhaps
        state.pop(of_other_settings, None)
    _write_state(state_store, source, state)
    return state


def send_test(
    source: str,
    *,
    history: History | MutableMapping[str, Any] | None = None,
    send: Callable[..., Any] | None = None,
    scrub: Callable[..., Any] | None = None,
    now: float | None = None,
    secrets: Iterable[str] = (),
    label: str | None = None,
) -> Notice:
    """Send and record a "monitoring is live" test notice for ``source``."""
    check_source(source)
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
    return notify(notice, send=send, history=history, scrub=scrub, secrets=secrets)
