"""Alert evaluation: one push policy over three levels (info, needs-action, critical).

The policy was set after a monitor pushed every 10 minutes: first because the dedupe
text carried a growing age, then because the failing set kept moving while issues were
being fixed (a count "1/7 broken" -> "3/7", a unit list shrinking, disks flapping at
their line, a "resolved" push for each partial fix). The rule: info never pushes;
needs-action pushes once on change, reminds slowly and says when it is resolved;
critical (the system risks stopping) repeats on every run until fixed or acknowledged.

The first section ports, test for test, the alerter this policy was first written in
(a ``level=`` callable plays its info and not-critical keys). Each test drives
:func:`beaconry.tick` with a fake sender and dict stores, so the whole loop is covered;
a few call :func:`beaconry.evaluate` directly to pin that it is pure.
"""

from __future__ import annotations

from collections import namedtuple

import pytest

from beaconry import (
    CRIT,
    CRITICAL,
    INFO,
    NEEDS_ACTION,
    OK,
    WARN,
    Check,
    Policy,
    ack,
    default_level,
    evaluate,
    silence,
    tick,
)

T0 = 1_800_000_000
TICK = 600  # the cron runs every 10 minutes
HOUR = 3600
SOURCE = "web1"
LABEL = "web1 server"

INFO_KEYS = ("claude", "main_vs_production", "connectors_behind")
INFO_VALUES = ("check error", "could not compare")


def consumer_level(c: Check) -> str:
    """The consumer's override: agent-handled keys are info, a degraded app is not critical."""
    if c.key in INFO_KEYS or c.value in INFO_VALUES:
        return INFO
    if c.status == CRIT and c.key.startswith("degraded:"):
        return NEEDS_ACTION
    return default_level(c)


@pytest.fixture
def alerts():
    """A fake channel and dict stores; ``run(checks, now=)`` is one cron tick."""
    sent: list[tuple[str, str, str]] = []
    result = {"ok": True}
    state_store: dict = {}
    settings_store: dict = {}
    history: dict = {}
    policy = {"p": Policy(recover_ticks=1)}

    def send(notice):
        sent.append((notice.title, notice.body, notice.priority))
        return result["ok"], "" if result["ok"] else "ntfy down"

    def run(checks, *, now=T0, policy=None):
        return tick(
            checks,
            source=SOURCE,
            label=LABEL,
            now=now,
            policy=policy or alerts_policy(),
            level=consumer_level,
            send=send,
            history=history,
            state_store=state_store,
            settings_store=settings_store,
            gather=lambda cs: {},
        )

    def alerts_policy():
        return policy["p"]

    def state():
        return state_store[SOURCE]

    A = namedtuple("A", "run sent result state state_store settings history policy")
    return A(run, sent, result, state, state_store, settings_store, history, policy)


def _connectors(v: str) -> Check:
    return Check("connector_discovery", "Connector OAuth discovery", WARN, v)


def _helpers(v: str) -> Check:
    return Check("root_helpers", "Root helpers vs main", WARN, v)


def _disk(status=WARN, v="81% used") -> Check:
    return Check("disk", "Disk /", status, v, volatile=True)


def _svc(status=CRIT) -> Check:
    return Check("svc:caddy", "caddy", status, "inactive" if status != OK else "active")


# --------------------------------------------------------------------------- #
# The policy, as first written (ported test for test)
# --------------------------------------------------------------------------- #


def test_levels_follow_the_policy():
    assert consumer_level(_svc()) == CRITICAL
    assert consumer_level(_disk(CRIT)) == CRITICAL
    assert consumer_level(_disk(WARN)) == NEEDS_ACTION
    assert consumer_level(_connectors("1/7 broken")) == NEEDS_ACTION
    assert consumer_level(Check("degraded:quotes", "App quotes", CRIT, "x")) == NEEDS_ACTION
    for info in (
        Check("claude", "procs", WARN, "2 GB"),
        Check("main_vs_production", "Prod", CRIT, "main unshipped for 3h"),
        Check("tls", "TLS", WARN, "check error"),
    ):
        assert consumer_level(info) == INFO


