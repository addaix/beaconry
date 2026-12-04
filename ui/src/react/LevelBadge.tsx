/** A level as a word with a mark: the colour repeats the word, never replaces it. */
import { LEVEL_WORDS } from '../format';
import type { Level } from '../schemas';

export function LevelBadge({ level, compact = false }: { level: Level; compact?: boolean }) {
  return (
    <span className={`bcn-level bcn-level--${level}`} data-level={level}>
      <span className="bcn-level__dot" aria-hidden="true" />
      {compact && level === 'info' ? null : LEVEL_WORDS[level]}
    </span>
  );
}
