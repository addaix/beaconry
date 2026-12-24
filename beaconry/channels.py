"""Delivery channels: callables that take a :class:`~beaconry.model.Notice` and send it.

A sender is any ``Callable[[Notice], tuple[bool, str]]``: it returns whether delivery
worked and, if not, why. It may carry a ``channel`` attribute (its name in the
history) and a ``secrets()`` method (literal values to scrub from what is recorded, such
as the ntfy topic).

- :func:`notices_sender` sends through the ``notices`` facade (ntfy, Apple Reminders,
  macOS, Slack, ... routed by the notices settings). It is the default
  (:func:`default_sender`) and keeps the title and text off public relays unless
  ``reveal=True``.
- :func:`correspond_sender` sends through the ``correspond`` package (ntfy, and some 150
  services through Apprise), installed with ``pip install beaconry[correspond]``.
"""

from __future__ import annotations

from typing import Any
import errno
import os
import re
import stat
import sys
import uuid
from collections.abc import Callable

from beaconry.model import Notice

Sender = Callable[[Notice], "tuple[bool, str]"]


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
    # ntfy's numeric priorities, as an older notice may carry them
    "1": "min",
    "2": "low",
    "3": "normal",
    "4": "high",
    "5": "urgent",
}
#: Receipt statuses that mean the notice is out, or is held by the channel for its time.
#: ``deferred`` is not one: the facade sends those from ``notices tick``, which beaconry
#: does not run.
_NOTICES_DELIVERED = ("sent", "scheduled")
#: The channel settings (and inbox settings) whose resolved values are secrets.
_NOTICES_SECRET_KEYS = ("topic", "token")


#: The kinds that end an alert: with ``thread=True`` they withdraw its push. ``resolved``
#: is one issue fixed while others fail, so it only updates it; ``test`` is never threaded.
_ENDING_KINDS = ("recovered",)


def notices_id(notice: Notice, *, prefix: str = "beaconry", thread: bool = False) -> str:
    """A fresh notices id for one beaconry notice: ``<prefix>/<source>/<kind>/<ts>/<rand>``.

    beaconry decides when to speak (reminders, retries), so every send is a new notice
    to the facade, never a re-send its ledger would swallow as already delivered.

    >>> i = notices_id(Notice(source="box", kind="reminder", ts="2026-12-04T00:00:00Z"))
    >>> i.startswith("beaconry/box/reminder/2026-12-04T00:00:00Z/")
    True
    >>> notices_id(Notice(source="box")) != notices_id(Notice(source="box"))
    True

    With ``thread=True`` the id is the same for every notice of one source, so the facade
    treats them as one notice that is updated, and withdrawn when the alert ends:

    >>> a = notices_id(Notice(source="box", kind="alert"), prefix="b", thread=True)
    >>> a == notices_id(Notice(source="box", kind="reminder", ts="t"), prefix="b", thread=True)
    True
    >>> a != notices_id(Notice(source="web"), prefix="b", thread=True)
    True
    """
    if thread:
        return "/".join((prefix, "thread", notice.source or "-"))
    parts = (prefix, notice.source or "-", notice.kind, notice.ts or "-")
    return "/".join((*parts, uuid.uuid4().hex[:8]))


def to_notices_notice(
    notice: Notice,
    *,
    reveal: bool = False,
    prefix: str = "beaconry",
    thread: bool = False,
) -> Any:
    """The ``notices.Notice`` a beaconry :class:`~beaconry.model.Notice` becomes.

    The kind (``alert``, ``reminder``, ``resolved``, ...) is the notices ``kind`` and the
    source is the ``project`` (``beaconry:<source>``), so notices routes can match on them.
    """
    from notices import Notice as NoticesNotice

    return NoticesNotice(
        id=notices_id(notice, prefix=prefix, thread=thread),
        title=notice.title or f"{notice.source or 'beaconry'}: {notice.kind}",
        description=notice.body,
        urgency=_NOTICES_URGENCY.get(notice.priority, "normal"),
        kind=notice.kind,
        project=f"beaconry:{notice.source}" if notice.source else "beaconry",
        tags=tuple(notice.tags),
        reveal=reveal,
    )


def _is_out(receipt) -> bool:
    """Whether this copy says what was just sent. A failed update keeps the receipt of the
    copy already out, status and all, with the error beside it."""
    return receipt.status in _NOTICES_DELIVERED and not receipt.error


def _delivery(receipts) -> tuple[bool, str]:
    """``(ok, failures)`` from the facade's receipts: ok when any copy is out.

    ``failures`` describes the copies that are not out, also when ``ok`` (a partial
    delivery), so the caller can report them.
    """
    receipts = list(receipts or ())
    if not receipts:
        return False, "notices routed this notice to no channel"
    failures = "; ".join(
        f"{r.channel}: {r.error or ', '.join(r.notes) or r.status}"
        for r in receipts
        if not _is_out(r)
    )
    return any(map(_is_out, receipts)), failures


