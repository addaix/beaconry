"""beaconry: monitoring notifications that remember what they said, and why.

A monitor runs its checks and hands them to :func:`tick`. beaconry decides whether that
is news (alert on change, reminders with backoff, resolved and recovered notices,
hysteresis against flapping, retry backoff on failed delivery), gathers evidence,
scrubs secrets, sends the notice, and records it, with its delivery outcome, in a
history an agent can read in one call (``beaconry latest <source> --json``).

>>> from beaconry import Check, tick
>>> sent = []
>>> n = tick(
...     [Check("disk", "Disk /", "crit", "95% used", remedy="free some space")],
...     source="box", history={}, state_store={},
...     send=lambda notice: (sent.append(notice.title) or True, ""),
... )
>>> n.title, n.delivery["ok"], sent
('box: 1 issue(s)', True, ['box: 1 issue(s)'])
"""

from beaconry.channels import correspond_sender, ntfy_sender
from beaconry.evaluate import Decision, alert_part, evaluate, parse_state, signature
from beaconry.evidence import gather_default, journal
from beaconry.history import History
from beaconry.model import (
    CRIT,
    NOTICE_KINDS,
    OK,
    WARN,
    Check,
    Notice,
    Policy,
    resolve_policy,
)
from beaconry.monitor import adopt_state, notify, send_test, tick
from beaconry.scrub import scrub
from beaconry.stores import beaconry_home, json_store

__all__ = [
    "CRIT",
    "Check",
    "Decision",
    "History",
    "NOTICE_KINDS",
    "Notice",
    "OK",
    "Policy",
    "WARN",
    "adopt_state",
    "alert_part",
    "beaconry_home",
    "correspond_sender",
    "evaluate",
    "gather_default",
    "journal",
    "json_store",
    "notify",
    "ntfy_sender",
    "parse_state",
    "resolve_policy",
    "scrub",
    "send_test",
    "signature",
    "tick",
]
