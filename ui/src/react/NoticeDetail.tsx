/**
 * One notice in full: what was said and when, whether it arrived, each check (value,
 * detail, level, a copy button for its remedy prompt), the checks a silence held back,
 * and the evidence gathered when it was sent, the journal collapsed by unit.
 *
 * Each failing check can be silenced from here, and a critical one acknowledged (after a
 * confirmation: an acknowledgement cannot be taken back, it ends when the check clears).
 */
import { BellOff, CheckCheck, ChevronRight, RotateCw } from 'lucide-react';
import { useEffect, useState } from 'react';
import { KIND_WORDS, LEVEL_WORDS, shortTime, relativeTime } from '../format';
import { defaultLevel, noticeLevel } from '../levels';
import type { Check, Notice } from '../schemas';
import { Button } from './Button';
import { CopyButton } from './CopyButton';
import { useBeacons } from './context';
import { LevelBadge, NoticeBadge, isEnding } from './LevelBadge';
import { Confirm } from './Sheet';
import { SilenceForm } from './SilenceForm';

const RANK = { critical: 0, 'needs-action': 1, info: 2 } as const;

function CheckCard({
  c,
  source,
  onSilence,
  onAck,
}: {
  c: Check & { silence?: string };
  source: string;
  onSilence?: (key: string) => void;
  onAck?: (key: string) => void;
}) {
  const level = defaultLevel(c);
  const acking = useBeacons((s) => s.pending[`ack:${source}:${c.key}`]);
  const ackError = useBeacons((s) => s.errors[`ack:${source}:${c.key}`]);
  return (
    <li className={`bcn-check bcn-check--${c.status === 'ok' ? 'ok' : level}`}>
      <div className="bcn-check__top">
        <span className="bcn-check__label">{c.label}</span>
        {c.status === 'ok' ? <span className="bcn-level bcn-level--ok">Cleared</span> : <LevelBadge level={level} />}
      </div>
      {c.value ? <div className="bcn-check__value">{c.value}</div> : null}
      {c.detail ? <p className="bcn-check__detail">{c.detail}</p> : null}
      {c.silence ? <p className="bcn-muted">Held back by silence {c.silence}</p> : null}
      {c.remedy ? (
        <div className="bcn-remedy">
          <div className="bcn-remedy__head">
            <span>Remedy prompt</span>
            <CopyButton text={c.remedy} />
          </div>
          <pre>{c.remedy}</pre>
        </div>
      ) : null}
      {c.status !== 'ok' && !c.silence && (onSilence || onAck) ? (
        <div className="bcn-check__actions">
          {onSilence ? (
            <Button icon={<BellOff size={16} aria-hidden />} label="Silence…" showLabel variant="quiet" onClick={() => onSilence(c.key)} />
          ) : null}
          {onAck && level === 'critical' ? (
            <Button
              icon={<CheckCheck size={16} aria-hidden />}
              label="Acknowledge…"
              showLabel
              variant="quiet"
              pending={!!acking}
              onClick={() => onAck(c.key)}
            />
          ) : null}
        </div>
      ) : null}
      {ackError ? (
        <p className="bcn-error" role="alert">
          {ackError}
        </p>
      ) : null}
      <span className="bcn-check__key">{c.key}</span>
    </li>
  );
}

function Evidence({ evidence }: { evidence: Notice['evidence'] }) {
  const journal = evidence.journal ?? {};
  const units = Object.entries(journal);
  const other = Object.entries(evidence).filter(([k]) => k !== 'journal');
  if (!units.length && !other.length) return null;
  return (
    <section className="bcn-section" aria-labelledby="bcn-evidence">
      <h3 id="bcn-evidence">Evidence</h3>
      {units.map(([unit, text]) => {
        const lines = (text ?? '').split('\n').filter(Boolean);
        return (
          <details key={unit} className="bcn-journal">
            <summary>
              <ChevronRight size={16} aria-hidden className="bcn-journal__chev" />
              <span className="bcn-journal__unit">{unit}</span>
              <span className="bcn-muted">{text == null ? 'no journal' : `${lines.length} journal line${lines.length === 1 ? '' : 's'}`}</span>
            </summary>
            <pre>{text ?? '(journal not available on this host)'}</pre>
          </details>
        );
      })}
      {other.map(([k, v]) => (
        <details key={k} className="bcn-journal">
          <summary>
            <ChevronRight size={16} aria-hidden className="bcn-journal__chev" />
            <span className="bcn-journal__unit">{k}</span>
          </summary>
          <pre>{JSON.stringify(v, null, 2)}</pre>
        </details>
      ))}
    </section>
  );
}

export interface NoticeDetailProps {
  id: string;
  /** Offer Silence and Acknowledge on failing checks. Default true. */
  actions?: boolean;
}

