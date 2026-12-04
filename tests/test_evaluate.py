"""Alert evaluation: alert on change, reminders with backoff, resolved, hysteresis, retries.

Each rule answers a failure mode seen in practice: the same alert every 10 minutes
because the dedupe signature carried a growing age; a disk flapping at its warn line; a
failed push silencing an alert; an upgrade from the one-line state re-pushing. Each test drives
:func:`beaconry.tick` with a fake sender and dict stores, so the whole loop is covered,
and a few call :func:`beaconry.evaluate` directly to pin that it is pure.
"""

from __future__ import annotations

import hashlib
from collections import namedtuple

import pytest

from beaconry import CRIT, OK, WARN, Check, Policy, evaluate, tick

T0 = 1_800_000_000
TICK = 600  # the cron runs every 10 minutes
HOUR = 3600
SOURCE = "web1"
LABEL = "web1 server"


@pytest.fixture
def alerts():
    """A fake channel and dict stores; ``run(checks, now=, policy=)`` is one cron tick."""
    sent: list[tuple[str, str, str]] = []
    result = {"ok": True}
    state_store: dict = {}
    history: dict = {}

    def send(notice):
        sent.append((notice.title, notice.body, notice.priority))
        return result["ok"], "" if result["ok"] else "ntfy down"

    def run(checks, *, now=T0, policy=None):
        return tick(
            checks,
            source=SOURCE,
            label=LABEL,
            now=now,
            policy=policy or Policy(),
            send=send,
            history=history,
            state_store=state_store,
            gather=lambda cs: {},
        )

    def state():
        return state_store[SOURCE]

    A = namedtuple("A", "run sent result state state_store history")
    return A(run, sent, result, state, state_store, history)


ONE_TICK = Policy(recover_ticks=1)


def _unshipped(age: str) -> Check:
    return Check(
        "main_vs_production", "Production vs main", CRIT, f"main unshipped for {age}"
    )


def _bad(value="91% used", status=CRIT):
    return [Check("disk", "Disk /", status, value, volatile=True)]


_OK_DISK = [Check("disk", "Disk /", OK, "10% used", volatile=True)]


# --------------------------------------------------------------------------- #
# Alert on change, reminders, resolved
# --------------------------------------------------------------------------- #


def test_a_growing_age_in_the_value_is_not_news(alerts):
    """The incident that motivated it: one push, not one every tick."""
    for i, age in enumerate(["10h59m", "11h09m", "11h19m", "11h29m"]):
        alerts.run([_unshipped(age)], now=T0 + i * TICK, policy=ONE_TICK)
    assert len(alerts.sent) == 1


def test_a_cause_overrides_the_rendered_value(alerts):
    mk = lambda v, cause: [Check("m", "Prod", CRIT, v, cause=cause)]
    alerts.run(mk("3 commits behind", "since deploy abc"), now=T0)
    alerts.run(mk("4 commits behind", "since deploy abc"), now=T0 + TICK)
    assert len(alerts.sent) == 1
    alerts.run(mk("1 commit behind", "since deploy def"), now=T0 + 2 * TICK)
    assert len(alerts.sent) == 2


