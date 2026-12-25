/**
 * Zod schemas for beaconry's records, mirroring the Python package.
 *
 * The Python package is the source of truth: `beaconry schema` prints the JSON Schema of
 * every record, committed as `schema/beaconry.schema.json`, and `test/schema-agreement.test.ts`
 * fails when these schemas and that file disagree (a property, a required field, a type
 * or an enumeration). Change the Python model first, regenerate the file, then follow here.
 *
 * Fields that Python always sends but that carry a default are `.default()` here, so a
 * record from an older server still parses.
 */
import { z } from 'zod';

export const STATUSES = ['ok', 'warn', 'crit'] as const;
export const LEVELS = ['info', 'needs-action', 'critical'] as const;
export const NOTICE_KINDS = ['alert', 'reminder', 'resolved', 'recovered', 'test'] as const;
export const KNOB_TYPES = ['int', 'float', 'str', 'bool'] as const;
export const AUDIT_WHATS = ['knob', 'policy', 'silence', 'unsilence', 'ack'] as const;

export const Status = z.enum(STATUSES);
export const Level = z.enum(LEVELS);
export const NoticeKind = z.enum(NOTICE_KINDS);
export const KnobType = z.enum(KNOB_TYPES);
export const AuditWhat = z.enum(AUDIT_WHATS);

const checkShape = {
  key: z.string(),
  label: z.string(),
  status: Status.default('ok'),
  value: z.string().default(''),
  detail: z.string().default(''),
  remedy: z.string().default(''),
  cause: z.string().default(''),
  volatile: z.boolean().default(false),
  evidence_units: z.array(z.string()).default([]),
  level: z.enum(['', ...LEVELS]).default(''),
};

/** One measurement of one thing (Python: `beaconry.model.Check`). */
export const Check = z.object(checkShape);

/** A failing check a silence kept out of a notice, with the silence's id. */
export const SilencedCheck = z.object({ ...checkShape, silence: z.string() });

/** One notification, with the checks that caused it and the evidence gathered when sent. */
export const Notice = z.object({
  source: z.string().default(''),
  ts: z.string().default(''),
  kind: NoticeKind.default('alert'),
  title: z.string().default(''),
  body: z.string().default(''),
  priority: z.string().default('default'),
  tags: z.array(z.string()).default([]),
  checks: z.array(Check).default([]),
  silenced: z.array(SilencedCheck).default([]),
  evidence: z
    .looseObject({ journal: z.record(z.string(), z.string().nullable()).optional() })
    .default({}),
  delivery: z
    .looseObject({
      ok: z.boolean().optional(),
      channel: z.string().optional(),
      error: z.string().nullable().optional(),
    })
    .default({}),
  id: z.string().default(''),
});

/** One line of a notice list (Python: `beaconry.tools.list_notices`). */
export const NoticeSummary = z.object({
  id: z.string(),
  source: z.string(),
  ts: z.string(),
  kind: NoticeKind,
  level: Level,
  title: z.string(),
  priority: z.string(),
  delivered: z.boolean(),
  checks: z.int(),
});

/** How alerts repeat (Python: `beaconry.model.Policy`). */
export const Policy = z.object({
  renotify_hours: z.number().default(6),
  renotify_max_hours: z.number().default(24),
  recover_ticks: z.int().default(3),
  retry_minutes: z.number().default(30),
  group_minutes: z.number().default(60),
});

const specShape = {
  type: KnobType,
  default: z.unknown(),
  min: z.number().optional(),
  max: z.number().optional(),
  help: z.string().optional(),
  unit: z.string().optional(),
};

/** What may be tuned, and within what (Python: `beaconry.settings.declare`). */
export const KnobSpec = z.object(specShape);

/** A knob or policy field as the settings view shows it: its declaration and value. */
export const KnobEntry = z.object({ ...specShape, value: z.unknown(), overridden: z.boolean() });

/** A silence: which checks, until when, who and why; `active` in views. */
export const Silence = z.object({
  id: z.string(),
  match: z.string(),
  until: z.string(),
  reason: z.string(),
  by: z.string(),
  created: z.string(),
  ended: z.string().optional(),
  ended_by: z.string().optional(),
  active: z.boolean().optional(),
});

/** An acknowledgement of critical checks; `uncovered`, in the answer to one, lists those that still repeat. */
export const Ack = z.object({
  id: z.string(),
  keys: z.array(z.string()),
  ts: z.string(),
  by: z.string(),
  reason: z.string().nullable().optional(),
  uncovered: z.array(z.string()).optional(),
});

/** How a source alerts (Python: `beaconry.settings.view`). */
export const SourceSettings = z.object({
  source: z.string(),
  knobs: z.record(z.string(), KnobEntry),
  policy: z.record(z.string(), KnobEntry),
  silences: z.array(Silence),
  acks: z.array(Ack),
  stale: z.record(z.string(), z.unknown()).optional(),
});

/** One settings change, as the audit records it. */
export const AuditRecord = z.object({
  ts: z.string(),
  source: z.string(),
  what: AuditWhat,
  name: z.string(),
  old: z.unknown(),
  new: z.unknown(),
  by: z.string(),
  reason: z.string().nullable().optional(),
});

/** A page of notices: the items, and the cursor of the next page (null at the end). */
export const NoticePage = z.object({
  items: z.array(NoticeSummary),
  next_cursor: z.string().nullable(),
});

/** Every schema that mirrors a Python record, by its name in the JSON Schema's `$defs`. */
export const RECORD_SCHEMAS = {
  Check,
  SilencedCheck,
  Notice,
  NoticeSummary,
  Policy,
  KnobSpec,
  KnobEntry,
  Silence,
  Ack,
  SourceSettings,
  AuditRecord,
} as const;

export const ENUM_SCHEMAS = { Status, Level, NoticeKind, KnobType, AuditWhat } as const;

export type Status = z.infer<typeof Status>;
export type Level = z.infer<typeof Level>;
export type NoticeKind = z.infer<typeof NoticeKind>;
export type KnobType = z.infer<typeof KnobType>;
export type AuditWhat = z.infer<typeof AuditWhat>;
export type Check = z.infer<typeof Check>;
export type SilencedCheck = z.infer<typeof SilencedCheck>;
export type Notice = z.infer<typeof Notice>;
export type NoticeSummary = z.infer<typeof NoticeSummary>;
export type Policy = z.infer<typeof Policy>;
export type KnobSpec = z.infer<typeof KnobSpec>;
export type KnobEntry = z.infer<typeof KnobEntry>;
export type Silence = z.infer<typeof Silence>;
export type Ack = z.infer<typeof Ack>;
export type SourceSettings = z.infer<typeof SourceSettings>;
export type AuditRecord = z.infer<typeof AuditRecord>;
export type NoticePage = z.infer<typeof NoticePage>;
