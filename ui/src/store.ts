/**
 * The state of a beacons page: notices (filtered, paged), the open notice, settings per
 * source, and the audit. A zustand store mutated through immer; every network call goes
 * through the `BeaconsClient` it is given.
 *
 * Writes are optimistic where the result is likely and reversible (a knob, ending a
 * silence): the new state shows at once, marked pending, and a refusal rolls it back and
 * keeps the server's message on the thing acted on (`errors[key]`). Adding a silence and
 * acknowledging wait for the server, because their result (an id, a time) comes from it.
 */
import { createStore, type StoreApi } from 'zustand/vanilla';
import { immer } from 'zustand/middleware/immer';
import type { BeaconsClient, NoticeQuery, SilenceRequest } from './client';
import type {
  Ack,
  AuditRecord,
  Notice,
  NoticeSummary,
  Silence,
  SourceSettings,
} from './schemas';

/** The filters of the notice list (what the URL carries). */
export type NoticeFilters = Pick<NoticeQuery, 'source' | 'since' | 'kind' | 'level' | 'q'>;

export interface BeaconsState {
  filters: NoticeFilters;
  notices: NoticeSummary[];
  cursor: string | null;
  /** `idle` | `loading` (first page) | `more` (a later page) | `error`. */
  listStatus: 'idle' | 'loading' | 'more' | 'error';
  listError: string | null;
  /** True once the last page is in. */
  exhausted: boolean;
  details: Record<string, Notice>;
  detailError: Record<string, string>;
  sources: string[];
  settings: Record<string, SourceSettings>;
  settingsError: string | null;
  audit: AuditRecord[];
  auditStatus: 'idle' | 'loading' | 'error';
  /** Writes in flight, by key (`knob:src:name`, `silence:src`, `unsilence:src:id`, `ack:src:key`). */
  pending: Record<string, true>;
  /** The last refusal of a write, by the same key, in the server's words. */
  errors: Record<string, string>;
}

export interface BeaconsActions {
  setFilters(filters: NoticeFilters): Promise<void>;
  loadMore(): Promise<void>;
  loadNotice(id: string): Promise<Notice | undefined>;
  loadSources(): Promise<void>;
  loadSettings(source?: string): Promise<void>;
  loadAudit(source?: string): Promise<void>;
  setKnob(source: string, name: string, value: unknown, reason?: string): Promise<boolean>;
  silence(request: SilenceRequest): Promise<Silence | undefined>;
  unsilence(source: string, id: string, reason?: string): Promise<Silence | undefined>;
  ack(source: string, key: string, reason?: string): Promise<Ack | undefined>;
  clearError(key: string): void;
}

export type BeaconsStore = StoreApi<BeaconsState & BeaconsActions>;

const PAGE = 50;

