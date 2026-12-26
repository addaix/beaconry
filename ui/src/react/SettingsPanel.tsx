/**
 * How a source alerts, and the safe changes to it: its declared knobs and the policy
 * (each within its declared range), the active silences (end one, or add one for at most
 * 30 days with a reason), and the acknowledgements (acknowledge every critical check,
 * after a confirmation). Nothing here deletes a source or edits the history.
 *
 * Ending a silence offers undo through the provider's `offerUndo` (it puts a silence back
 * on the same checks until the same time); a knob shows its new value where it was moved,
 * with Reset beside it; adding a silence lists it at once. An acknowledgement made here names
 * the critical checks it leaves uncovered: only the answer to it says so, and the store keeps it.
 */
import { BellOff, CheckCheck, Plus, RotateCw } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { relativeTime, shortTime } from '../format';
import { knobFields } from '../knobs';
import type { Silence, SourceSettings } from '../schemas';
import { Button } from './Button';
import { useBeacons, useBeaconsContext } from './context';
import { KnobControl } from './KnobControl';
import { Confirm } from './Sheet';
import { SilenceForm } from './SilenceForm';

function Knobs({ view, part, title, note }: { view: SourceSettings; part: 'knobs' | 'policy'; title: string; note: string }) {
  const setKnob = useBeacons((s) => s.setKnob);
  const pending = useBeacons((s) => s.pending);
  const errors = useBeacons((s) => s.errors);
  const fields = useMemo(() => knobFields(view[part]), [view, part]);
  if (!fields.length) return null;
  return (
    <section className="bcn-section" aria-labelledby={`bcn-${part}`}>
      <h3 id={`bcn-${part}`}>{title}</h3>
      <p className="bcn-muted">{note}</p>
      <div className="bcn-knobs">
        {fields.map((k) => (
          <KnobControl
            key={k.name}
            knob={k}
            pending={!!pending[`knob:${view.source}:${k.name}`]}
            error={errors[`knob:${view.source}:${k.name}`]}
            onCommit={(value) => setKnob(view.source, k.name, value)}
          />
        ))}
      </div>
    </section>
  );
}

function untilFromNow(s: Silence): string | null {
  const left = Date.parse(s.until) - Date.now();
  if (!(left > 60_000)) return null;
  const h = left / 3_600_000;
  return h >= 48 ? `${Math.round(h / 24)}d` : h >= 1 ? `${Math.round(h)}h` : `${Math.ceil(left / 60_000)}m`;
}

function Silences({ view }: { view: SourceSettings }) {
  const { offerUndo } = useBeaconsContext();
  const unsilence = useBeacons((s) => s.unsilence);
  const silence = useBeacons((s) => s.silence);
  const pending = useBeacons((s) => s.pending);
  const errors = useBeacons((s) => s.errors);
  const [adding, setAdding] = useState(false);
  const active = view.silences.filter((s) => s.active !== false && !s.ended);

  const end = async (s: Silence) => {
    const ended = await unsilence(view.source, s.id);
    if (!ended || !offerUndo) return;
    const remaining = untilFromNow(s);
    offerUndo({
      message: `Silence on ${s.match} ended`,
      context: { reversal: 'compensating', cost: 'low', takesAway: true },
      undo: () =>
        remaining
          ? silence({ source: view.source, match: s.match, until: s.until, reason: s.reason }).then(Boolean)
          : false,
    });
  };

  return (
    <section className="bcn-section" aria-labelledby="bcn-silences">
      <div className="bcn-section__head">
        <h3 id="bcn-silences">Silences</h3>
        <Button icon={<Plus size={16} aria-hidden />} label="Add silence" showLabel variant="quiet" onClick={() => setAdding(true)} />
      </div>
      {active.length === 0 ? (
        <p className="bcn-muted">Nothing is silenced. A silence keeps matching checks from being pushed, for at most 30 days.</p>
      ) : (
        <ul className="bcn-items">
          {active.map((s) => (
            <li key={s.id} className="bcn-item" data-pending={pending[`unsilence:${view.source}:${s.id}`] || undefined}>
              <div className="bcn-item__main">
                <span className="bcn-item__title">
                  <BellOff size={14} aria-hidden /> <code>{s.match}</code>
                </span>
                <span className="bcn-muted">
                  until {shortTime(s.until)} ({relativeTime(s.until)}) · {s.by}
                </span>
                <span>{s.reason}</span>
                {errors[`unsilence:${view.source}:${s.id}`] ? (
                  <span className="bcn-error" role="alert">
                    {errors[`unsilence:${view.source}:${s.id}`]}
                  </span>
                ) : null}
              </div>
              <Button label="End now" onClick={() => end(s)} pending={!!pending[`unsilence:${view.source}:${s.id}`]} />
            </li>
          ))}
        </ul>
      )}
      <SilenceForm open={adding} onClose={() => setAdding(false)} source={view.source} />
    </section>
  );
}

