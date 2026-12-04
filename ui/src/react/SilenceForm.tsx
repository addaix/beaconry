/**
 * Silence a check (or a glob of checks) of a source for a while, with a reason: at most
 * 30 days, which is beaconry's own limit (the server refuses longer, and says so).
 */
import { useEffect, useState } from 'react';
import { SILENCE_DURATIONS } from '../format';
import { Button } from './Button';
import { useBeacons } from './context';
import { Sheet } from './Sheet';

export interface SilenceFormProps {
  open: boolean;
  onClose: () => void;
  source: string;
  /** The check key or glob to start with. */
  match?: string;
  /** Called with the new silence once the server made it. */
  onDone?: (id: string) => void;
}

export function SilenceForm({ open, onClose, source, match: initial = '', onDone }: SilenceFormProps) {
  const silence = useBeacons((s) => s.silence);
  const error = useBeacons((s) => s.errors[`silence:${source}`]);
  const clearError = useBeacons((s) => s.clearError);
  const [match, setMatch] = useState(initial);
  const [duration, setDuration] = useState<string>('4h');
  const [reason, setReason] = useState('');
  useEffect(() => {
    if (open) {
      setMatch(initial);
      clearError(`silence:${source}`);
    }
  }, [open, initial, source, clearError]);
  const ready = match.trim() !== '' && reason.trim() !== '';
  const submit = async () => {
    if (!ready) return;
    const made = await silence({ source, match: match.trim(), for: duration, reason: reason.trim() });
    if (made) {
      setReason('');
      onDone?.(made.id);
      onClose();
    }
  };
  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={`Silence on ${source}`}
      footer={
        <>
          <Button label="Cancel" onClick={onClose} />
          <Button variant="primary" label="Silence" aria-disabled={!ready || undefined} onClick={submit}>
            Silence for {SILENCE_DURATIONS.find((d) => d.value === duration)?.label}
          </Button>
        </>
      }
    >
      <form
        className="bcn-form"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <label className="bcn-field">
          <span>Check key or pattern</span>
          <input
            value={match}
            onChange={(e) => setMatch(e.target.value)}
            placeholder="disk, svc:*"
            autoCapitalize="off"
            autoCorrect="off"
            spellCheck={false}
          />
          <small>A key, or a pattern with * (svc:* covers every service check).</small>
        </label>
        <fieldset className="bcn-choice">
          <legend>For</legend>
          <div className="bcn-choice__opts">
            {SILENCE_DURATIONS.map((d) => (
              <button
                key={d.value}
                type="button"
                className="bcn-chip"
                aria-pressed={duration === d.value}
                onClick={() => setDuration(d.value)}
              >
                {d.label}
              </button>
            ))}
          </div>
        </fieldset>
        <label className="bcn-field">
          <span>Reason</span>
          <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="planned upgrade" />
          <small>Required: it is kept in the audit with your name.</small>
        </label>
        {error ? (
          <p className="bcn-error" role="alert">
            {error}
          </p>
        ) : null}
      </form>
    </Sheet>
  );
}
