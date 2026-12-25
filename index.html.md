# beaconry

Monitoring notifications that remember what they said, and why.

Your monitor runs its checks; beaconry decides whether that is news, sends it, and keeps a history of every notice with the evidence gathered at send time (secrets scrubbed), so an agent can answer “what did the server last say, and what should I do?” in one call.

```bash
pip install beaconry
```

## Example

```python
from beaconry import Check, tick

checks = [
    Check("disk", "Disk /", "warn", "85% used", remedy="Clear old logs.", volatile=True),
    Check("web", "Web app", "ok", "200 in 80 ms"),
]
tick(checks, source="myserver")  # run this every few minutes, e.g. from cron
```

The first run sends “myserver: 1 issue(s)” to your ntfy topic (`$NTFY_TOPIC`) and records it under `~/.local/share/beaconry/`. The same run again sends nothing: the alert has not changed. Had the disk been `crit`, it would be pushed on every run until it clears or someone acknowledges it (`beaconry ack myserver disk --by me`).

## Reading the history (CLI)

```bash
beaconry latest myserver           # the newest notice: checks, remedies, evidence
beaconry latest myserver --json    # the same, for an agent
beaconry list --since 2d --kind alert --q disk
beaconry list --level critical --limit 20 --before <id>   # page back from a notice id
beaconry show myserver/20261204T101500Z-3fa2c1
beaconry sources
beaconry latest myserver --json --on otherhost   # read another machine's history over ssh
```

Human output is short; `--json` is the agent format. `--on HOST` runs `ssh HOST beaconry ... --json` (set `$BEACONRY_REMOTE_CMD` if `beaconry` is not on that host’s non-interactive `PATH`). The same functions are in `beaconry.tools`, for other surfaces.

## Tune it

Adding a check is code; tuning how a source alerts is data, which an agent can read and change without touching the monitor. The monitor declares what may be tuned and reads the current values:

```python
from beaconry import declare, knob

declare(
    "myserver",
    {
        "disk_warn_pct": {
            "default": 85,
            "type": "int",
            "min": 50,
            "max": 99,
            "help": "warn above this disk use",
            "unit": "%",
        },
    },
)
warn_at = knob("myserver", "disk_warn_pct")  # the stored value, or the default
```

Then, from any shell (or for another machine, with `--on HOST`):

```bash
beaconry settings myserver                     # knobs (current, default, help), policy, silences
beaconry set myserver disk_warn_pct 90 --by ops --reason "new disk"
beaconry set myserver renotify_hours 12 --by ops      # the policy fields are knobs too
beaconry silence myserver 'svc:*' --for 4h --reason "planned upgrade" --by ops
beaconry unsilence myserver s-1a2b3c4d --by ops
beaconry ack myserver all --by ops             # critical checks stop repeating until they clear
beaconry audit myserver                        # who changed what, from what, to what, why
```

Every value is checked against its declaration (type, range), and an undeclared name is refused; the policy fields (`renotify_hours`, `renotify_max_hours`, `recover_ticks`, `retry_minutes`, `group_minutes`) have built-in ranges. Every change is recorded in the audit and can be undone: set the old value back (setting a knob to its default removes the override), or `unsilence`. A silence covers a check key or a glob for at most 30 days. While it lasts, a matching failing check is not pushed (silencing an alert that is out sends nothing) and recorded notices list it under `silenced`; if it still fails when the silence ends, that is news. Nothing deletes a source or edits the history.

`tick` reads the stored policy: code defaults, then stored settings, then the `policy=` argument (a `Policy` replaces both; settings data overrides only the fields it names). In Python: `declare`, `knob`, `knobs`, `set_knob`, `silence`, `unsilence`, `silences`, `ack`, `audit`, `source_policy`.

For an MCP client, install the `mcp` extra (`beaconry[mcp]`) and run `beaconry mcp` (stdio): the read tools plus `set_knob`, `silence`, `unsilence` and `ack` (`--read-only` leaves the writes out).

