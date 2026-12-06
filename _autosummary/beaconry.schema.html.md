# beaconry.schema

JSON Schema for every record beaconry hands to another program.

beaconry’s records are Python dataclasses and dicts ([`beaconry.model`](beaconry.model.html.md#module-beaconry.model),
[`beaconry.settings`](beaconry.settings.html.md#module-beaconry.settings), [`beaconry.tools`](beaconry.tools.html.md#module-beaconry.tools)). A program in another language (the
TypeScript package in this repository’s `ui/` folder, say) needs the same shapes, and
two hand-written copies drift. So this module states them once, as JSON Schema, derived
from the dataclasses and the module constants wherever it can, and `beaconry schema`
prints it. The other language checks its own types against that output in its tests.

The `$defs`: `Check`, `SilencedCheck`, `Notice`, `NoticeSummary`, `Policy`,
`KnobSpec`, `KnobEntry`, `Silence`, `Ack`, `SourceSettings`, `AuditRecord`,
plus the enumerations `Status`, `Level`, `NoticeKind`, `KnobType`, `AuditWhat`.

```pycon
>>> s = json_schema()
>>> sorted(s["$defs"]["Level"]["enum"])
['critical', 'info', 'needs-action']
>>> s["$defs"]["Check"]["required"]
['key', 'label']
>>> s["$defs"]["NoticeSummary"]["properties"]["level"]
{'$ref': '#/$defs/Level'}
```

### Module Attributes

| [`AUDIT_WHATS`](#beaconry.schema.AUDIT_WHATS)   | What each settings change is, as the audit records it.   |
|----------------------------------------------------------------|----------------------------------------------------------|

### Functions

| [`json_schema`](#beaconry.schema.json_schema)()   | The JSON Schema (draft 2020-12) of beaconry's records, as a dict.   |
|------------------------------------------------------------------|---------------------------------------------------------------------|

### beaconry.schema.AUDIT_WHATS *= ('knob', 'policy', 'silence', 'unsilence', 'ack')*

What each settings change is, as the audit records it.

### beaconry.schema.json_schema()

The JSON Schema (draft 2020-12) of beaconry’s records, as a dict.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]
