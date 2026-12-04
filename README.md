# beaconry

Monitoring notifications that remember what they said, and why.

Your monitor runs its checks; beaconry decides whether that is news, sends it, and keeps a history of every notice with the evidence gathered at send time (secrets scrubbed), so an agent can answer "what did the server last say, and what should I do?" in one call.

```bash
pip install beaconry
```

## Example

```python
from beaconry import Check, tick

checks = [
    Check("disk", "Disk /", "crit", "95% used", remedy="Clear old logs.", volatile=True),
    Check("web", "Web app", "ok", "200 in 80 ms"),
]
tick(checks, source="myserver")  # run this every few minutes, e.g. from cron
```

The first run sends "myserver: 1 issue(s)" to your ntfy topic (`$NTFY_TOPIC`) and records it under `~/.local/share/beaconry/`. The same run again sends nothing: the alert has not changed.

## Reading the history (CLI)

```bash
beaconry latest myserver           # the newest notice: checks, remedies, evidence
beaconry latest myserver --json    # the same, for an agent
beaconry list --since 2d --kind alert --q disk
beaconry show myserver/20261204T101500Z-3fa2c1
beaconry sources
beaconry latest myserver --json --on otherhost   # read another machine's history over ssh
```

Human output is short; `--json` is the agent format. `--on HOST` runs `ssh HOST beaconry ... --json` (set `$BEACONRY_REMOTE_CMD` if `beaconry` is not on that host's non-interactive `PATH`). The same functions are in `beaconry.tools`, for other surfaces.

## The seams

Each step of `tick` is a keyword argument with a working default:

| keyword | default | swap in |
|---|---|---|
| `history=`, `state_store=` | JSON files under `~/.local/share/beaconry/{history,state}/` (`$BEACONRY_HOME` moves the root) | any `MutableMapping` (a dict, an S3 store) |
| `send=` | `ntfy_sender()`: a stdlib POST, topic from `$NTFY_TOPIC` or `ntfy_sender(topic_file=...)` | `correspond_sender("ntfy:")` (`pip install beaconry[correspond]`), or any `notice -> (ok, error)` callable |
| `gather=` | the recent journal (`journalctl`) of the units a check names in `evidence_units`, skipped off Linux | any `checks -> dict` callable |
| `scrub=` | regex scrubber (token shapes, PEM blocks, `name=value` secrets, long hex/base64) plus the literal `secrets=` you pass and the sender's topic | any `(obj, *, secrets) -> obj` callable |
| `policy=` | `Policy(renotify_hours=6, renotify_max_hours=24, recover_ticks=3, retry_minutes=30)` | a `Policy`, or settings data with per-source overrides: `{"renotify_hours": 12, "sources": {"myserver": {"recover_ticks": 1}}}` |

`notify(notice, send=..., history=...)` is the scrub-send-record half on its own, for an alerter that decides for itself when to speak. `adopt_state(old_state_text, source=...)` imports the state a monitor kept before moving onto beaconry (JSON, or a legacy `"<sig> <ts>"` line), so the move does not re-send the alert already out.

The decision itself is a pure function, `evaluate(checks, state, now=..., policy=..., source=...)`, returning the notice due (or `None`) and the state to persist whether delivery works or fails, so it can be tested and reused without any I/O.

## What it decides

- **Alert on change.** A failing check is identified by its `cause`, or by its status for a `volatile` measurement (a growing disk), or by its rendered value with elapsed times masked ("unshipped for 10h59m" and "for 11h09m" are the same problem). The same set of problems is not news.
- **Reminders with backoff.** An unchanged alert is re-sent after 6 h, then 12 h, then every 24 h.
- **Resolved and recovered.** When some alerted checks clear, a quiet "N resolved, M still open"; when all clear, "myserver recovered".
- **Hysteresis.** A check must stay ok for 3 runs before it counts as resolved, so a value flapping around its threshold does not spam.
- **Retry backoff.** A notice whose delivery failed is retried at most every 30 minutes while it stays the same, and recorded either way.