def _notices_secrets(nf) -> tuple[Any, ...]:
    """The resolved topics and tokens of a notifier's channels and inbox, and
    ``$NTFY_TOPIC`` (the default ntfy channel's topic): literal values to scrub.

    A reference that does not resolve is skipped; this never raises.
    """
    from notices.secrets import resolve

    sections = [*nf.settings.get("channels", {}).values(), nf.settings.get("inbox", {})]
    refs = [
        sec.get(k)
        for sec in sections
        if isinstance(sec, dict)
        for k in _NOTICES_SECRET_KEYS
    ]
    refs.append("env:NTFY_TOPIC")
    out = []
    for ref in refs:
        if not isinstance(ref, str) or not ref:
            continue
        try:
            value = resolve(ref, required=False)
        except Exception:  # noqa: BLE001 - a missing secret is nothing to scrub
            continue
        if value and value not in out:
            out.append(value)
    return tuple(out)


def _notices_settings_file():
    """The user's notices settings file, if there is one (``$NOTICES_HOME/config.toml``).

    ``None`` only when notices is not installed or the file is plainly absent: the deepest
    part of its path that exists is a folder. Raises when it cannot tell (a folder on the path
    denies access, notices cannot name the file) or when the path says a file was meant to be
    there (a link to nowhere at any level, such as ``$NOTICES_HOME`` on a folder not mounted
    yet; a file where a folder should be; a folder where the file should be): guessing "no
    file" would let ``$NTFY_TOPIC`` reveal the text while the user meant to have one.
    A relative ``$NOTICES_HOME`` raises too: it names another folder from each working
    directory (cron starts in ``/``). An absolute one that does not exist yet reads as no file,
    like the default folder on a fresh install: notices makes it on first use. ``os.stat`` is
    asked rather than ``Path.is_file``, which answers ``False`` on any ``OSError`` (Python 3.14
    and later).
    """
    try:
        from notices import config
    except ImportError:  # notices unusable: the sender reports it at send time
        return None
    path = config.config_path()
    if not path.is_absolute():
        raise NotADirectoryError(errno.ENOTDIR, "not an absolute folder", "NOTICES_HOME")
    try:
        mode = os.stat(path).st_mode
    except (FileNotFoundError, NotADirectoryError):
        deepest = next(p for p in (path, *path.parents) if os.path.lexists(p))
        if deepest == path or not os.path.isdir(deepest):
            raise  # a link to nowhere, or a file on the way: a file was meant to be there
        return None
    if not stat.S_ISREG(mode):
        raise IsADirectoryError(errno.EISDIR, "not a file", path.name)
    return path


def _env_topic() -> tuple[str, ...]:
    """``$NTFY_TOPIC`` as a literal to scrub, read without notices."""
    topic = os.environ.get("NTFY_TOPIC")
    return (topic,) if topic else ()


#: ntfy's public relay (host): a server ``$NTFY_URL`` names on it is not the user's own.
_PUBLIC_NTFY = "ntfy.sh"


#: A host as the socket layer resolves it: ASCII letters, digits, ``.``, ``-``, ``_``, or an
#: IPv6 literal.
_PLAIN_HOST = re.compile(r"[a-z0-9._-]+|\[[0-9a-f:.]+\]")


def _is_public_ntfy(url: str) -> bool:
    """Whether ``url`` may reach ntfy's public relay (``ntfy.sh`` or a subdomain).

    The host is read the way notices' HTTP call reads it (``urllib.request.Request``: it
    drops ``<...>`` and ``URL:``, and percent-decodes the host), then mapped as the socket
    layer maps it (IDNA: full-width letters, ``。`` and invisible characters fold away), and
    that mapped host is the one checked. A host that cannot be read counts as public: being
    wrong that way only hides the text, and so does any ``@`` before the path (userinfo, which
    urllib cannot send, and which a proxy may read differently) and an IPv6 address without
    brackets. Only the name is checked: an IP address of the relay, or a name that resolves to
    it (a DNS alias, ``/etc/hosts``, a search domain), is not recognised.
    """
    from urllib.request import Request

    try:
        host = Request(url.strip()).host or ""
        # userinfo: urllib cannot send it, and a proxy may cut the authority elsewhere
        # an @ before the first / counts even after ? or #: a proxy may cut the authority at /
        if "@" in host or "@" in url.strip().partition("//")[2].partition("/")[0]:
            return True
        if not host.startswith("["):
            if host.count(":") > 1:  # an IPv6 address without brackets
                return True
            host, _, port = host.partition(":")
            if port and not (port.isascii() and port.isdigit()):
                return True  # http.client refuses it: never judge by the cut
        elif "]" in host:
            host, _, port = host.partition("]")
            host += "]"
            if port and not (
                port[0] == ":" and port[1:].isascii() and port[1:].isdigit()
            ):
                return True  # the same: only a numeric port may follow the brackets
        folded = host.encode("idna").decode("ascii").lower().rstrip(".")
    except (ValueError, UnicodeError):  # unreadable: never assume it is the user's own
        return True
    if not _PLAIN_HOST.fullmatch(folded):
        return True
    return folded == _PUBLIC_NTFY or folded.endswith(f".{_PUBLIC_NTFY}")