export function NoticeDetail({ id, actions = true }: NoticeDetailProps) {
  const notice = useBeacons((s) => s.details[id]);
  const error = useBeacons((s) => s.detailError[id]);
  const loadNotice = useBeacons((s) => s.loadNotice);
  const ack = useBeacons((s) => s.ack);
  const [silencing, setSilencing] = useState<string | null>(null);
  const [acking, setAcking] = useState<string | null>(null);
  useEffect(() => {
    void loadNotice(id);
  }, [id, loadNotice]);

  if (error) {
    return (
      <div className="bcn-state" role="alert">
        <p>Could not load this notice: {error}</p>
        <Button icon={<RotateCw size={16} aria-hidden />} label="Try again" showLabel onClick={() => loadNotice(id)} />
      </div>
    );
  }
  if (!notice) {
    return (
      <div className="bcn-detail" aria-busy="true" aria-label="Loading the notice">
        <div className="bcn-skel bcn-skel--title" />
        <div className="bcn-skel" />
        <div className="bcn-skel" />
      </div>
    );
  }
  const level = noticeLevel(notice);
  const checks = [...notice.checks].sort(
    (a, b) => (a.status === 'ok' ? 1 : 0) - (b.status === 'ok' ? 1 : 0) || RANK[defaultLevel(a)] - RANK[defaultLevel(b)],
  );
  const d = notice.delivery;
  return (
    <article className="bcn-detail" aria-labelledby="bcn-notice-title">
      <header className="bcn-detail__head">
        <h2 id="bcn-notice-title">{notice.title || '(untitled)'}</h2>
        <div className="bcn-detail__meta">
          <NoticeBadge kind={notice.kind} level={level} />
          <span>{notice.source}</span>
          <span aria-hidden="true">·</span>
          <span>{KIND_WORDS[notice.kind]}</span>
          <span aria-hidden="true">·</span>
          <time dateTime={notice.ts} title={relativeTime(notice.ts)}>
            {shortTime(notice.ts)}
          </time>
        </div>
        {isEnding(notice.kind) && checks.some((c) => c.status !== 'ok') ? (
          <p className="bcn-muted">Still failing: {LEVEL_WORDS[level]}</p>
        ) : null}
        <p className={d.ok ? 'bcn-muted' : 'bcn-error'}>
          {d.ok ? `Delivered${d.channel ? ` by ${d.channel}` : ''}` : `Not delivered${d.error ? `: ${d.error}` : ''}`}
        </p>
      </header>
      {/* With checks below, the pushed text only repeats them: keep it one tap away. */}
      {notice.body && checks.length ? (
        <details className="bcn-journal bcn-detail__pushed">
          <summary>
            <ChevronRight size={16} aria-hidden className="bcn-journal__chev" />
            <span className="bcn-journal__unit">Message as pushed</span>
          </summary>
          <pre>{notice.body}</pre>
        </details>
      ) : notice.body ? (
        <pre className="bcn-detail__body">{notice.body}</pre>
      ) : null}
      {checks.length ? (
        <section className="bcn-section" aria-labelledby="bcn-checks">
          <h3 id="bcn-checks">Checks</h3>
          <ul className="bcn-checks">
            {checks.map((c) => (
              <CheckCard
                key={c.key}
                c={c}
                source={notice.source}
                onSilence={actions ? setSilencing : undefined}
                onAck={actions ? setAcking : undefined}
              />
            ))}
          </ul>
        </section>
      ) : null}
      {notice.silenced.length ? (
        <section className="bcn-section" aria-labelledby="bcn-silenced">
          <h3 id="bcn-silenced">Held back by a silence</h3>
          <ul className="bcn-checks">
            {notice.silenced.map((c) => (
              <CheckCard key={c.key} c={c} source={notice.source} />
            ))}
          </ul>
        </section>
      ) : null}
      <Evidence evidence={notice.evidence} />
      <p className="bcn-muted bcn-detail__id">{notice.id}</p>
      {actions ? (
        <>
          <SilenceForm
            open={silencing !== null}
            onClose={() => setSilencing(null)}
            source={notice.source}
            match={silencing ?? ''}
          />
          <Confirm
            open={acking !== null}
            title="Acknowledge this critical check?"
            confirmLabel="Acknowledge"
            onClose={() => setAcking(null)}
            onConfirm={() => (acking ? ack(notice.source, acking) : undefined)}
          >
            <p>
              <strong>{notice.checks.find((c) => c.key === acking)?.label ?? acking}</strong> stops repeating on every
              run and falls back to slow reminders until it clears. It cannot be taken back; if it turns critical again
              later, it repeats again.
            </p>
          </Confirm>
        </>
      ) : null}
    </article>
  );
}
