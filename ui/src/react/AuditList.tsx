/** Who changed what, from what, to what, and why: the settings audit, newest first. */
import { RotateCw } from 'lucide-react';
import { useEffect } from 'react';
import { brief, humanize, shortTime } from '../format';
import type { AuditWhat } from '../schemas';
import { Button } from './Button';
import { useBeacons } from './context';

const WHAT: Record<AuditWhat, string> = {
  knob: 'Set',
  policy: 'Set',
  silence: 'Silenced',
  unsilence: 'Ended silence',
  ack: 'Acknowledged',
};

export function AuditList({ source }: { source?: string }) {
  const records = useBeacons((s) => s.audit);
  const status = useBeacons((s) => s.auditStatus);
  const load = useBeacons((s) => s.loadAudit);
  useEffect(() => {
    void load(source);
  }, [source, load]);
  if (status === 'error')
    return (
      <div className="bcn-state" role="alert">
        <p>Could not load the audit.</p>
        <Button icon={<RotateCw size={16} aria-hidden />} label="Try again" showLabel onClick={() => load(source)} />
      </div>
    );
  if (status === 'loading' && !records.length)
    return (
      <div aria-busy="true" aria-label="Loading the audit">
        <div className="bcn-skel" />
        <div className="bcn-skel" />
      </div>
    );
  if (!records.length) return <div className="bcn-state"><p>No changes yet.</p></div>;
  return (
    <ol className="bcn-items bcn-audit" aria-label="Settings changes">
      {records.map((r, i) => {
        const what = r.what === 'knob' || r.what === 'policy' ? `${WHAT[r.what]} ${humanize(r.name)}` : WHAT[r.what];
        const change =
          r.what === 'knob' || r.what === 'policy'
            ? `${brief(r.old)} → ${brief(r.new)}`
            : r.what === 'unsilence'
              ? brief(r.old)
              : brief(r.new);
        return (
          <li key={`${r.ts}-${i}`} className="bcn-item">
            <div className="bcn-item__main">
              <span className="bcn-item__title">
                {what}: <code>{change}</code>
              </span>
              <span className="bcn-muted">
                <time dateTime={r.ts}>{shortTime(r.ts)}</time> · {r.source} · {r.by}
              </span>
              {r.reason ? <span>{r.reason}</span> : null}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