def _load_settings(path) -> dict:
    """The settings file as a mapping, loaded once (raises when it cannot be used)."""
    from notices import config

    return config.load(path)


def _with_ntfy_server(settings: dict, url: str) -> dict:
    """``$NTFY_URL`` fills in the server of every ntfy channel (and of ``[inbox]``) that names none.

    It only fills in, never overrides: a channel with its own ``server`` keeps it, and an
    entry that is not a table is left for notices to reject at send. A server filled in this
    way is the user's own, so the channel is ``private`` unless it says otherwise; the public
    relay (``https://ntfy.sh``) never is. The implicit ``ntfy`` channel (no
    ``[channels.ntfy]``) is made explicit so it gets the server too.
    """
    url = url.strip()
    private = not _is_public_ntfy(url)
    channels = {"ntfy": {"plugin": "ntfy"}, **(settings.get("channels") or {})}
    for name, cfg in channels.items():
        if not isinstance(cfg, dict):
            continue
        if (cfg.get("plugin") or name) == "ntfy" and not cfg.get("server"):
            channels[name] = {
                **({"exposure": "private"} if private else {}),
                **cfg,
                "server": url,
            }
    inbox = settings.get("inbox")
    if isinstance(inbox, dict) and inbox.get("topic") and not inbox.get("server"):
        # the reply inbox is on the same server: its links go to the server the user named
        settings = {**settings, "inbox": {**inbox, "server": url}}
    return {**settings, "channels": channels}


def _failing_sender(error: Exception, *, where) -> Sender:
    """A sender for settings that cannot be used: every send fails, saying why."""
    # an OSError's text carries the full path (the home folder in it): say only its reason
    reason = getattr(error, "strerror", None) or error
    detail = f"notices settings {where}: {type(error).__name__}: {reason}"

    def send(notice: Notice) -> tuple[bool, str]:
        return False, detail

    send.channel = "notices"
    send.secrets = _env_topic
    return send


def default_sender(*, reveal: bool | None = None) -> Sender:
    """The sender used when ``send=`` is not given: :func:`notices_sender`.

    The settings are decided here, once: the notices settings file when it exists
    (``$NOTICES_HOME/config.toml``), else notices' default ``ntfy`` channel. Either way
    ``$NTFY_TOPIC`` is the ntfy topic where a channel names none (notices' own default), and
    ``$NTFY_URL`` (your own ntfy server) is the server where a ntfy channel names none, marked
    private so it shows the full text (not when it names the public ``https://ntfy.sh``).
    A settings file that cannot be loaded makes every send fail, saying why.

    ``reveal`` is whether a *public* relay shows the title and text. Without a settings file
    it defaults to on when ``$NTFY_TOPIC`` is set, as the plain ntfy POST always did. With a
    file it defaults to off: the file's channels may send to topics the env var never named.
    """
    # cannot tell whether a file exists: fail each send, not the tick
    try:
        path = _notices_settings_file()
    except Exception as e:  # noqa: BLE001
        named = (
            "$NOTICES_HOME"
            if os.environ.get("NOTICES_HOME")
            else "~/.local/share/notices and $HOME"
        )
        return _failing_sender(e, where=f"file (check {named})")
    if path is not None:
        try:
            settings = _load_settings(path)
        except Exception as e:  # noqa: BLE001 - a broken file fails each send, not the tick
            return _failing_sender(e, where=path.name)
        reveal = bool(reveal)
    else:
        settings = {}
        if reveal is None:
            reveal = bool(os.environ.get("NTFY_TOPIC"))
    url = os.environ.get("NTFY_URL")
    if url:
        settings = _with_ntfy_server(settings, url)
    return notices_sender(reveal=reveal, settings=settings)


#: How notices notes a copy that a channel could not withdraw: its receipt still reads
#: ``retracted`` (notices' ``_try_retract``), but the push stays on screen.
_CANNOT_WITHDRAW = "cannot withdraw"


