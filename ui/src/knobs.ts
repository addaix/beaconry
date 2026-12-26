/**
 * A source's tunable knobs, as a Zod schema and as zodal-dials field configs.
 *
 * beaconry declares its knobs at run time (type, default, min, max, help, unit), so the
 * Zod schema is built from that declaration: `knobSchema` makes one field's schema,
 * `knobsSchema` the object of a whole section, and `knobFields` hands it to
 * `@zodal/dials-ui`, which picks each field's widget (a bounded number becomes a slider,
 * a boolean a switch) and carries its bounds. The same schema checks a value before it
 * is sent; the server checks it again, and its refusal is the one that counts.
 */
import { defineDials } from '@zodal/dials-core';
import { describeSettings, type SettingFieldConfig } from '@zodal/dials-ui';
import { z } from 'zod';
import type { KnobEntry, KnobSpec } from './schemas';

/** The Zod schema of one declared knob: its type and range, its help as description. */
export function knobSchema(spec: KnobSpec): z.ZodType {
  let s: z.ZodType;
  if (spec.type === 'bool') s = z.boolean();
  else if (spec.type === 'str') s = z.string();
  else {
    let n = spec.type === 'int' ? z.int() : z.number();
    if (spec.min !== undefined) n = n.min(spec.min);
    if (spec.max !== undefined) n = n.max(spec.max);
    s = n;
  }
  return spec.help ? s.describe(spec.help) : s;
}

/** The Zod object of a section of knobs (name -> knob schema). */
export function knobsSchema(entries: Record<string, KnobSpec>): z.ZodObject<z.ZodRawShape> {
  return z.object(Object.fromEntries(Object.entries(entries).map(([k, v]) => [k, knobSchema(v)])));
}

/** A knob, ready to render: its declaration, its current value and its dials field. */
export interface KnobField {
  name: string;
  entry: KnobEntry;
  field: SettingFieldConfig;
  /** The step a slider or a number field moves by. */
  step: number;
  /**
   * The ends a slider counts its steps between: multiples of the step, so that it stops at
   * round values. They can lie just outside the knob's range: `withinRange` brings a value back.
   */
  track?: { min: number; max: number };
}

function stepFor(e: KnobEntry): number {
  if (e.type === 'int') return 1;
  const span = (e.max ?? 0) - (e.min ?? 0);
  if (span > 100) return 1;
  if (span > 10) return 0.5;
  return 0.25;
}

/**
 * A browser counts the steps of a range input from its `min`, so from 0.25 a step of 1 would
 * only ever give x.25. Hence the track starts and ends on multiples of the step.
 */
function trackFor({ min, max }: KnobSpec, step: number): KnobField['track'] {
  if (min === undefined || max === undefined) return undefined;
  return { min: Math.floor(min / step) * step, max: Math.ceil(max / step) * step };
}

/** `value`, or the end of the knob's range it lies beyond. */
export function withinRange({ min = -Infinity, max = Infinity }: KnobSpec, value: number): number {
  return Math.min(Math.max(value, min), max);
}

/** The fields of a section of knobs, in declaration order, widgets chosen by zodal-dials. */
export function knobFields(entries: Record<string, KnobEntry>): KnobField[] {
  const dials = defineDials(knobsSchema(entries));
  const byKey = new Map(describeSettings(dials).map((f) => [String(f.key), f]));
  return Object.entries(entries).map(([name, entry]) => {
    const step = stepFor(entry);
    return { name, entry, field: byKey.get(name)!, step, track: trackFor(entry, step) };
  });
}

/**
 * The value as the knob's type (form inputs give text), or an error message in the words
 * of the knob's schema.
 */
export function parseKnobValue(
  spec: KnobSpec,
  raw: unknown,
): { ok: true; value: unknown } | { ok: false; error: string } {
  let v = raw;
  if (typeof raw === 'string' && (spec.type === 'int' || spec.type === 'float')) {
    v = raw.trim() === '' ? Number.NaN : Number(raw);
  }
  const r = knobSchema(spec).safeParse(v);
  return r.success ? { ok: true, value: r.data } : { ok: false, error: r.error.issues[0]?.message ?? 'invalid' };
}