function message(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

/** A store over `client`. `pageSize` is how many notices one page asks for. */
export function createBeaconsStore(
  client: BeaconsClient,
  { pageSize = PAGE, filters = {} as NoticeFilters } = {},
): BeaconsStore {
  let listToken = 0;
  let auditToken = 0;
  // What an acknowledgement left uncovered is only in the answer to it, never in the settings,
  // so it is kept here, by the acknowledgement's id (nothing, when it covered them all).
  const uncoveredBy = new Map<string, string[]>();

  /**
   * `acks` (oldest first), each with the checks it left uncovered that no later one covers. A later
   * "all" made elsewhere proves nothing: what it left uncovered was said there.
   */
  function withUncovered(acks: Ack[]): Ack[] {
    return acks.map((a, i) => {
      const after = acks.slice(i + 1);
      const later = new Set(after.flatMap((x) => x.keys));
      const left = after.some((x) => x.keys.includes('all') && uncoveredBy.has(x.id)) ? [] : (uncoveredBy.get(a.id) ?? []).filter((k) => !later.has(k));
      const { uncovered: _, ...rest } = a;
      return left.length ? { ...rest, uncovered: left } : rest;
    });
  }

  return createStore<BeaconsState & BeaconsActions>()(
    immer((set, get) => {
      async function fetchPage(more: boolean) {
        const token = more ? listToken : ++listToken;
        const { filters: f, cursor } = get();
        set((s) => {
          s.listStatus = more ? 'more' : 'loading';
          s.listError = null;
          if (!more) {
            s.cursor = null;
            s.exhausted = false;
          }
        });
        try {
          const page = await client.listNotices({ ...f, limit: pageSize, cursor: more ? cursor : null });
          if (token !== listToken) return; // a newer query superseded this one
          set((s) => {
            s.notices = more ? [...s.notices, ...page.items] : page.items;
            s.cursor = page.next_cursor;
            s.exhausted = !page.next_cursor;
            s.listStatus = 'idle';
          });
        } catch (e) {
          if (token !== listToken) return;
          set((s) => {
            s.listStatus = 'error';
            s.listError = message(e);
          });
        }
      }

      function patchSettings(source: string, fn: (v: SourceSettings) => void) {
        set((s) => {
          const v = s.settings[source];
          if (v) fn(v);
        });
      }

      async function write<T>(key: string, run: () => Promise<T>, rollback?: () => void) {
        set((s) => {
          s.pending[key] = true;
          delete s.errors[key];
        });
        try {
          return await run();
        } catch (e) {
          rollback?.();
          set((s) => {
            s.errors[key] = message(e);
          });
          return undefined;
        } finally {
          set((s) => {
            delete s.pending[key];
          });
        }
      }

      return {
        filters,
        notices: [],
        cursor: null,
        listStatus: 'idle',
        listError: null,
        exhausted: false,
        details: {},
        detailError: {},
        sources: [],
        settings: {},
        settingsError: null,
        audit: [],
        auditStatus: 'idle',
        pending: {},
        errors: {},

        async setFilters(f) {
          set((s) => {
            s.filters = f;
          });
          await fetchPage(false);
        },

        async loadMore() {
          const s = get();
          if (s.exhausted || s.listStatus === 'loading' || s.listStatus === 'more') return;
          // no cursor: the first page is the one to (re)load, as after it failed
          await fetchPage(s.cursor !== null);
        },

        async loadNotice(id) {
          const have = get().details[id];
          if (have) return have;
          try {
            const n = await client.getNotice(id);
            set((s) => {
              s.details[id] = n;
              delete s.detailError[id];
            });
            return n;
          } catch (e) {
            set((s) => {
              s.detailError[id] = message(e);
            });
            return undefined;
          }
        },

        async loadSources() {
          try {
            const list = await client.sources();
            set((s) => {
              s.sources = list;
            });
          } catch {
            // the list still works without the source picker's options
          }
        },

        async loadSettings(source) {
          try {
            const views = source ? [await client.settings(source)] : await client.allSettings();
            set((s) => {
              for (const v of views) s.settings[v.source] = { ...v, acks: withUncovered(v.acks) };
              s.settingsError = null;
            });
          } catch (e) {
            set((s) => {
              s.settingsError = message(e);
            });
          }
        },

        async loadAudit(source) {
          const token = ++auditToken;
          set((s) => {
            s.auditStatus = 'loading';
          });
          try {
            const records = await client.audit({ source, limit: 200 });
            if (token !== auditToken) return; // another source was picked meanwhile
            set((s) => {
              s.audit = records;
              s.auditStatus = 'idle';
            });
          } catch {
            if (token !== auditToken) return;
            set((s) => {
              s.auditStatus = 'error';
            });
          }
        },

        async setKnob(source, name, value, reason) {
          const view = get().settings[source];
          const part = view && name in view.knobs ? 'knobs' : 'policy';
          const before = view?.[part][name];
          patchSettings(source, (v) => {
            const e = v[part][name];
            if (e) {
              e.value = value;
              e.overridden = value !== e.default;
            }
          });
          const done = await write(
            `knob:${source}:${name}`,
            () => client.setKnob(source, name, value, reason),
            () =>
              patchSettings(source, (v) => {
                if (before) v[part][name] = before;
              }),
          );
          if (done) {
            patchSettings(source, (v) => {
              const e = v[part][name];
              if (e) {
                e.value = done.new;
                e.overridden = done.new !== e.default;
              }
            });
          }
          return done !== undefined;
        },

        async silence(req) {
          const made = await write(`silence:${req.source}`, () => client.silence(req));
          if (made) {
            patchSettings(req.source, (v) => {
              v.silences.push({ ...made, active: true });
            });
          }
          return made;
        },

        async unsilence(source, id, reason) {
          const before = get().settings[source]?.silences.find((x) => x.id === id);
          patchSettings(source, (v) => {
            v.silences = v.silences.filter((x) => x.id !== id);
          });
          return write(
            `unsilence:${source}:${id}`,
            () => client.unsilence(source, id, reason),
            () =>
              patchSettings(source, (v) => {
                if (before) v.silences.push(before);
              }),
          );
        },

        async ack(source, key, reason) {
          const made = await write(`ack:${source}:${key}`, () => client.ack(source, key, reason));
          if (made) {
            uncoveredBy.set(made.id, made.uncovered ?? []);
            patchSettings(source, (v) => {
              v.acks = withUncovered([...v.acks.filter((a) => a.id !== made.id), made]);
            });
          }
          return made;
        },

        clearError(key) {
          set((s) => {
            delete s.errors[key];
          });
        },
      };
    }),
  );
}
