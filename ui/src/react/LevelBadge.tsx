/** A level as a word with a mark: the colour repeats the word, never replaces it. */
import { KIND_WORDS, LEVEL_WORDS } from '../format';
import type { Level, NoticeKind } from '../schemas';

export function LevelBadge({ level, compact = false }: { level: Level; compact?: boolean }) {
  return (
    <span className={`bcn-level bcn-level--${level}`} data-level={level}>
      <span className="bcn-level__dot" aria-hidden="true" />
      {compact && level === 'info' ? null : LEVEL_WORDS[level]}
    </span>
  );
}

/** Kinds that announce an ending: their badge is the kind, not the level of what still fails. */
const ENDING_KINDS: readonly NoticeKind[] = ['resolved', 'recovered'];

export const isEnding = (kind: NoticeKind): boolean => ENDING_KINDS.includes(kind);

/**
 * The badge of a notice. A resolved or recovered notice says so ("Resolved", in the ok
 * colour): its level is that of the checks still failing, which would read as if the notice
 * itself needs action. Any other kind shows its level.
 */
export function NoticeBadge({ kind, level, compact = false }: { kind: NoticeKind; level: Level; compact?: boolean }) {
  if (!isEnding(kind)) return <LevelBadge level={level} compact={compact} />;
  return (
    <span className="bcn-level bcn-level--ok" data-kind={kind}>
      <span className="bcn-level__dot" aria-hidden="true" />
      {KIND_WORDS[kind]}
    </span>
  );
}
