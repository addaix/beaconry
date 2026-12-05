/**
 * The notice list: newest first, one row per notice (level, title, source, kind, when,
 * whether it was delivered), virtualised, loading the next page as the end comes into
 * view. Filters live in the store (`setFilters`); `NoticeFilters` edits them.
 */
import { useVirtualizer } from '@tanstack/react-virtual';
import { BellOff, RotateCw } from 'lucide-react';
import { useEffect, useRef } from 'react';
import { KIND_WORDS, relativeTime } from '../format';
import type { NoticeSummary } from '../schemas';
import { Button } from './Button';
import { useBeacons } from './context';
import { NoticeBadge, isEnding } from './LevelBadge';

const ROW_PX = 76;

export interface NoticeListProps {
  onOpen: (id: string) => void;
  selectedId?: string;
  /** The element that scrolls (default: the list's own box). */
  scrollParent?: () => HTMLElement | null;
  /** Shown when nothing matches. */
  empty?: React.ReactNode;
}

function Row({ n, selected, onOpen }: { n: NoticeSummary; selected: boolean; onOpen: (id: string) => void }) {
  return (
    <a
      href={`?id=${encodeURIComponent(n.id)}`}
      className={`bcn-row bcn-row--${isEnding(n.kind) ? 'ok' : n.level}`}
      aria-current={selected || undefined}
      onClick={(e) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
        e.preventDefault();
        onOpen(n.id);
      }}
    >
      <span className="bcn-row__title">{n.title || '(untitled)'}</span>
      <span className="bcn-row__meta">
        <NoticeBadge kind={n.kind} level={n.level} compact />
        <span>{n.source}</span>
        <span aria-hidden="true">·</span>
        <span>{KIND_WORDS[n.kind]}</span>
        <span aria-hidden="true">·</span>
        <time dateTime={n.ts} title={new Date(n.ts).toLocaleString()}>
          {relativeTime(n.ts)}
        </time>
        {n.delivered ? null : (
          <span className="bcn-row__undelivered">
            <BellOff size={13} aria-hidden /> not delivered
          </span>
        )}
      </span>
    </a>
  );
}

export function NoticeList({ onOpen, selectedId, scrollParent, empty }: NoticeListProps) {
  const notices = useBeacons((s) => s.notices);
  const status = useBeacons((s) => s.listStatus);
  const error = useBeacons((s) => s.listError);
  const exhausted = useBeacons((s) => s.exhausted);
  const loadMore = useBeacons((s) => s.loadMore);
  const setFilters = useBeacons((s) => s.setFilters);
  const filters = useBeacons((s) => s.filters);
  const own = useRef<HTMLDivElement>(null);

  const v = useVirtualizer({
    count: notices.length,
    getScrollElement: () => scrollParent?.() ?? own.current,
    estimateSize: () => ROW_PX,
    overscan: 8,
  });
  const items = v.getVirtualItems();
  const last = items[items.length - 1];
  useEffect(() => {
    if (last && last.index >= notices.length - 5 && !exhausted && status === 'idle') void loadMore();
  }, [last?.index, notices.length, exhausted, status, loadMore]);

  if (status === 'loading' && notices.length === 0) {
    return (
      <div className="bcn-list" aria-busy="true" aria-label="Loading notices">
        {Array.from({ length: 6 }, (_, i) => (
          <div key={i} className="bcn-skel" />
        ))}
      </div>
    );
  }
  if (status === 'error' && notices.length === 0) {
    return (
      <div className="bcn-state" role="alert">
        <p>Could not load notices: {error}</p>
        <Button icon={<RotateCw size={16} aria-hidden />} label="Try again" showLabel onClick={() => setFilters(filters)} />
      </div>
    );
  }
  if (notices.length === 0) {
    return <div className="bcn-state">{empty ?? <p>No notices match.</p>}</div>;
  }
  return (
    <div ref={own} className="bcn-list" aria-busy={status === 'loading' || undefined}>
      <div style={{ height: v.getTotalSize(), position: 'relative' }} role="list" aria-label="Notices">
        {items.map((it) => (
          <div
            key={notices[it.index].id}
            role="listitem"
            data-index={it.index}
            ref={v.measureElement}
            style={{ position: 'absolute', top: 0, left: 0, right: 0, transform: `translateY(${it.start}px)` }}
          >
            <Row n={notices[it.index]} selected={notices[it.index].id === selectedId} onOpen={onOpen} />
          </div>
        ))}
      </div>
      {status === 'more' ? <div className="bcn-list__more">Loading more…</div> : null}
      {status === 'error' ? (
        <div className="bcn-list__more" role="alert">
          {error} <Button label="Try again" onClick={() => loadMore()} />
        </div>
      ) : null}
    </div>
  );
}
