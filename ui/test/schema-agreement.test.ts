// @vitest-environment node
/**
 * The Zod schemas agree with the JSON Schema the Python package prints (`beaconry schema`),
 * committed as `schema/beaconry.schema.json` (a Python test keeps that file current).
 *
 * Compared per record: the property names, which are required, each property's JSON
 * types, enumerations, and what array items and record values refer to. Defaults and
 * descriptions are not compared.
 */
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { z } from 'zod';
import { ENUM_SCHEMAS, RECORD_SCHEMAS } from '../src/schemas';

type JS = Record<string, any>;
const python: JS = JSON.parse(
  readFileSync(new URL('../schema/beaconry.schema.json', import.meta.url), 'utf8'),
);
const defs: JS = python.$defs;

function deref(s: JS | undefined, from: JS): JS {
  if (!s) return {};
  if (s.$ref) return deref(from[s.$ref.split('/').pop()], from);
  return s;
}

/** A comparable summary of one property schema: types, enum, and what it contains. */
function shape(s: JS | undefined, from: JS, depth = 0): unknown {
  s = deref(s, from);
  if (s.anyOf) {
    const parts = s.anyOf.map((x: JS) => shape(x, from, depth)) as JS[];
    return {
      types: [...new Set(parts.flatMap((p) => p.types ?? []))].sort(),
      enum: parts.find((p) => p.enum)?.enum,
    };
  }
  let types: string[] = s.type ? ([] as string[]).concat(s.type) : [];
  if (types.includes('integer') && types.includes('number')) types = types.filter((t) => t !== 'integer');
  const out: JS = { types: types.sort() };
  if (s.enum) out.enum = [...s.enum].sort();
  if (s.const !== undefined) out.enum = [s.const];
  if (s.items && depth < 2) out.items = shape(s.items, from, depth + 1);
  if (s.properties && depth < 2) out.props = Object.keys(s.properties).sort();
  if (s.additionalProperties && typeof s.additionalProperties === 'object' && Object.keys(s.additionalProperties).length && depth < 2)
    out.values = shape(s.additionalProperties, from, depth + 1);
  return out;
}

function record(s: JS, from: JS) {
  s = deref(s, from);
  return {
    props: Object.keys(s.properties ?? {}).sort(),
    required: [...(s.required ?? [])].sort(),
    shapes: Object.fromEntries(
      Object.entries(s.properties ?? {}).map(([k, v]) => [k, shape(v as JS, from)]),
    ),
  };
}

function zodJson(schema: z.ZodType): { root: JS; defs: JS } {
  const root = z.toJSONSchema(schema, { io: 'input', unrepresentable: 'any' }) as JS;
  return { root, defs: root.$defs ?? {} };
}

describe('Zod schemas agree with `beaconry schema`', () => {
  for (const [name, schema] of Object.entries(RECORD_SCHEMAS)) {
    it(name, () => {
      expect(defs[name], `${name} is missing from the Python schema`).toBeDefined();
      const z_ = zodJson(schema);
      const ours = record(z_.root, z_.defs);
      const theirs = record(defs[name], defs);
      // Python marks required only what has no default; Zod's input view agrees.
      expect(ours.props).toEqual(theirs.props);
      expect(ours.required).toEqual(theirs.required);
      for (const k of theirs.props) {
        expect([k, ours.shapes[k]]).toEqual([k, theirs.shapes[k]]);
      }
    });
  }
  for (const [name, schema] of Object.entries(ENUM_SCHEMAS)) {
    it(`enum ${name}`, () => {
      expect([...(schema.options as readonly string[])].sort()).toEqual([...defs[name].enum].sort());
    });
  }
  it('every Python record has a Zod schema', () => {
    const ours = new Set([...Object.keys(RECORD_SCHEMAS), ...Object.keys(ENUM_SCHEMAS)]);
    expect(Object.keys(defs).filter((k) => !ours.has(k))).toEqual([]);
  });
});