def test_info_never_pushes(alerts):
    for i in range(20):
        alerts.run(
            [Check("main_vs_production", "Prod", CRIT, f"unshipped for {i}h")],
            now=T0 + i * TICK,
        )
    assert alerts.sent == []


def test_the_same_open_issues_with_moving_values_send_nothing(alerts):
    """The repeat: counts, lists and ages move; the issues do not."""
    runs = [
        [_connectors("1/7 broken"), _helpers("a, b, c, d drifted"), _disk(v="81% used")],
        [_connectors("3/7 broken"), _helpers("a, b, c drifted"), _disk(v="80% used")],
        [_connectors("1/7 broken"), _helpers("a drifted"), _disk(v="79% used")],
    ]
    for i, checks in enumerate(runs):
        alerts.run(checks, now=T0 + i * TICK)
    assert len(alerts.sent) == 1


def test_a_new_needs_action_issue_waits_for_the_group_window(alerts):
    alerts.run([_disk()], now=T0)
    alerts.run([_disk(), _connectors("1/7 broken")], now=T0 + TICK)
    assert len(alerts.sent) == 1  # inside the 60-minute window: it waits
    alerts.run([_disk(), _connectors("1/7 broken")], now=T0 + HOUR)
    assert len(alerts.sent) == 2 and "Connector OAuth discovery" in alerts.sent[-1][1]


def test_a_flapping_needs_action_check_rejoins_silently(alerts):
    alerts.policy["p"] = Policy(recover_ticks=3)
    h = _helpers("a drifted")
    seq = [WARN, OK, WARN, OK, OK, OK, WARN, OK, WARN]  # resolves at tick 5, back at 6
    for i, st in enumerate(seq):
        alerts.run([_disk(st), h], now=T0 + i * TICK)
    assert len(alerts.sent) == 1


def test_a_resolved_needs_action_issue_is_announced_once(alerts):
    alerts.run([_disk(), _helpers("a drifted")], now=T0)
    alerts.run([_disk(OK, "70%"), _helpers("a drifted")], now=T0 + HOUR)
    assert len(alerts.sent) == 2
    title, body, prio = alerts.sent[-1]
    assert title == "web1 server: resolved Disk /" and prio == "low"
    alerts.run([_disk(OK, "70%"), _helpers("a drifted")], now=T0 + HOUR + TICK)
    assert len(alerts.sent) == 2


