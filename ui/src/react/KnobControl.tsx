/**
 * One knob, rendered from its zodal-dials field: a slider for a bounded number (a ghost
 * mark at the saved value while dragging, the value beside it, committed once on
 * release), a number field for an unbounded one, a switch for a boolean, a text field
 * for text. "Reset" puts the default back (which removes the override).
 */
import { RotateCcw } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';
import { humanize, withUnit } from '../format';
import { parseKnobValue, withinRange, type KnobField } from '../knobs';
import { Button } from './Button';

/** Half the width of the browser's range thumb (16 px in Chromium and WebKit). */
const THUMB_HALF_PX = 8;

export interface KnobControlProps {
  knob: KnobField;
  pending?: boolean;
  error?: string;
  /** Commit a value; resolves true when the server took it. */
  onCommit: (value: unknown) => Promise<boolean>;
}

export function KnobControl({ knob, pending, error, onCommit }: KnobControlProps) {
  const { name, entry, field, step, track } = knob;
  const id = useId();
  const saved = entry.value;
  const [draft, setDraft] = useState<unknown>(saved);
  const [local, setLocal] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  // Whether the person moved the slider since the last saved value. The browser rounds a
  // range input's own value to its step grid, so it can differ from a value nobody touched.
  const moved = useRef(false);
  useEffect(() => {
    if (dragging) return;
    setDraft(saved);
    moved.current = false;
  }, [saved, dragging]);

  const commit = async (raw: unknown) => {
    const parsed = parseKnobValue(entry, raw);
    if (!parsed.ok) {
      setLocal(parsed.error);
      return;
    }
    setLocal(null);
    if (parsed.value === saved) return;
    await onCommit(parsed.value);
  };

  const commitMove = (input: HTMLInputElement) => {
    if (moved.current) void commit(withinRange(entry, Number(input.value)));
  };

  const label = humanize(name);
  const help = entry.help ? <small id={`${id}-help`}>{entry.help}</small> : null;
  const shown = error || local;
  let control: React.ReactNode;

  if (field.widget === 'slider' && track) {
    const { min, max } = track;
    // At an end of its range the thumb stands at that end of the track: the browser would round the
    // end itself to a step, which can be another value.
    const at = Number(draft) === entry.min ? min : Number(draft) === entry.max ? max : Number(draft);
    const pct = ((Number(saved) - min) / (max - min || 1)) * 100;
    // The native thumb is inset by half its width at each end; the ghost is inset the same.
    const ghostLeft = `calc(${pct}% + ${THUMB_HALF_PX - (pct / 50) * THUMB_HALF_PX}px)`;
    control = (
      <div className="bcn-slider">
        <div className="bcn-slider__track">
          {dragging && draft !== saved ? (
            <span className="bcn-slider__ghost" style={{ left: ghostLeft }} aria-hidden="true" />
          ) : null}
          <input
            id={id}
            type="range"
            min={min}
            max={max}
            step={step}
            value={at}
            aria-describedby={entry.help ? `${id}-help` : undefined}
            aria-valuetext={withUnit(draft, entry.unit)}
            onPointerDown={() => setDragging(true)}
            onChange={(e) => {
              moved.current = true;
              setDraft(withinRange(entry, Number(e.target.value)));
            }}
            onPointerUp={(e) => {
              setDragging(false);
              commitMove(e.currentTarget);
            }}
            onPointerCancel={() => setDragging(false)}
            onKeyUp={(e) => commitMove(e.currentTarget)}
            onBlur={(e) => {
              setDragging(false);
              commitMove(e.currentTarget);
            }}
          />
        </div>
        <output htmlFor={id} className="bcn-slider__value">
          {withUnit(draft, entry.unit)}
        </output>
      </div>
    );
  } else if (field.widget === 'switch') {
    control = (
      <input
        id={id}
        type="checkbox"
        role="switch"
        className="bcn-switch"
        checked={Boolean(draft)}
        onChange={(e) => {
          setDraft(e.target.checked);
          void commit(e.target.checked);
        }}
      />
    );
  } else {
    const numeric = entry.type === 'int' || entry.type === 'float';
    control = (
      <div className="bcn-inline">
        <input
          id={id}
          className="bcn-input"
          type={numeric ? 'number' : 'text'}
          inputMode={numeric ? 'decimal' : undefined}
          step={numeric ? step : undefined}
          min={entry.min}
          max={entry.max}
          value={String(draft ?? '')}
          aria-describedby={entry.help ? `${id}-help` : undefined}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={(e) => void commit(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') void commit((e.target as HTMLInputElement).value);
          }}
        />
        {entry.unit ? <span className="bcn-muted">{entry.unit}</span> : null}
      </div>
    );
  }

  return (
    <div className="bcn-knob" data-pending={pending || undefined} aria-busy={pending || undefined}>
      <div className="bcn-knob__head">
        <label htmlFor={id}>{label}</label>
        {entry.overridden ? (
          <Button
            icon={<RotateCcw size={14} aria-hidden />}
            label={`Reset to ${withUnit(entry.default, entry.unit)}`}
            showLabel
            variant="quiet"
            className="bcn-knob__reset"
            onClick={() => commit(entry.default)}
          />
        ) : (
          <span className="bcn-muted bcn-knob__default">default</span>
        )}
      </div>
      {control}
      {help}
      {shown ? (
        <p className="bcn-error" role="alert">
          {shown}
        </p>
      ) : null}
    </div>
  );
}
