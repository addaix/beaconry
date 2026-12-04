/**
 * Small display helpers: times relative to now, absolute times, durations, the words for
 * levels and kinds. Pure, so the same text shows in every component and every test.
 */
import type { Level, NoticeKind } from './schemas';

export const LEVEL_WORDS: Record<Level, string> = {
  critical: 'Critical',
  'needs-action': 'Needs action',
  info: 'Info',
};

export const KIND_WORDS: Record<NoticeKind, string> = {
  alert: 'Alert',
  reminder: 'Reminder',
  resolved: 'Resolved',
  recovered: 'Recovered',
  test: 'Test',
};

/** The options of the "since" filter: a duration beaconry understands, and its words. */
export const SINCE_OPTIONS = [
  { value: '24h', label: 'Last 24 hours' },
  { value: '7d', label: 'Last 7 days' },
  { value: '30d', label: 'Last 30 days' },
  { value: '', label: 'Any time' },
] as const;

/** Silence lengths offered in the form (beaconry caps a silence at 30 days). */
export const SILENCE_DURATIONS = [
  { value: '1h', label: '1 hour' },
  { value: '4h', label: '4 hours' },
  { value: '1d', label: '1 day' },
  { value: '7d', label: '7 days' },
  { value: '30d', label: '30 days' },
] as const;

const UNITS: [number, string][] = [
  [86400, 'd'],
  [3600, 'h'],
  [60, 'min'],
];

/** `"3 h ago"`, `"in 2 d"`, `"just now"` from an ISO time. */
export function relativeTime(iso: string, now: number = Date.now()): string {
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return iso;
  const secs = Math.round((t - now) / 1000);
  const abs = Math.abs(secs);
  if (abs < 60) return 'just now';
  for (const [size, unit] of UNITS) {
    if (abs >= size) {
      const n = Math.floor(abs / size);
      return secs < 0 ? `${n} ${unit} ago` : `in ${n} ${unit}`;
    }
  }
  return iso;
}

/** A local date and time, short: `"Dec 4, 10:15"`. */
export function shortTime(iso: string): string {
  const t = new Date(iso);
  if (Number.isNaN(t.getTime())) return iso;
  return t.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

/** A value with its unit: `"12 h"`, `"85 %"` (no space before %), `"on"` for true. */
export function withUnit(value: unknown, unit?: string): string {
  if (typeof value === 'boolean') return value ? 'on' : 'off';
  const v = typeof value === 'number' ? String(Math.round(value * 100) / 100) : String(value ?? '');
  if (!unit) return v;
  return unit === '%' ? `${v}%` : `${v} ${unit}`;
}

/** A knob name in words: `renotify_hours` -> `Renotify hours`. */
export function humanize(name: string): string {
  let s = name.replace(/_/g, ' ').trim();
  // An environment-style name (DISK_WARN_PCT) reads as a sentence, not a shout.
  if (s === s.toUpperCase()) s = s.toLowerCase();
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** What an audit record changed, in one short line. */
export function brief(x: unknown): string {
  if (x === null || x === undefined) return '–';
  if (typeof x === 'object') {
    const o = x as Record<string, unknown>;
    if (typeof o.match === 'string') return o.match;
    if (Array.isArray(o.keys)) return (o.keys as string[]).join(', ');
    if (typeof o.id === 'string') return o.id;
    return JSON.stringify(x);
  }
  return String(x);
}