def _withdrawn(receipt: Any) -> bool:
    """Whether a retract receipt took the push away (not merely marked it done, #14)."""
    return receipt.status == "retracted" and not any(
        _CANNOT_WITHDRAW in str(note) for note in (getattr(receipt, "notes", ()) or ())
    )


def notices_sender(
    *,
    notifier=None,
    settings=None,
    reveal: bool = False,
    id_prefix: str = "beaconry",
    thread: bool = False,
) -> Sender:
    """A sender that delivers through the ``notices`` facade.

    ``notifier`` is a ready ``notices.Notifier``; by default one is made on first send
    from ``settings`` (a path or mapping, see ``notices.config``; default: the notices
    settings file, else the ``ntfy`` channel with ``$NTFY_TOPIC``). The channels are the
    ones the notices routes pick for the notice's kind and source.

    ``reveal`` is whether a *public* relay (ntfy.sh) may show the title and text. It is
    off: a public relay then gets only a generic line, while private channels (Slack,
    Apple Reminders, macOS, a self-hosted ntfy with ``exposure = "private"``) get the full
    notice.

    ``thread=True`` makes one source's alert one notice for its whole life: a reminder
    *updates* the push already on the phone (so does ``resolved``, one issue fixed while
    others still fail), and a ``recovered`` notice *withdraws* it. Where nothing could be
    withdrawn (no push was sent, or a channel cannot retract) the recovery is pushed as a
    new notice, and a withdrawal that fails, or an update that reached no channel, is a
    failed delivery, so beaconry tries again (:func:`~beaconry.tick`: the same message at
    most every ``retry_minutes``).
    A ``test`` notice is never threaded, so it cannot overwrite a live alert. Limit: the
    notices routes judge a known id at its first send, so a time-of-day route is decided
    once per source until notices prunes the record. The id is then ``<prefix>/thread/<source>``,
    so two sources never share one, and the default notifier keeps its ledger in the
    shared notices ledger, since a withdrawal in a later run must find the push an
    earlier run sent (one record per source, reused, and pruned by notices). It is off by
    default: it changes what is seen on the phone.

    Without it, each beaconry notice is a new notices id (:func:`notices_id`), so a reminder arrives
    as a new push. beaconry's history is the record, so the
    default notifier keeps its ledger in memory: one file per beaconry notice in the
    shared notices ledger would never be pruned (beaconry never retracts). A copy the
    facade holds (a test run) is not a delivery; when some channels fail and others
    deliver, the failures are written to stderr. ``send.secrets()`` returns the resolved
    topics and tokens, so the scrubber keeps them out of what is sent and recorded.
    """
    made = []

    def get_notifier():
        if notifier is not None:
            return notifier
        if not made:
            from notices import Notifier

            made.append(Notifier(settings) if thread else Notifier(settings, ledger={}))
        return made[0]

    def send(notice: Notice) -> tuple[bool, str]:
        threaded = thread and notice.kind != "test"
        try:
            note = to_notices_notice(
                notice, reveal=reveal, prefix=id_prefix, thread=threaded
            )
        except ImportError as e:
            return False, (
                f"notices is not installed or cannot be imported ({e}): "
                "reinstall beaconry (notices is one of its dependencies)"
            )
        if threaded and notice.kind in _ENDING_KINDS:
            try:  # the alert is over: take its push away
                receipts = get_notifier().retract(note.id, reason=notice.kind)
            except Exception as e:  # noqa: BLE001 - a failed withdrawal is a failed delivery
                return False, f"{type(e).__name__}: {e}"
            if any(r.status == "withdrawing" for r in receipts):
                return False, "could not withdraw the push: " + "; ".join(
                    f"{r.channel}: {r.error or r.status}" for r in receipts
                )
            if receipts and all(_withdrawn(r) for r in receipts):
                return True, ""
            # nothing was out, or a channel cannot withdraw: say it as a new notice
            note = to_notices_notice(
                notice, reveal=reveal, prefix=id_prefix, thread=False
            )
        try:
            ok, failures = _delivery(get_notifier().send(note))
        except Exception as e:  # noqa: BLE001 - bad settings are a failed delivery
            return False, f"{type(e).__name__}: {e}"
        if ok and failures:
            print(f"beaconry: partly delivered; {failures}", file=sys.stderr, flush=True)
        return ok, "" if ok else failures

    def secrets() -> tuple[Any, ...]:
        try:
            return _notices_secrets(get_notifier())
        except Exception:  # noqa: BLE001 - settings that cannot be used: scrub what we can
            return _env_topic()

    send.channel = "notices"
    send.secrets = secrets
    return send
