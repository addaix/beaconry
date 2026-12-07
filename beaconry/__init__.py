"""beaconry: monitoring notifications that remember what they said, and why.

A monitor runs its checks and hands them to :func:`tick`. beaconry decides whether that
is news by one policy over three levels (info never pushes; needs-action pushes once,
grouped, with slow reminders and a resolved notice; critical repeats on every run until
it clears or is acknowledged), with hysteresis, a flap guard and retry backoff. It
gathers evidence, scrubs secrets, sends the notice, and records it, with its delivery
outcome, in a history an agent can read in one call (``beaconry latest <source> --json``).

How a source alerts is data (:mod:`beaconry.settings`): a monitor declares its knobs
(:func:`declare`, :func:`knob`), and an agent tunes them (:func:`set_knob`), silences a
check for a while (:func:`silence`), acknowledges a critical one (:func:`ack`), and
reads who changed what (:func:`audit`).

>>> from beaconry import Check, tick
>>> sent = []
>>> n = tick(
...     [Check("disk", "Disk /", "crit", "95% used", remedy="free some space")],
...     source="box", history={}, state_store={},
...     send=lambda notice: (sent.append(notice.title) or True, ""),
... )
>>> n.title, n.delivery["ok"], sent
('box CRITICAL: Disk /', True, ['box CRITICAL: Disk /'])
"""

from beaconry.channels import (
    correspond_sender,
    default_sender,
    notices_sender,
    ntfy_sender,
)
from beaconry.evaluate import (
    Decision,
    alert_part,
    evaluate,
    parse_state,
    signature,
)
from beaconry.evidence import gather_default, journal
from beaconry.history import History
from beaconry.model import (
    CRIT,
    CRITICAL,
    INFO,
    LEVELS,
    NEEDS_ACTION,
    NOTICE_KINDS,
    OK,
    WARN,
    Check,
    Notice,
    Policy,
    default_level,
    notice_level,
    resolve_policy,
)
from beaconry.monitor import adopt_state, notify, send_test, tick
from beaconry.scrub import scrub
from beaconry.settings import (
    ack,
    audit,
    declare,
    knob,
    knobs,
    set_knob,
    silence,
    silences,
    source_policy,
    unsilence,
)
from beaconry.stores import beaconry_home, json_store

__all__ = [
    "CRIT",
    "CRITICAL",
    "INFO",
    "LEVELS",
    "NEEDS_ACTION",
    "Check",
    "Decision",
    "History",
    "NOTICE_KINDS",
    "Notice",
    "OK",
    "Policy",
    "WARN",
    "ack",
    "adopt_state",
    "alert_part",
    "audit",
    "beaconry_home",
    "correspond_sender",
    "declare",
    "default_level",
    "evaluate",
    "gather_default",
    "journal",
    "json_store",
    "knob",
    "knobs",
    "notice_level",
    "notify",
    "default_sender",
    "notices_sender",
    "ntfy_sender",
    "parse_state",
    "resolve_policy",
    "scrub",
    "send_test",
    "set_knob",
    "signature",
    "silence",
    "silences",
    "source_policy",
    "tick",
    "unsilence",
]