def test_reminders_back_off_for_needs_action(alerts):
    """6h, then 12h, then 24h, then every 24h: not a push every 6h forever."""
    sent_at = []
    for t in range(0, 80 * HOUR, TICK):
        before = len(alerts.sent)
        alerts.run([_disk()], now=T0 + t)
        if len(alerts.sent) > before:
            sent_at.append(t // HOUR)
    assert sent_at == [0, 6, 18, 42, 66]
    assert "reminder" in alerts.sent[1][0]


def test_all_clear_is_announced(alerts):
    alerts.run([_disk()], now=T0)
    alerts.run([_disk(OK, "50%")], now=T0 + TICK)
    assert alerts.sent[-1][0] == "web1 server recovered" and alerts.state()["sig"] == "OK"


def test_critical_repeats_every_run_until_resolved(alerts):
    for i in range(4):
        alerts.run([_svc(), _disk()], now=T0 + i * TICK)
    assert len(alerts.sent) == 4
    assert all(p == "urgent" for _, _, p in alerts.sent) and "caddy" in alerts.sent[0][0]
    alerts.run([_svc(OK), _disk()], now=T0 + 4 * TICK)
    assert alerts.sent[-1][0] == "web1 server: resolved caddy"


def test_ack_stops_the_repeat_until_it_clears(alerts):
    alerts.run([_svc()], now=T0)
    assert ack(SOURCE, "all", by="ops", store=alerts.settings, now=T0 + 60)["keys"] == [
        "all"
    ]
    for i in range(1, 5):
        alerts.run([_svc()], now=T0 + i * TICK)
    assert len(alerts.sent) == 1
    alerts.run([_svc(OK)], now=T0 + 5 * TICK)
    assert alerts.sent[-1][0] == "web1 server recovered"


def test_a_needs_action_issue_turning_critical_is_news_at_once(alerts):
    alerts.run([_disk(WARN)], now=T0)
    alerts.run([_disk(CRIT, "95% used")], now=T0 + TICK)
    assert len(alerts.sent) == 2 and alerts.sent[-1][2] == "urgent"


def test_the_upgrade_from_the_old_state_does_not_push(alerts):
    """The live state at the time of the fix: old-format values, info keys among them."""
    alerts.state_store[SOURCE] = {
        "alerted": {
            "claude": "claude:warn",
            "connector_discovery": "Connector OAuth discovery: 1/7 broken",
            "disk": "disk:warn",
            "root_helpers": "Root helpers vs main: x drifted",
        },
        "ok_streak": {},
        "reminders": 0,
        "sig": "1127aa661a62a49e",
        "ts": T0,
    }
    checks = [
        _connectors("3/7 broken"),
        _disk(),
        _helpers("x drifted"),
        Check("claude", "Dev (claude) procs", WARN, "2 GB", volatile=True),
    ]
    alerts.run(checks, now=T0 + TICK)
    assert alerts.sent == []
    assert alerts.state()["alerted"] == {
        "connector_discovery": NEEDS_ACTION,
        "disk": NEEDS_ACTION,
        "root_helpers": NEEDS_ACTION,
    }


# --------------------------------------------------------------------------- #
# Levels and acknowledgements, beyond the port
# --------------------------------------------------------------------------- #


def test_the_default_levels_and_a_check_s_own_level():
    assert default_level(_svc()) == CRITICAL and default_level(_disk()) == NEEDS_ACTION
    assert default_level(_svc(OK)) == INFO
    assert default_level(Check("k", "K", CRIT, "x", level=INFO)) == INFO
    with pytest.raises(ValueError, match="level must be one of"):
        Check("k", "K", WARN, "x", level="loud")


def test_a_not_critical_crit_is_pushed_at_once_but_not_repeated(alerts):
    app = Check("degraded:quotes", "App quotes", CRIT, "did not load")
    alerts.run([_disk()], now=T0)
    alerts.run([_disk(), app], now=T0 + TICK)  # crit status: no group wait
    alerts.run([_disk(), app], now=T0 + 2 * TICK)
    assert len(alerts.sent) == 2 and alerts.sent[-1][2] == "high"


def test_an_ack_covers_only_what_was_critical_when_it_was_made(alerts):
    alerts.run([_svc()], now=T0)
    ack(SOURCE, "svc:caddy", by="ops", store=alerts.settings, now=T0 + 60)
    alerts.run([_svc()], now=T0 + TICK)
    assert len(alerts.sent) == 1
    alerts.run([_svc(OK)], now=T0 + 2 * TICK)  # clears: recovered
    alerts.run([_svc()], now=T0 + 3 * TICK)  # critical again: the old ack is spent
    alerts.run([_svc()], now=T0 + 4 * TICK)
    assert [t for t, _, _ in alerts.sent][-2:] == [
        "web1 server CRITICAL: caddy",
        "web1 server CRITICAL: caddy",
    ]


def test_an_ack_does_not_cover_a_critical_that_was_ok_at_the_last_run(alerts):
    alerts.policy["p"] = Policy(recover_ticks=3)
    alerts.run([_svc()], now=T0)
    alerts.run([_svc(OK)], now=T0 + TICK)  # recovering
    ack(SOURCE, "all", by="ops", store=alerts.settings, now=T0 + TICK + 60)
    ack(SOURCE, "svc:caddy", by="ops", store=alerts.settings, now=T0 + TICK + 60)
    alerts.run([_svc()], now=T0 + 2 * TICK)
    assert [t for t, _, _ in alerts.sent] == ["web1 server CRITICAL: caddy"] * 2


def test_a_streak_that_is_no_number_does_not_stop_the_monitor(alerts):
    alerts.run([_svc()], now=T0)
    alerts.state()["ok_streak"] = {"svc:caddy": float("inf")}
    ack(SOURCE, "all", by="ops", store=alerts.settings, now=T0 + 60)
    alerts.run([_svc()], now=T0 + TICK)
    assert len(alerts.sent) == 1


def test_an_ack_of_all_and_a_key_covers_both(alerts):
    alerts.run([_svc()], now=T0)
    alerts.result["ok"] = False
    alerts.run([_svc(), _disk(CRIT, "95% used")], now=T0 + TICK)
    alerts.result["ok"] = True
    told = len(alerts.sent)
    ack(SOURCE, ["all", "disk"], by="ops", store=alerts.settings, now=T0 + TICK + 60)
    alerts.run([_svc(), _disk(CRIT, "95% used")], now=T0 + 2 * TICK)
    assert len(alerts.sent) == told


def test_an_acked_critical_falls_back_to_reminders(alerts):
    alerts.run([_svc()], now=T0)
    ack(SOURCE, "all", by="ops", store=alerts.settings, now=T0 + 60)
    for t in range(TICK, 7 * HOUR, TICK):
        alerts.run([_svc()], now=T0 + t)
    assert [t for t, _, _ in alerts.sent] == [
        "web1 server CRITICAL: caddy",
        "web1 server: still 1 issue(s) (reminder 1)",
    ]


# --------------------------------------------------------------------------- #
# Hysteresis, retries, recovery
# --------------------------------------------------------------------------- #


def test_a_growing_age_in_the_value_is_not_news(alerts):
    for i, age in enumerate(["10h59m", "11h09m", "11h19m", "11h29m"]):
        alerts.run([_helpers(f"unshipped for {age}")], now=T0 + i * TICK)
    assert len(alerts.sent) == 1


def test_a_disk_flapping_at_its_warn_line_pushes_once(alerts):
    """WARN, OK, WARN, OK... must not re-alert and send "recovered" on every flip."""
    alerts.policy["p"] = Policy()
    for i in range(12):
        alerts.run([_disk(WARN if i % 2 == 0 else OK)], now=T0 + i * TICK)
    assert [t for t, _, _ in alerts.sent] == ["web1 server: 1 issue(s)"]


def test_recovered_is_sent_only_after_recover_ticks_of_ok(alerts):
    alerts.policy["p"] = Policy()
    alerts.run([_disk()], now=T0)
    alerts.run([_disk(OK)], now=T0 + TICK)
    alerts.run([_disk(OK)], now=T0 + 2 * TICK)
    assert len(alerts.sent) == 1  # still held: OK for 2 ticks of the default 3
    notice = alerts.run([_disk(OK)], now=T0 + 3 * TICK)
    assert alerts.sent[-1][0] == "web1 server recovered" and alerts.state()["sig"] == "OK"
    assert notice.kind == "recovered" and [c["key"] for c in notice.checks] == ["disk"]
    alerts.run([_disk(OK)], now=T0 + 4 * TICK)
    assert len(alerts.sent) == 2


def test_a_held_check_ahead_of_a_persisting_one_does_not_repush(alerts):
    alerts.policy["p"] = Policy()
    procs = _helpers("a drifted")
    for i in range(10):  # the flapping disk runs BEFORE the check that stays bad
        alerts.run([_disk(WARN if i % 2 == 0 else OK), procs], now=T0 + i * TICK)
    assert len(alerts.sent) == 1


def test_a_new_problem_while_one_is_held_is_pushed_and_names_the_held_one(alerts):
    alerts.policy["p"] = Policy()
    alerts.run([_disk()], now=T0)
    swap = Check("swap", "Swap", WARN, "95% used")
    alerts.run([_disk(OK), swap], now=T0 + HOUR)
    title, body, _ = alerts.sent[-1]
    assert len(alerts.sent) == 2 and "Swap" in body and "recovering: Disk /" in body


def test_failed_push_is_not_recorded_as_delivered(alerts):
    alerts.result["ok"] = False
    alerts.run([_disk()], now=T0)
    assert len(alerts.sent) == 1 and alerts.state()["alerted"] == {}
    alerts.result["ok"] = True
    alerts.run([_disk()], now=T0 + 31 * 60)  # a later tick retries instead of 6h silence
    assert len(alerts.sent) == 2 and alerts.state()["alerted"] == {"disk": NEEDS_ACTION}


def test_a_failed_push_is_retried_at_most_every_retry_minutes(alerts):
    """ntfy down: one attempt per 30 min, not one per 10-minute tick, even for a critical."""
    alerts.result["ok"] = False
    for i in range(6):  # one hour of ticks
        alerts.run([_svc()], now=T0 + i * TICK)
    assert len(alerts.sent) == 2  # T0 and T0+30min


def test_a_different_message_is_tried_at_once_despite_the_backoff(alerts):
    alerts.result["ok"] = False
    alerts.run([_disk()], now=T0)
    alerts.run([_disk(CRIT, "95% used")], now=T0 + TICK)
    assert len(alerts.sent) == 2


def test_recovery_push_is_retried_until_delivered(alerts):
    alerts.run([_disk()], now=T0)
    alerts.result["ok"] = False
    alerts.run([_disk(OK)], now=T0 + TICK)
    assert alerts.sent[-1][0] == "web1 server recovered"
    assert alerts.state()["sig"] != "OK"  # still owed
    alerts.result["ok"] = True
    alerts.run([_disk(OK)], now=T0 + TICK + 31 * 60)
    assert len(alerts.sent) == 3 and alerts.state()["sig"] == "OK"
    alerts.run([_disk(OK)], now=T0 + TICK + 41 * 60)
    assert len(alerts.sent) == 3


def test_a_check_that_clears_after_an_unanswered_alert_is_resolved(alerts):
    """The alert naming caddy got no answer (it may have arrived) and caddy clears before
    the retry, while the disk, told before, still fails."""
    alerts.run([_disk()], now=T0)
    alerts.result["ok"] = False
    alerts.run([_disk(), _svc()], now=T0 + TICK)
    alerts.result["ok"] = True
    for i in range(2, 5):
        alerts.run([_disk(), _svc(OK)], now=T0 + i * TICK)
    assert [t for t, _, _ in alerts.sent[2:]] == ["web1 server: resolved caddy"]
    assert alerts.sent[-1][2] == "low" and "unanswered" not in alerts.state()


def test_all_clear_after_an_unanswered_alert_is_announced_once(alerts):
    alerts.policy["p"] = Policy(recover_ticks=2)
    alerts.result["ok"] = False
    alerts.run([_disk()], now=T0)
    alerts.result["ok"] = True
    alerts.run([_disk(OK)], now=T0 + TICK)
    assert len(alerts.sent) == 1  # one good run is not yet a recovery
    for i in range(2, 5):
        alerts.run([_disk(OK)], now=T0 + i * TICK)
    assert [t for t, _, _ in alerts.sent[1:]] == ["web1 server recovered"]
    assert alerts.state()["sig"] == "OK"


@pytest.mark.parametrize("good_runs", [1, 2, 3])
def test_a_check_failing_again_after_an_unanswered_alert_is_news(alerts, good_runs):
    """Its alert may never have arrived: no good run in between may make it silent."""
    alerts.policy["p"] = Policy(recover_ticks=2, group_minutes=0)
    swap = Check("swap", "Swap", WARN, "95% used")
    alerts.run([swap], now=T0)
    alerts.result["ok"] = False
    for i in range(1, good_runs + 2):
        alerts.run([swap, _disk(WARN if i == 1 else OK)], now=T0 + i * TICK)
    alerts.result["ok"] = True
    alerts.run([swap, _disk()], now=T0 + 10 * TICK)
    title, body, _ = alerts.sent[-1]
    assert title == "web1 server: 2 issue(s)"
    assert "Disk /: 81% used" in body and "resolved" not in body
    assert alerts.state()["alerted"] == {"disk": NEEDS_ACTION, "swap": NEEDS_ACTION}


def test_a_check_recovering_while_another_push_goes_out_is_still_resolved(alerts):
    alerts.policy["p"] = Policy(recover_ticks=2)
    alerts.result["ok"] = False
    alerts.run([_disk()], now=T0)
    alerts.result["ok"] = True
    swap = Check("swap", "Swap", CRIT, "full", level=NEEDS_ACTION)
    alerts.run([_disk(OK), swap], now=T0 + TICK)
    assert "recovering: Disk /" in alerts.sent[-1][1]
    alerts.run([_disk(OK), swap], now=T0 + 2 * HOUR)
    assert alerts.sent[-1][0] == "web1 server: resolved Disk /"


def test_a_silence_ends_an_unanswered_alert_without_a_push(alerts):
    alerts.result["ok"] = False
    alerts.run([_disk()], now=T0)
    alerts.result["ok"] = True
    silence(
        SOURCE, "disk", for_="4h", reason="r", by="o", store=alerts.settings, now=T0 + 60
    )
    alerts.run([_disk()], now=T0 + TICK)
    alerts.run([_disk(OK)], now=T0 + 2 * TICK)
    assert len(alerts.sent) == 1


@pytest.mark.parametrize("told_before", [False, True])
def test_an_ack_covers_a_critical_whose_alert_got_no_answer(alerts, told_before):
    if told_before:  # as a lower level: only its escalation got no answer
        alerts.run([_disk()], now=T0 - TICK)
    before = len(alerts.sent)
    alerts.result["ok"] = False
    alerts.run([_disk(CRIT, "95% used")], now=T0)
    alerts.run([_disk(CRIT, "95% used")], now=T0 + TICK)  # within the retry wait
    alerts.result["ok"] = True
    ack(SOURCE, "disk", by="ops", store=alerts.settings, now=T0 + TICK + 60)
    for i in range(2, 12):
        alerts.run([_disk(CRIT, "95% used")], now=T0 + i * TICK)
    assert len(alerts.sent) == before + 1
    alerts.run([_disk(OK)], now=T0 + 12 * TICK)
    assert alerts.sent[-1][0] == "web1 server recovered"


def test_ack_all_does_not_cover_a_critical_the_person_may_not_know_of(alerts):
    db = Check("db", "DB", CRIT, "down")
    alerts.run([_svc()], now=T0)
    alerts.result["ok"] = False
    alerts.run([_svc(), db], now=T0 + TICK)
    alerts.result["ok"] = True
    ack(SOURCE, "all", by="ops", store=alerts.settings, now=T0 + TICK + 60)
    alerts.run([_svc(), db], now=T0 + 2 * TICK)
    assert alerts.sent[-1][0] == "web1 server CRITICAL: DB"


@pytest.mark.parametrize("before", [[], [_svc()], [Check("swap", "Swap", WARN, "95%")]])
def test_ack_all_never_covers_a_critical_whose_alert_got_no_answer(alerts, before):
    """Nothing delivered before, a critical that clears in the same run, or only a warning."""
    if before:
        alerts.run(before, now=T0 - TICK)
    alerts.result["ok"] = False
    alerts.run([_disk(CRIT, "95% used")], now=T0)
    alerts.result["ok"] = True
    ack(SOURCE, "all", by="ops", store=alerts.settings, now=T0 + 60)
    told = len(alerts.sent)
    for i in range(1, 6):
        alerts.run([_disk(CRIT, "95% used")], now=T0 + i * TICK)
    titles = [t for t, _, _ in alerts.sent[told:]]
    assert len(titles) >= 3 and set(titles) == {"web1 server CRITICAL: Disk /"}


@pytest.mark.parametrize("told_before", [False, True])
def test_an_ack_made_after_a_critical_eased_does_not_cover_the_next_one(
    alerts, told_before
):
    # Something is delivered first either way: the next alert then waits for its group.
    ram = Check("ram", "Memory", WARN, "90% used")
    alerts.run([ram, _disk()] if told_before else [ram], now=T0 - TICK)
    alerts.result["ok"] = False
    alerts.run([ram, _disk(CRIT, "95% used")], now=T0)
    alerts.result["ok"] = True
    swap = Check("swap", "Swap", WARN, "95% used")
    policy = Policy(group_minutes=1440)
    alerts.run([ram, _disk(), swap], now=T0 + TICK, policy=policy)
    told = len(alerts.sent)
    ack(SOURCE, "disk", by="ops", store=alerts.settings, now=T0 + TICK + 60)
    for i in (2, 3, 4):  # the first waits: the same message failed 20 minutes before
        alerts.run([ram, _disk(CRIT, "95% used")], now=T0 + i * TICK)
    assert [t for t, _, _ in alerts.sent[told:]] == ["web1 server CRITICAL: Disk /"] * 2


def test_an_ack_does_not_postpone_the_reminder_of_another_check(alerts):
    alerts.run([_disk()], now=T0)
    alerts.result["ok"] = False
    alerts.run([_disk(), _svc()], now=T0 + 5 * HOUR)
    alerts.result["ok"] = True
    ack(SOURCE, "svc:caddy", by="o", store=alerts.settings, now=T0 + 5 * HOUR + 60)
    alerts.run([_disk(), _svc()], now=T0 + 5 * HOUR + TICK)
    assert len(alerts.sent) == 2
    alerts.run([_disk(), _svc()], now=T0 + 6 * HOUR)
    assert "reminder 1" in alerts.sent[-1][0]


def test_every_unanswered_alert_is_settled_not_only_the_last(alerts):
    """The disk's alert gets no answer, then, while it recovers, caddy's does not either."""
    alerts.policy["p"] = Policy(recover_ticks=2)
    alerts.result["ok"] = False
    alerts.run([_disk()], now=T0)
    alerts.run([_disk(OK), _svc()], now=T0 + TICK)
    alerts.result["ok"] = True
    for i in (2, 3, 4):
        alerts.run([_disk(OK), _svc(OK)], now=T0 + i * TICK)
    assert [t for t, _, _ in alerts.sent[2:]] == [
        "web1 server: resolved Disk /",
        "web1 server recovered",
    ]
    assert "(resolved: caddy)" in alerts.sent[-1][1]


def test_a_delivered_alert_settles_the_checks_it_names(alerts):
    alerts.result["ok"] = False
    alerts.run([_svc()], now=T0)
    alerts.result["ok"] = True
    alerts.run([_svc()], now=T0 + HOUR)
    assert "unanswered" not in alerts.state()


def test_an_unanswered_escalation_that_clears_is_resolved_without_waiting(alerts):
    swap = Check("swap", "Swap", WARN, "95% used")
    alerts.run([_disk(), swap], now=T0)
    alerts.result["ok"] = False
    alerts.run([_disk(CRIT, "95% used"), swap], now=T0 + TICK)
    alerts.result["ok"] = True
    alerts.run([_disk(OK), swap], now=T0 + 2 * TICK)
    assert alerts.sent[-1][0] == "web1 server: resolved Disk /"


def test_a_check_that_fails_between_its_recovery_and_the_resolved_is_still_settled(alerts):
    """Named once in an unanswered alert, it clears, fails and clears again, all within the
    grouping wait of the disk's push: one "resolved" in the end."""
    alerts.policy["p"] = Policy(recover_ticks=1, group_minutes=60)
    app = Check("degraded:x", "App x", CRIT, "down")  # crit, not critical: no group wait
    app_warn, app_ok = (Check("degraded:x", "App x", s, "v") for s in (WARN, OK))
    alerts.run([_disk()], now=T0)
    alerts.result["ok"] = False
    alerts.run([_disk(), app], now=T0 + TICK)
    alerts.result["ok"] = True
    for i, c in enumerate((app_ok, app_warn, app_ok, app_ok, app_ok, app_ok, app_ok), 2):
        alerts.run([_disk(), c], now=T0 + i * TICK)
    assert [t for t, _, _ in alerts.sent[2:]] == ["web1 server: resolved App x"]


def test_a_hand_edited_pending_record_does_not_stop_the_monitor(alerts):
    alerts.state_store[SOURCE] = {"pending_resolved": [{"key": ["a"], "label": "A"}, 3]}
    assert alerts.run([_disk()]).kind == "alert"


def test_reminders_show_the_current_values(alerts):
    alerts.run([_connectors("1/7 broken")], now=T0)
    alerts.run([_connectors("4/7 broken")], now=T0 + 6 * HOUR)
    title, body, _ = alerts.sent[-1]
    assert "reminder 1" in title and "4/7 broken" in body


# --------------------------------------------------------------------------- #
# State from older versions and hand edits
# --------------------------------------------------------------------------- #


def test_the_legacy_one_line_state_adopts_what_fails_without_a_push(alerts):
    alerts.state_store[SOURCE] = f"0123456789abcdef {T0}"
    alerts.run([_disk()], now=T0 + TICK)
    assert alerts.sent == [] and alerts.state()["alerted"] == {"disk": NEEDS_ACTION}
    alerts.run([_disk(), _svc()], now=T0 + 2 * TICK)  # a critical is never adopted
    assert alerts.sent[-1][2] == "urgent"


def test_a_hand_edited_state_with_a_bad_ts_does_not_crash(alerts):
    alerts.state_store[SOURCE] = {"sig": "x", "ts": "soon", "reminders": "many"}
    alerts.run([_disk()], now=T0)
    assert len(alerts.sent) == 1


# --------------------------------------------------------------------------- #
# evaluate itself: pure, and the decision carries both next states
# --------------------------------------------------------------------------- #


def test_evaluate_does_not_mutate_its_input_state():
    state = {"sig": "x", "ts": T0, "alerted": {"disk": "disk:crit"}, "ok_streak": {}}
    snapshot = {k: (dict(v) if isinstance(v, dict) else v) for k, v in state.items()}
    evaluate([_disk(OK)], state, now=T0 + TICK, source=SOURCE)
    assert state == snapshot


def test_on_failed_records_the_attempt_and_on_sent_the_delivery():
    d = evaluate([_svc()], None, now=T0, source=SOURCE, label=LABEL)
    assert d.notice.title == "web1 server CRITICAL: caddy" and d.notice.priority == "urgent"
    assert "attempt" in d.on_failed and "attempt" not in d.on_sent
    assert (
        d.on_sent["alerted"] == {"svc:caddy": CRITICAL} and d.on_failed["alerted"] == {}
    )


def test_checks_may_be_dicts_and_policy_settings_data():
    d = evaluate(
        [{"key": "disk", "label": "Disk /", "status": "warn", "value": "85%"}],
        None,
        now=T0,
        source="mac",
        policy={"sources": {"mac": {"recover_ticks": 1}}},
    )
    assert d.notice.title == "mac: 1 issue(s)" and d.notice.ts.endswith("Z")


def test_a_level_callable_must_return_a_level():
    with pytest.raises(ValueError, match="must be one of"):
        evaluate([_disk()], None, now=T0, level=lambda c: "loud")