```json
{"mcpServers": {"beaconry": {"command": "beaconry", "args": ["mcp"]}}}
```

## In the browser

The npm package `beaconry` (in `ui/`) has Zod schemas of these records, a typed client for an HTTP adapter over `beaconry.tools`, and React components: a notice list, a notice with its checks and evidence, the settings and the audit. `beaconry schema` prints the JSON Schema of every record, the one source the TypeScript side is tested against. See `ui/README.md`.

## The seams

Each step of `tick` is a keyword argument with a working default:

| keyword                    | default                                                                                                                                                                                                                                                                                                                                                                                                        | swap in                                                                                                                                    |
|----------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------|
| `history=`, `state_store=` | JSON files under `~/.local/share/beaconry/{history,state}/` (`$BEACONRY_HOME` moves the root)                                                                                                                                                                                                                                                                                                                  | any `MutableMapping` (a dict, an S3 store)                                                                                                 |
| `send=`                    | `default_sender()`: `notices_sender()`. The notices settings file when it exists, else notices’ `ntfy` channel; `$NTFY_TOPIC` is the topic and `$NTFY_URL` (your own server) the server wherever a ntfy channel names none, and a server filled in that way is private. A public relay shows the title and text when `$NTFY_TOPIC` is set and there is no settings file, or with `default_sender(reveal=True)` | `notices_sender()` (see below), `correspond_sender("ntfy:")` (`pip install beaconry[correspond]`), or any `notice -> (ok, error)` callable |
| `gather=`                  | the recent journal (`journalctl`) of the units a check names in `evidence_units`, skipped off Linux                                                                                                                                                                                                                                                                                                            | any `checks -> dict` callable                                                                                                              |
| `scrub=`                   | regex scrubber (token shapes, PEM blocks, `name=value` secrets, long hex/base64) plus the literal `secrets=` you pass and the sender’s `secrets()` (its topic; for `notices_sender`, every configured topic and token)                                                                                                                                                                                         | any `(obj, *, secrets) -> obj` callable                                                                                                    |
| `policy=`                  | `Policy(renotify_hours=6, renotify_max_hours=24, recover_ticks=3, retry_minutes=30, group_minutes=60)`, under the source’s stored settings                                                                                                                                                                                                                                                                     | a `Policy`, or settings data with per-source overrides: `{"renotify_hours": 12, "sources": {"myserver": {"recover_ticks": 1}}}`            |
| `settings_store=`          | JSON files under `~/.local/share/beaconry/settings/`: declared knobs, overrides, silences, acknowledgements, the audit                                                                                                                                                                                                                                                                                         | any `MutableMapping`                                                                                                                       |
| `level=`                   | `default_level`: a check’s own `level`, else crit is critical, warn needs-action                                                                                                                                                                                                                                                                                                                               | any `check -> "info" | "needs-action" | "critical"` callable                                                                               |

