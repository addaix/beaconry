"""The JSON Schema ``beaconry schema`` prints: committed, current, and true to the data.

``ui/schema/beaconry.schema.json`` is what the TypeScript package's tests compare its Zod
schemas against. These tests fail when the Python records change and the snapshot was
not regenerated (``beaconry schema > ui/schema/beaconry.schema.json``), and when a record
a tool returns does not fit the schema.
"""

import json
from pathlib import Path

import pytest

from beaconry import History, Notice, settings, tick, tools
from beaconry.schema import json_schema

SNAPSHOT = (
    Path(__file__).resolve().parent.parent / "ui" / "schema" / "beaconry.schema.json"
)


def test_snapshot_is_current():
    assert json.loads(SNAPSHOT.read_text()) == json_schema(), (
        "regenerate: beaconry schema > ui/schema/beaconry.schema.json"
    )


_TYPES = {
    "string": str,
    "boolean": bool,
    "integer": int,
    "number": (int, float),
    "array": list,
    "object": dict,
    "null": type(None),
}


def _validate(obj, schema, defs, path="$"):
    """A small validator for the subset the schema uses."""
    if "$ref" in schema:
        return _validate(obj, defs[schema["$ref"].rsplit("/", 1)[-1]], defs, path)
    if "enum" in schema:
        assert obj in schema["enum"], f"{path}: {obj!r} not in {schema['enum']}"
    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        ok = any(
            isinstance(obj, _TYPES[t])
            and not (t in ("integer", "number") and isinstance(obj, bool))
            for t in types
        )
        assert ok, f"{path}: {obj!r} is not {types}"
    if isinstance(obj, dict) and "properties" in schema:
        for name in schema.get("required", []):
            assert name in obj, f"{path}: missing {name!r}"
        for name, value in obj.items():
            if name in schema["properties"]:
                _validate(value, schema["properties"][name], defs, f"{path}.{name}")
            elif isinstance(schema.get("additionalProperties"), dict):
                _validate(value, schema["additionalProperties"], defs, f"{path}.{name}")
            elif schema.get("additionalProperties") is not True:
                raise AssertionError(f"{path}: unexpected property {name!r}")
    elif isinstance(obj, dict) and isinstance(schema.get("additionalProperties"), dict):
        for name, value in obj.items():
            _validate(value, schema["additionalProperties"], defs, f"{path}.{name}")
    if isinstance(obj, list) and "items" in schema:
        for i, x in enumerate(obj):
            _validate(x, schema["items"], defs, f"{path}[{i}]")


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("BEACONRY_HOME", str(tmp_path))
    return tmp_path


def _fits(obj, name):
    defs = json_schema()["$defs"]
    _validate(obj, defs[name], defs)


def test_tool_outputs_fit_the_schema(home):
    settings.declare(
        "box",
        {
            "disk_warn_pct": {
                "default": 85,
                "type": "int",
                "min": 50,
                "max": 99,
                "unit": "%",
            }
        },
    )
    History().add(
        Notice(
            source="box",
            ts="2026-12-04T10:00:00Z",
            title="box: 1 issue(s)",
            checks=[{"key": "disk", "label": "Disk /", "status": "warn", "value": "91%"}],
            silenced=[{"key": "svc:a", "label": "a", "status": "crit", "silence": "s-1"}],
            evidence={"journal": {"caddy": "line 1\nline 2"}},
            delivery={"ok": True, "channel": "ntfy", "error": ""},
        )
    )
    tools.set_knob("box", "disk_warn_pct", 90, by="ops", reason="new disk")
    tools.set_knob("box", "renotify_hours", 12, by="ops")
    tools.silence("box", "svc:*", for_="4h", reason="upgrade", by="ops")
    s = tools.silence("box", "disk", for_="1h", reason="noise", by="ops")
    tools.unsilence("box", s["id"], by="ops")
    tools.ack("box", "all", by="ops")

    for summary in tools.list_notices("box"):
        _fits(summary, "NoticeSummary")
    _fits(tools.latest("box"), "Notice")
    _fits(tools.settings("box"), "SourceSettings")
    for v in tools.settings():
        _fits(v, "SourceSettings")
    for r in tools.audit("box"):
        _fits(r, "AuditRecord")
    for s in settings.silences("box", active_only=False):
        _fits(s, "Silence")


def test_the_answer_of_an_ack_fits_the_schema(home):
    def run(*keys, answer):
        checks = [{"key": k, "label": k, "status": "crit"} for k in keys]
        tick(checks, source="box", send=lambda n: answer, gather=lambda c: {})

    run("a", answer=True)
    _fits(tools.ack("box", "a", by="ops"), "Ack")
    run("a", "b", answer=True)
    run("a", "b", "c", answer=(False, "timed out"))
    answer = tools.ack("box", "all", by="ops")
    assert answer["uncovered"] == ["c"]
    _fits(answer, "Ack")


def test_list_filters_by_level_and_pages_with_before(home):
    h = History()
    for i, status in enumerate(["warn", "crit", "warn", "ok"]):
        h.add(
            Notice(
                source="box",
                ts=f"2026-12-04T10:0{i}:00Z",
                checks=[{"key": "k", "label": "K", "status": status}],
            )
        )
    levels = [n["level"] for n in tools.list_notices("box")]
    assert levels == ["info", "needs-action", "critical", "needs-action"]
    assert [n["level"] for n in tools.list_notices("box", level="critical")] == [
        "critical"
    ]
    first = tools.list_notices("box", limit=2)
    rest = tools.list_notices("box", before=first[-1]["id"], limit=10)
    assert [n["id"] for n in first + rest] == [n["id"] for n in tools.list_notices("box")]
    with pytest.raises(ValueError):
        tools.list_notices("box", level="loud")
    with pytest.raises(ValueError):
        tools.list_notices("box", before="nonsense")
