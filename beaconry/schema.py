"""JSON Schema for every record beaconry hands to another program.

beaconry's records are Python dataclasses and dicts (:mod:`beaconry.model`,
:mod:`beaconry.settings`, :mod:`beaconry.tools`). A program in another language (the
TypeScript package in this repository's ``ui/`` folder, say) needs the same shapes, and
two hand-written copies drift. So this module states them once, as JSON Schema, derived
from the dataclasses and the module constants wherever it can, and ``beaconry schema``
prints it. The other language checks its own types against that output in its tests.

The ``$defs``: ``Check``, ``SilencedCheck``, ``Notice``, ``NoticeSummary``, ``Policy``,
``KnobSpec``, ``KnobEntry``, ``Silence``, ``Ack``, ``SourceSettings``, ``AuditRecord``,
plus the enumerations ``Status``, ``Level``, ``NoticeKind``, ``KnobType``, ``AuditWhat``.

>>> s = json_schema()
>>> sorted(s["$defs"]["Level"]["enum"])
['critical', 'info', 'needs-action']
>>> s["$defs"]["Check"]["required"]
['key', 'label']
>>> s["$defs"]["NoticeSummary"]["properties"]["level"]
{'$ref': '#/$defs/Level'}
"""

from __future__ import annotations

from typing import Any
from dataclasses import MISSING, fields

from beaconry.model import LEVELS, NOTICE_KINDS, STATUS_RANK, Check, Notice, Policy
from beaconry.settings import KNOB_TYPES

SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"

#: What each settings change is, as the audit records it.
AUDIT_WHATS = ("knob", "policy", "silence", "unsilence", "ack")

_ANY: dict[str, Any] = {}
_STR = {"type": "string"}
_NULLABLE_STR = {"type": ["string", "null"]}
_STRS = {"type": "array", "items": _STR}

#: The JSON type of a dataclass field, from its (string) annotation.
_JSON_TYPES = {
    "str": _STR,
    "bool": {"type": "boolean"},
    "int": {"type": "integer"},
    "float": {"type": "number"},
    "tuple": _STRS,
    "list": {"type": "array"},
    "dict": {"type": "object"},
}


def _ref(name: str) -> dict[str, Any]:
    return {"$ref": f"#/$defs/{name}"}


def _from_dataclass(
    cls, overrides: dict[str, Any], *, description: str = ""
) -> dict[str, Any]:
    """An object schema from a dataclass: one property per field, typed from its
    annotation unless ``overrides`` names it; fields with no default are required."""
    props, required = {}, []
    for f in fields(cls):
        prop = overrides.get(f.name) or _JSON_TYPES[str(f.type).split("[")[0]]
        props[f.name] = dict(prop)
        if f.default is MISSING and f.default_factory is MISSING:
            required.append(f.name)
    out = {"type": "object", "properties": props, "required": required}
    if description:
        out["description"] = description
    return out


def _obj(
    props: dict[str, Any], required, *, description: str = "", extra=None
) -> dict[str, Any]:
    out = {"type": "object", "properties": props, "required": list(required)}
    if extra is not None:
        out["additionalProperties"] = extra
    if description:
        out["description"] = description
    return out