`notices_sender()` delivers through [notices](https://github.com/thorwhalen/notices), which routes each notice by its kind (`alert`, `reminder`, `resolved`, …) and source (`beaconry:<source>`) to the channels in the notices settings (ntfy, Apple Reminders, macOS, Slack, …). One thing to know: a public relay such as ntfy.sh gets only a generic line, with no title or text, unless you pass `notices_sender(reveal=True)`; private channels (and an ntfy server you mark `exposure = "private"` in the notices settings) get the whole notice. `notices_sender(thread=True)` makes one source’s alert one notice for its whole life: a reminder updates the push already on the phone, and a `recovered` notice withdraws it instead of pushing again (a `resolved` one, a single issue fixed, updates it). An update that reached no channel is a failed delivery, and tried again; when some channel took it, the others are reported on stderr. `thread` is off by default: it changes what you see, and keeps one record per source in the shared notices ledger.

`notify(notice, send=..., history=...)` is the scrub-send-record half on its own, for an alerter that decides for itself when to speak. `adopt_state(old_state_text, source=...)` imports the state a monitor kept before moving onto beaconry (JSON, or a legacy `"<sig> <ts>"` line), so the move does not re-send the alert already out.

The decision itself is a pure function, `evaluate(checks, state, now=..., policy=..., source=...)`, returning the notice due (or `None`) and the state to persist whether delivery works or fails, so it can be tested and reused without any I/O.

## What it decides

Every failing check has a level: **info** (never pushed: an agent handles it, or it calls for nothing), **needs-action** (pushed once, reminded slowly, announced when resolved) or **critical** (the system risks stopping: pushed on every run until it clears or is acknowledged). By default `crit` is critical and `warn` is needs-action; a check’s own `level` field, or a `level=` callable passed to `tick`, says otherwise.

- **News is a new check or an escalation.** A check not in the alert already told, or one that became critical, is news. A moving value, count, list or cause inside a check, or a de-escalation, updates the record silently.
- **Grouping.** News waits until the last push is an hour old (`group_minutes`), so problems arriving one by one go out together; news with a `crit` status goes out at once.
- **Critical repeats** on every run, at urgent priority, until the check clears or is acknowledged (`beaconry ack SOURCE KEY|all --by WHO`); acknowledged, it falls back to reminders, and repeats again if it turns critical again later.
- **Resolved and recovered.** A told check that clears is announced in a quiet “resolved” notice (grouped like news, unless it was critical); when nothing is left, “myserver recovered”.
- **Hysteresis and flap guard.** A check must stay ok for 3 runs before it counts as cleared; one that cleared in the last 6 hours (`renotify_hours`) and comes back below critical rejoins the alert silently.
- **Reminders with backoff.** An open alert is re-sent after 6 h, then 12 h, then every 24 h, with the current values.
- **Retry backoff.** A failed push of the same message is retried at most every 30 minutes, and recorded either way; a different message is tried at once.
- **Unanswered alerts.** A failed push may have arrived all the same, when the relay answers too late. A check it named that then clears is announced as resolved, one that still fails is pushed again, and a critical one can be acknowledged before the retry (by its key: `all` covers only what was delivered, and its answer names the critical checks it leaves out). An acknowledgement that would cover nothing (the check was not critical at the last run, or already passed then) is refused.
- **Silences.** A silenced check is treated like info and leaves the alert without a “resolved”; see “Tune it” above.

## Upgrading from 0.0.11 or earlier

`notices` is now a core dependency (the `notices` extra still installs), and the stdlib `ntfy_sender()` and `read_topic()` are gone: `default_sender()` delivers through notices. `$NTFY_TOPIC` and `$NTFY_URL` keep working: they fill in the topic and the server of any ntfy channel that names none, with or without a notices settings file. One change: once `$NOTICES_HOME/config.toml` exists, `$NTFY_TOPIC` no longer reveals the title and text on public relays, since the file’s channels may send to other topics (pass `default_sender(reveal=True)`, or mark the channel `exposure = "private"`). `$NTFY_URL` must be a full `http://` or `https://` address: with anything else, a notice routed to an ntfy channel that names no server (or any notice, when `[inbox]` names a topic and no server) is sent to no channel, and the result says why. It is taken as your own server and its channel as private, unless it is on ntfy.sh; for another public ntfy instance, set `exposure = "public"` on the channel. A topic that lived in a file (`ntfy_sender(topic_file=...)`) becomes a notices channel setting in `$NOTICES_HOME/config.toml` (default `~/.local/share/notices/config.toml`): `topic = "file:~/path"` under `[channels.ntfy]`. notices takes the first line of that file verbatim as the topic, so the file must hold only the bare topic on line 1 (no `NTFY_TOPIC=` prefix, no comment or blank line above it). To keep showing the title and text on a public relay, pass `notices_sender(reveal=True)` or mark the channel `exposure = "private"`.