function Acks({ view }: { view: SourceSettings }) {
  const ack = useBeacons((s) => s.ack);
  const pending = useBeacons((s) => s.pending[`ack:${view.source}:all`]);
  const error = useBeacons((s) => s.errors[`ack:${view.source}:all`]);
  const [confirming, setConfirming] = useState(false);
  const recent = [...view.acks].sort((a, b) => b.ts.localeCompare(a.ts)).slice(0, 10);
  return (
    <section className="bcn-section" aria-labelledby="bcn-acks">
      <div className="bcn-section__head">
        <h3 id="bcn-acks">Acknowledgements</h3>
        <Button
          icon={<CheckCheck size={16} aria-hidden />}
          label="Acknowledge all…"
          showLabel
          variant="quiet"
          pending={!!pending}
          onClick={() => setConfirming(true)}
        />
      </div>
      {recent.length === 0 ? (
        <p className="bcn-muted">No acknowledgements. A critical check repeats on every run until it clears or is acknowledged.</p>
      ) : (
        <ul className="bcn-items">
          {recent.map((a) => (
            <li key={a.id} className="bcn-item">
              <div className="bcn-item__main">
                <span className="bcn-item__title">{a.keys.join(', ')}</span>
                <span className="bcn-muted">
                  {shortTime(a.ts)} · {a.by}
                  {a.reason ? ` · ${a.reason}` : ''}
                </span>
                {a.uncovered?.length ? (
                  <span className="bcn-error" role="alert">
                    Not covered, their alert got no answer: {a.uncovered.join(', ')}. They repeat until they clear or
                    you acknowledge them: each from its notice, or all again once the retry arrives.
                  </span>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      )}
      {error ? (
        <p className="bcn-error" role="alert">
          {error}
        </p>
      ) : null}
      <Confirm
        open={confirming}
        title={`Acknowledge every critical check of ${view.source}?`}
        confirmLabel="Acknowledge all"
        onClose={() => setConfirming(false)}
        onConfirm={() => ack(view.source, 'all')}
      >
        <p>
          Each check that is critical now stops repeating on every run and falls back to slow reminders until it clears.
          It cannot be taken back.
        </p>
      </Confirm>
    </section>
  );
}

export interface SettingsPanelProps {
  source: string;
}

export function SettingsPanel({ source }: SettingsPanelProps) {
  const view = useBeacons((s) => s.settings[source]);
  const error = useBeacons((s) => s.settingsError);
  const load = useBeacons((s) => s.loadSettings);
  useEffect(() => {
    void load(source);
  }, [source, load]);
  if (!view) {
    if (error)
      return (
        <div className="bcn-state" role="alert">
          <p>Could not load the settings: {error}</p>
          <Button icon={<RotateCw size={16} aria-hidden />} label="Try again" showLabel onClick={() => load(source)} />
        </div>
      );
    return (
      <div aria-busy="true" aria-label="Loading the settings">
        <div className="bcn-skel" />
        <div className="bcn-skel" />
      </div>
    );
  }
  return (
    <div className="bcn-settings">
      <Silences view={view} />
      <Acks view={view} />
      <Knobs view={view} part="knobs" title="Checks" note="What the monitor declared may be tuned, within its range." />
      <Knobs view={view} part="policy" title="Alert policy" note="How often alerts repeat, resolve and retry." />
      {view.stale && Object.keys(view.stale).length ? (
        <p className="bcn-muted">Stored but no longer declared: {Object.keys(view.stale).join(', ')}</p>
      ) : null}
    </div>
  );
}