def json_schema() -> dict[str, Any]:
    """The JSON Schema (draft 2020-12) of beaconry's records, as a dict."""
    check = _from_dataclass(
        Check,
        {"status": _ref("Status"), "level": {"type": "string", "enum": ["", *LEVELS]}},
        description="One measurement of one thing (beaconry.model.Check).",
    )
    silenced = {
        "type": "object",
        "properties": {**check["properties"], "silence": _STR},
        "required": [*check["required"], "silence"],
        "description": "A failing check a silence kept out of a notice, with its id.",
    }
    notice = _from_dataclass(
        Notice,
        {
            "kind": _ref("NoticeKind"),
            "checks": {"type": "array", "items": _ref("Check")},
            "silenced": {"type": "array", "items": _ref("SilencedCheck")},
            "evidence": _obj(
                {
                    "journal": {
                        "type": "object",
                        "additionalProperties": _NULLABLE_STR,
                    }
                },
                [],
                extra=True,
            ),
            "delivery": _obj(
                {"ok": {"type": "boolean"}, "channel": _STR, "error": _NULLABLE_STR},
                [],
                extra=True,
            ),
        },
        description="One notification, as delivered, with its evidence (beaconry.model.Notice).",
    )
    summary = _obj(
        {
            "id": _STR,
            "source": _STR,
            "ts": _STR,
            "kind": _ref("NoticeKind"),
            "level": _ref("Level"),
            "title": _STR,
            "priority": _STR,
            "delivered": {"type": "boolean"},
            "checks": {"type": "integer"},
        },
        [
            "id",
            "source",
            "ts",
            "kind",
            "level",
            "title",
            "priority",
            "delivered",
            "checks",
        ],
        description="One line of a notice list (beaconry.tools.list_notices).",
    )
    policy = _from_dataclass(
        Policy, {}, description="How alerts repeat (beaconry.model.Policy)."
    )
    spec_props = {
        "type": _ref("KnobType"),
        "default": _ANY,
        "min": {"type": "number"},
        "max": {"type": "number"},
        "help": _STR,
        "unit": _STR,
    }
    knob_spec = _obj(
        spec_props,
        ["type", "default"],
        description="What may be tuned, and within what (beaconry.settings.declare).",
    )
    knob_entry = _obj(
        {**spec_props, "value": _ANY, "overridden": {"type": "boolean"}},
        ["type", "default", "value", "overridden"],
        description="A knob or policy field as beaconry.settings.view shows it.",
    )
    silence = _obj(
        {
            "id": _STR,
            "match": _STR,
            "until": _STR,
            "reason": _STR,
            "by": _STR,
            "created": _STR,
            "ended": _STR,
            "ended_by": _STR,
            "active": {"type": "boolean"},
        },
        ["id", "match", "until", "reason", "by", "created"],
        description="A silence (beaconry.settings.silence); ``active`` in views.",
    )
    ack = _obj(
        {
            "id": _STR,
            "keys": _STRS,
            "ts": _STR,
            "by": _STR,
            "reason": _NULLABLE_STR,
            "uncovered": _STRS,
        },
        ["id", "keys", "ts", "by"],
        description="An acknowledgement of critical checks (beaconry.settings.ack); "
        "``uncovered``, in the answer of beaconry.tools.ack, lists those that still repeat.",
    )
    source_settings = _obj(
        {
            "source": _STR,
            "knobs": {"type": "object", "additionalProperties": _ref("KnobEntry")},
            "policy": {"type": "object", "additionalProperties": _ref("KnobEntry")},
            "silences": {"type": "array", "items": _ref("Silence")},
            "acks": {"type": "array", "items": _ref("Ack")},
            "stale": {"type": "object"},
        },
        ["source", "knobs", "policy", "silences", "acks"],
        description="How a source alerts (beaconry.settings.view).",
    )
    audit_record = _obj(
        {
            "ts": _STR,
            "source": _STR,
            "what": _ref("AuditWhat"),
            "name": _STR,
            "old": _ANY,
            "new": _ANY,
            "by": _STR,
            "reason": _NULLABLE_STR,
        },
        ["ts", "source", "what", "name", "old", "new", "by"],
        description="One settings change (beaconry.settings.audit).",
    )
    return {
        "$schema": SCHEMA_DIALECT,
        "title": "beaconry records",
        "$defs": {
            "Status": {"type": "string", "enum": list(STATUS_RANK)},
            "Level": {"type": "string", "enum": list(LEVELS)},
            "NoticeKind": {"type": "string", "enum": list(NOTICE_KINDS)},
            "KnobType": {"type": "string", "enum": list(KNOB_TYPES)},
            "AuditWhat": {"type": "string", "enum": list(AUDIT_WHATS)},
            "Check": check,
            "SilencedCheck": silenced,
            "Notice": notice,
            "NoticeSummary": summary,
            "Policy": policy,
            "KnobSpec": knob_spec,
            "KnobEntry": knob_entry,
            "Silence": silence,
            "Ack": ack,
            "SourceSettings": source_settings,
            "AuditRecord": audit_record,
        },
    }
