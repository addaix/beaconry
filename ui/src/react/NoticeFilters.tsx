/**
 * Editing the notice filters: a filter sheet (source, level, kind, time) and the applied
 * filters as removable chips. The search field is separate (`NoticeSearch`) so a host
 * can put it on its bar. Every change goes through `onChange`, so the host can keep the
 * filters in the URL; `useBeacons((s) => s.filters)` reads the applied ones.
 */
import { Search, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { KIND_WORDS, LEVEL_WORDS, SINCE_OPTIONS } from '../format';
import { LEVELS, NOTICE_KINDS, type Level, type NoticeKind } from '../schemas';
import type { NoticeFilters as Filters } from '../store';
import { Button } from './Button';
import { useBeacons } from './context';
import { Sheet } from './Sheet';

export function activeFilterCount(f: Filters): number {
  return (['source', 'level', 'kind', 'since'] as const).filter((k) => f[k]).length;
}

function Choice<T extends string>({
  legend,
  value,
  options,
  onPick,
}: {
  legend: string;
  value: T | undefined;
  options: { value: T | ''; label: string }[];
  onPick: (v: T | undefined) => void;
}) {
  return (
    <fieldset className="bcn-choice">
      <legend>{legend}</legend>
      <div className="bcn-choice__opts">
        {options.map((o) => (
          <button
            key={o.value || 'any'}
            type="button"
            className="bcn-chip"
            aria-pressed={(value ?? '') === o.value}
            onClick={() => onPick((o.value || undefined) as T | undefined)}
          >
            {o.label}
          </button>
        ))}
      </div>
    </fieldset>
  );
}

export interface FilterSheetProps {
  open: boolean;
  onClose: () => void;
  filters: Filters;
  onChange: (f: Filters) => void;
}

/** The filter sheet. Each choice applies at once; the list behind it updates. */
export function FilterSheet({ open, onClose, filters, onChange }: FilterSheetProps) {
  const sources = useBeacons((s) => s.sources);
  const count = useBeacons((s) => s.notices.length);
  const exhausted = useBeacons((s) => s.exhausted);
  const set = (patch: Partial<Filters>) => onChange({ ...filters, ...patch });
  return (
    <Sheet
      open={open}
      onClose={onClose}
      title="Filter notices"
      footer={
        <Button variant="primary" label="Show notices" onClick={onClose}>
          {exhausted ? `Show ${count} notice${count === 1 ? '' : 's'}` : 'Show notices'}
        </Button>
      }
    >
      {sources.length > 1 ? (
        <Choice
          legend="Source"
          value={filters.source}
          options={[{ value: '', label: 'All' }, ...sources.map((s) => ({ value: s, label: s }))]}
          onPick={(source) => set({ source })}
        />
      ) : null}
      <Choice<Level>
        legend="Level"
        value={filters.level}
        options={[{ value: '', label: 'Any' }, ...[...LEVELS].reverse().map((l) => ({ value: l, label: LEVEL_WORDS[l] }))]}
        onPick={(level) => set({ level })}
      />
      <Choice<NoticeKind>
        legend="Kind"
        value={filters.kind}
        options={[{ value: '', label: 'Any' }, ...NOTICE_KINDS.map((k) => ({ value: k, label: KIND_WORDS[k] }))]}
        onPick={(kind) => set({ kind })}
      />
      <Choice<string>
        legend="When"
        value={filters.since}
        options={SINCE_OPTIONS.map((o) => ({ value: o.value, label: o.label }))}
        onPick={(since) => set({ since })}
      />
    </Sheet>
  );
}

/** The applied filters as chips, each removable. Renders nothing when none apply. */
export function FilterChips({ filters, onChange }: { filters: Filters; onChange: (f: Filters) => void }) {
  const chips: [keyof Filters, string][] = [];
  if (filters.source) chips.push(['source', filters.source]);
  if (filters.level) chips.push(['level', LEVEL_WORDS[filters.level]]);
  if (filters.kind) chips.push(['kind', KIND_WORDS[filters.kind]]);
  if (filters.since) chips.push(['since', SINCE_OPTIONS.find((o) => o.value === filters.since)?.label ?? filters.since]);
  if (filters.q) chips.push(['q', `“${filters.q}”`]);
  if (!chips.length) return null;
  return (
    <div className="bcn-chips" aria-label="Applied filters">
      {chips.map(([k, label]) => (
        <button
          key={k}
          type="button"
          className="bcn-chip bcn-chip--applied"
          aria-label={`Remove filter: ${label}`}
          onClick={() => onChange({ ...filters, [k]: undefined })}
        >
          {label} <X size={14} aria-hidden />
        </button>
      ))}
    </div>
  );
}

/**
 * The search field: applies after a short pause in typing (and on Enter), keeps its text
 * while results load, and clears with its own button.
 */
export function NoticeSearch({
  value,
  onSearch,
  autoFocus,
  onDone,
}: {
  value: string;
  onSearch: (q: string) => void;
  autoFocus?: boolean;
  onDone?: () => void;
}) {
  const [text, setText] = useState(value);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => setText(value), [value]);
  useEffect(() => () => clearTimeout(timer.current), []);
  const apply = (q: string) => {
    clearTimeout(timer.current);
    if (q.trim() !== value) onSearch(q.trim());
  };
  return (
    <form
      role="search"
      className="bcn-search"
      onSubmit={(e) => {
        e.preventDefault();
        apply(text);
        onDone?.();
      }}
    >
      <Search size={16} aria-hidden className="bcn-search__icon" />
      <input
        type="search"
        aria-label="Search notices"
        placeholder="Search titles, checks, values"
        value={text}
        autoFocus={autoFocus}
        onChange={(e) => {
          setText(e.target.value);
          clearTimeout(timer.current);
          const q = e.target.value;
          timer.current = setTimeout(() => apply(q), 350);
        }}
        onBlur={() => {
          apply(text);
          onDone?.();
        }}
        onKeyDown={(e) => {
          if (e.key === 'Escape') onDone?.();
        }}
      />
    </form>
  );
}