def test_reminders_back_off(alerts):
    """6h, then 12h, then 24h, then every 24h: not a push every 6h forever."""
    bad = [_unshipped("1h")]
    sent_at = []
    for t in range(0, 80 * HOUR, TICK):
        before = len(alerts.sent)
        alerts.run(bad, now=T0 + t, policy=ONE_TICK)
        if len(alerts.sent) > before:
            sent_at.append(t // HOUR)
    assert sent_at == [0, 6, 18, 42, 66]
    assert "reminder" in alerts.sent[1][0]


def test_a_partial_recovery_is_announced_quietly(alerts):
    a = Check("disk", "Disk /", WARN, "85% used", volatile=True)
    b = _unshipped("2h")
    alerts.run([a, b], now=T0, policy=ONE_TICK)
    ok_disk = Check("disk", "Disk /", OK, "70% used", volatile=True)
    notice = alerts.run([ok_disk, b], now=T0 + TICK, policy=ONE_TICK)
    title, body, prio = alerts.sent[-1]
    assert len(alerts.sent) == 2
    assert title == "web1 server: 1 resolved, 1 still open" and prio == "low"
    assert "Disk /" in body
    assert notice.kind == "resolved"
    assert {c["key"] for c in notice.checks} == {"disk", "main_vs_production"}


def test_a_new_problem_with_a_resolved_one_is_a_normal_alert(alerts):
    a = Check("disk", "Disk /", WARN, "85% used", volatile=True)
    c = Check("tls", "TLS cert", WARN, "expires soon", cause="expiring")
    alerts.run([a], now=T0, policy=ONE_TICK)
    ok_disk = Check("disk", "Disk /", OK, "70%", volatile=True)
    alerts.run([ok_disk, c], now=T0 + TICK, policy=ONE_TICK)
    title, body, _ = alerts.sent[-1]
    assert title == "web1 server: 1 issue(s)" and "(resolved: Disk /)" in body


def test_reminder_count_resets_on_a_new_alert(alerts):
    alerts.run([_unshipped("1h")], now=T0, policy=ONE_TICK)
    alerts.run([_unshipped("7h")], now=T0 + 6 * HOUR, policy=ONE_TICK)  # reminder 1
    assert alerts.state()["reminders"] == 1
    more = [_unshipped("7h"), Check("x", "X", WARN, "broken")]
    alerts.run(more, now=T0 + 6 * HOUR + TICK, policy=ONE_TICK)
    assert alerts.state()["reminders"] == 0


# --------------------------------------------------------------------------- #
# A failed push is not a delivered alert
# --------------------------------------------------------------------------- #


def test_failed_push_is_not_recorded_as_delivered(alerts):
    alerts.result["ok"] = False
    alerts.run(_bad(), now=T0)
    assert len(alerts.sent) == 1 and "sig" not in alerts.state()
    alerts.result["ok"] = True
    alerts.run(_bad(), now=T0 + 31 * 60)  # a later tick retries instead of 6h silence
    assert len(alerts.sent) == 2 and alerts.state()["sig"] != "OK"


def test_delivered_alert_is_debounced(alerts):
    alerts.run(_bad(), now=T0)
    alerts.run(_bad(), now=T0 + 1)
    assert len(alerts.sent) == 1


def test_a_changing_value_does_not_repush_but_a_status_change_does(alerts):
    alerts.run(_bad("91% used", CRIT), now=T0)
    alerts.run(_bad("92% used", CRIT), now=T0 + 1)  # the disk grew: same problem
    assert len(alerts.sent) == 1
    alerts.run(_bad("85% used", WARN), now=T0 + 2)  # different status: a new message
    assert len(alerts.sent) == 2


def test_non_volatile_checks_still_repush_when_their_text_changes(alerts):
    """Only measurements are exempt: "1/5 broken" -> "5/5 broken" is news."""
    mk = lambda v: [Check("connector_discovery", "Connectors", CRIT, v)]
    alerts.run(mk("1/5 broken"), now=T0)
    alerts.run(mk("1/5 broken"), now=T0 + 1)
    assert len(alerts.sent) == 1
    alerts.run(mk("5/5 broken"), now=T0 + 2)
    assert len(alerts.sent) == 2


def test_renotify_after_the_window(alerts):
    alerts.run(_bad(), now=T0)
    alerts.run(_bad(), now=T0 + 7 * 3600)
    assert len(alerts.sent) == 2


def test_recovery_push_is_retried_until_delivered(alerts):
    alerts.run(_bad(), now=T0, policy=ONE_TICK)
    alerts.result["ok"] = False
    alerts.run(_OK_DISK, now=T0 + TICK, policy=ONE_TICK)
    assert alerts.sent[-1][0] == "web1 server recovered"
    assert alerts.state()["sig"] != "OK"  # still owed
    alerts.result["ok"] = True
    alerts.run(_OK_DISK, now=T0 + TICK + 31 * 60, policy=ONE_TICK)
    assert len(alerts.sent) == 3 and alerts.state()["sig"] == "OK"
    alerts.run(_OK_DISK, now=T0 + TICK + 41 * 60, policy=ONE_TICK)
    assert len(alerts.sent) == 3


# --------------------------------------------------------------------------- #
# Hysteresis and retry backoff
# --------------------------------------------------------------------------- #


def test_a_disk_flapping_at_its_warn_line_pushes_once(alerts):
    """WARN, OK, WARN, OK... must not re-alert and send "recovered" on every flip."""
    for i in range(12):
        checks = _bad("80% used", WARN) if i % 2 == 0 else _OK_DISK
        alerts.run(checks, now=T0 + i * TICK)
    assert [t for t, _, _ in alerts.sent] == ["web1 server: 1 issue(s)"]


def test_recovered_is_sent_only_after_recover_ticks_of_ok(alerts):
    alerts.run(_bad("80% used", WARN), now=T0)
    alerts.run(_OK_DISK, now=T0 + TICK)
    alerts.run(_OK_DISK, now=T0 + 2 * TICK)
    assert len(alerts.sent) == 1  # still held: OK for 2 ticks of the default 3
    notice = alerts.run(_OK_DISK, now=T0 + 3 * TICK)
    assert alerts.sent[-1][0] == "web1 server recovered" and alerts.state()["sig"] == "OK"
    assert notice.kind == "recovered" and [c["key"] for c in notice.checks] == ["disk"]
    alerts.run(_OK_DISK, now=T0 + 4 * TICK)
    assert len(alerts.sent) == 2


def test_a_new_problem_while_one_is_held_is_pushed_and_names_the_held_one(alerts):
    alerts.run(_bad("80% used", WARN), now=T0)
    swap = Check("swap", "Swap", WARN, "95% used")
    alerts.run(_OK_DISK + [swap], now=T0 + TICK)
    title, body, _ = alerts.sent[-1]
    assert len(alerts.sent) == 2 and "Swap" in body and "recovering: Disk /" in body


def test_a_failed_push_is_retried_at_most_every_retry_minutes(alerts):
    """No topic / ntfy down: one attempt per 30 min, not one per 10-minute tick."""
    alerts.result["ok"] = False
    for i in range(6):  # one hour of ticks
        alerts.run(_bad(), now=T0 + i * TICK)
    assert len(alerts.sent) == 2  # T0 and T0+30min
    assert "sig" not in alerts.state()


def test_a_different_alert_is_tried_at_once_despite_the_backoff(alerts):
    alerts.result["ok"] = False
    alerts.run(_bad("91% used", CRIT), now=T0)
    alerts.run(_bad("85% used", WARN), now=T0 + TICK)
    assert len(alerts.sent) == 2


def test_a_check_that_recovers_while_its_repush_fails_is_not_held_again(alerts):
    two = Policy(recover_ticks=2)
    swap = Check("swap", "Swap", WARN, "95% used")
    alerts.run(_bad("80% used", WARN) + [swap], now=T0, policy=two)
    alerts.result["ok"] = False
    for i in range(1, 4):  # disk OK long enough to drop; the push about it keeps failing
        alerts.run(_OK_DISK + [swap], now=T0 + i * TICK, policy=two)
    st = alerts.state()
    assert st["ok_streak"]["disk"] == 3 and st["attempt"]["sig"] != st["sig"]


def test_a_held_check_ahead_of_a_persisting_one_does_not_repush(alerts):
    """The signature is the SET of problems: run order must not move it."""
    procs = Check("claude", "Dev (claude) procs", WARN, "1574 MB", volatile=True)
    for i in range(10):  # the flapping disk runs BEFORE the check that stays bad
        disk = _bad("81% used", WARN) if i % 2 == 0 else _OK_DISK
        alerts.run(disk + [procs], now=T0 + i * TICK)
    assert len(alerts.sent) == 1


# --------------------------------------------------------------------------- #
# State from older versions and hand edits
# --------------------------------------------------------------------------- #


def test_the_legacy_one_line_state_is_read(alerts):
    sig = hashlib.sha256(b"disk:crit").hexdigest()[:16]
    alerts.state_store[SOURCE] = f"{sig} {T0}"
    alerts.run(_bad(), now=T0 + TICK)  # same alert as before the upgrade: no re-push
    assert alerts.sent == [] and alerts.state()["sig"] == sig


def test_the_legacy_state_is_adopted_with_hysteresis(alerts):
    """Upgrading mid-alert: no re-push, and the delivered checks are held on recovery."""
    procs = Check("claude", "Dev (claude) procs", WARN, "1574 MB", volatile=True)
    checks = _bad("81% used", WARN) + [procs]
    legacy = hashlib.sha256(b"disk:warn\nclaude:warn").hexdigest()[:16]  # old, unsorted
    alerts.state_store[SOURCE] = f"{legacy} {T0}"
    alerts.run(checks, now=T0 + TICK)
    assert alerts.sent == [] and set(alerts.state()["alerted"]) == {"disk", "claude"}
    alerts.run(_OK_DISK + [procs], now=T0 + 2 * TICK)  # disk is held, not news
    assert alerts.sent == []


def test_a_hand_edited_state_with_a_bad_ts_does_not_crash(alerts):
    alerts.state_store[SOURCE] = {"sig": "x", "ts": "soon", "reminders": "many"}
    alerts.run(_bad(), now=T0)
    assert len(alerts.sent) == 1


# --------------------------------------------------------------------------- #
# evaluate itself: pure, and the decision carries both next states
# --------------------------------------------------------------------------- #


def test_evaluate_does_not_mutate_its_input_state():
    state = {"sig": "x", "ts": T0, "alerted": {"disk": "disk:crit"}, "ok_streak": {}}
    snapshot = {k: (dict(v) if isinstance(v, dict) else v) for k, v in state.items()}
    evaluate(_OK_DISK, state, now=T0 + TICK, source=SOURCE)
    assert state == snapshot


def test_on_failed_records_the_attempt_and_on_sent_the_delivery():
    d = evaluate(_bad(), None, now=T0, source=SOURCE, label=LABEL)
    assert d.notice.title == "web1 server: 1 issue(s)" and d.notice.priority == "high"
    assert d.on_sent["sig"] == d.on_failed["attempt"]["sig"]
    assert "attempt" not in d.on_sent and "sig" not in d.on_failed


def test_checks_may_be_dicts_and_policy_settings_data():
    d = evaluate(
        [
            {
                "key": "disk",
                "label": "Disk /",
                "status": "warn",
                "value": "85%",
                "volatile": True,
            }
        ],
        None,
        now=T0,
        source="mac",
        policy={"sources": {"mac": {"recover_ticks": 1}}},
    )
    assert d.notice.title == "mac: 1 issue(s)" and d.notice.ts.endswith("Z")
