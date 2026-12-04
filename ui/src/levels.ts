/**
 * The level of a check and of a notice, as the Python package computes them
 * (`beaconry.model.default_level`, `beaconry.model.notice_level`): a check's own level if
 * set, else crit is critical and warn needs-action; a notice's level is the highest among
 * its checks. Kept identical by the cases in `test/levels.test.ts`.
 */
import { LEVELS, type Check, type Level } from './schemas';

export function defaultLevel(c: Pick<Check, 'status' | 'level'>): Level {
  if (c.status === 'ok') return 'info';
  if (c.level) return c.level;
  return c.status === 'crit' ? 'critical' : 'needs-action';
}

export function noticeLevel(n: { checks: Pick<Check, 'status' | 'level'>[] }): Level {
  let rank = 0;
  for (const c of n.checks) rank = Math.max(rank, LEVELS.indexOf(defaultLevel(c)));
  return LEVELS[rank];
}
