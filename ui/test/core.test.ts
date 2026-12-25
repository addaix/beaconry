// The client's routes, the store's optimistic writes and rollbacks, knob schemas, levels.
import { describe, expect, it, vi } from 'vitest';
import { BeaconsError, createBeaconsStore, defaultLevel, httpClient, knobFields, noticeLevel, parseKnobValue } from '../src';
import type { BeaconsClient } from '../src';

function fakeFetch(handler: (url: string, init: RequestInit) => [number, unknown]) {
  return vi.fn(async (url: string, init: RequestInit) => {
    const [status, body] = handler(url, init);
    return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
  }) as unknown as typeof fetch;
}

const summary = { id: 'tw/20261204T100000Z-abcdef', source: 'tw', ts: '2026-12-04T10:00:00Z', kind: 'alert', level: 'critical', title: 't', priority: 'urgent', delivered: true, checks: 1 };
const entry = { type: 'int', default: 85, min: 50, max: 99, unit: '%', value: 85, overridden: false };
const view = { source: 'tw', knobs: { DISK: entry }, policy: {}, silences: [{ id: 's-1', match: 'svc:*', until: '2099-01-01T00:00:00Z', reason: 'r', by: 'me', created: '2026-12-04T10:00:00Z', active: true }], acks: [] };

describe('httpClient', () => {
  it('builds the routes, keeps the slash of a notice id, and parses replies', async () => {
    const calls: string[] = [];
    const f = fakeFetch((url, init) => {
      calls.push(`${init.method} ${url}`);
      if (url.includes('/notices/')) return [200, { ...summary, checks: [] }];
      return [200, { items: [summary], next_cursor: null }];
    });
    const c = httpClient({ baseUrl: '/api/x/beacons/', fetch: f });
    const page = await c.listNotices({ level: 'critical', q: '', cursor: null, limit: 5 });
    expect(page.items[0].level).toBe('critical');
    await c.getNotice(summary.id);
    expect(calls).toEqual([
      'GET /api/x/beacons/notices?level=critical&limit=5',
      'GET /api/x/beacons/notices/tw/20261204T100000Z-abcdef',
    ]);
  });

  it('sends write headers on writes only, and surfaces the server refusal', async () => {
    const seen: Record<string, string>[] = [];
    const f = fakeFetch((_u, init) => {
      seen.push(init.headers as Record<string, string>);
      return [422, { detail: 'tw: DISK must be <= 99, not 120' }];
    });
    const c = httpClient({ baseUrl: '', fetch: f, writeHeaders: () => ({ 'X-CSRF-Token': 'k' }) });
    await expect(c.setKnob('tw', 'DISK', 120)).rejects.toThrow('tw: DISK must be <= 99, not 120');
    await expect(c.sources()).rejects.toBeInstanceOf(BeaconsError);
    expect(seen[0]['X-CSRF-Token']).toBe('k');
    expect(seen[1]['X-CSRF-Token']).toBeUndefined();
  });

  it('keeps what an acknowledgement leaves uncovered, and takes an answer that does not say', async () => {
    const made = { id: 'a-1', keys: ['all'], ts: '2026-12-04T10:00:00Z', by: 'me', reason: null };
    const answers = [{ ...made, uncovered: ['db'] }, made];
    const c = httpClient({ baseUrl: '', fetch: fakeFetch(() => [200, answers.shift()]) });
    expect((await c.ack('tw', 'all')).uncovered).toEqual(['db']);
    expect(await c.ack('tw', 'all')).toEqual(made);
  });
});

function client(over: Partial<BeaconsClient> = {}): BeaconsClient {
  return {
    listNotices: async () => ({ items: [summary as never], next_cursor: null }),
    getNotice: async () => ({}) as never,
    sources: async () => ['tw'],
    settings: async () => structuredClone(view) as never,
    allSettings: async () => [structuredClone(view) as never],
    audit: async () => [],
    setKnob: async (source, name, value) => ({ ts: '', source, what: 'knob', name, old: 85, new: value, by: 'me' }),
    silence: async () => ({}) as never,
    unsilence: async (_s, id) => ({ ...view.silences[0], id, ended: 'now' }),
    ack: async () => ({}) as never,
    ...over,
  };
}

describe('store', () => {
  it('applies a knob at once and keeps it when the server agrees', async () => {
    const s = createBeaconsStore(client());
    await s.getState().loadSettings('tw');
    const done = s.getState().setKnob('tw', 'DISK', 90);
    expect(s.getState().settings.tw.knobs.DISK.value).toBe(90);
    expect(s.getState().pending['knob:tw:DISK']).toBe(true);
    expect(await done).toBe(true);
    expect(s.getState().settings.tw.knobs.DISK).toMatchObject({ value: 90, overridden: true });
  });

  it('rolls a refused knob back and keeps the refusal on it', async () => {
    const s = createBeaconsStore(client({ setKnob: async () => Promise.reject(new Error('must be <= 99')) }));
    await s.getState().loadSettings('tw');
    expect(await s.getState().setKnob('tw', 'DISK', 120)).toBe(false);
    expect(s.getState().settings.tw.knobs.DISK.value).toBe(85);
    expect(s.getState().errors['knob:tw:DISK']).toBe('must be <= 99');
  });

  it('removes an ended silence at once, and puts it back if the server refuses', async () => {
    const s = createBeaconsStore(client({ unsilence: async () => Promise.reject(new Error('not active')) }));
    await s.getState().loadSettings('tw');
    const p = s.getState().unsilence('tw', 's-1');
    expect(s.getState().settings.tw.silences).toEqual([]);
    expect(await p).toBeUndefined();
    expect(s.getState().settings.tw.silences.map((x) => x.id)).toEqual(['s-1']);
  });

  it('pages with the cursor and stops at the end', async () => {
    const pages = [
      { items: [summary], next_cursor: 'c1' },
      { items: [{ ...summary, id: 'tw/20261204T090000Z-000000' }], next_cursor: null },
    ];
    const listNotices = vi.fn(async (_q?: unknown) => pages.shift()! as never);
    const s = createBeaconsStore(client({ listNotices }));
    await s.getState().setFilters({ level: 'critical' });
    await s.getState().loadMore();
    await s.getState().loadMore();
    expect(s.getState().notices).toHaveLength(2);
    expect(s.getState().exhausted).toBe(true);
    expect(listNotices).toHaveBeenCalledTimes(2);
    expect((listNotices.mock.calls[1] as unknown[])[0]).toMatchObject({ level: 'critical', cursor: 'c1' });
  });
});

describe('store, when answers fail or come late', () => {
  const row = (id: string) => ({ ...summary, id }) as never;

  it('replaces the rows of the old filter when a failed first page is tried again', async () => {
    const answers = [
      async () => ({ items: [row('tw/old')], next_cursor: 'c1' }),
      async () => Promise.reject(new Error('offline')),
      async () => ({ items: [row('tw/new')], next_cursor: 'c2' }),
      async () => Promise.reject(new Error('offline')),
      async () => ({ items: [row('tw/next')], next_cursor: null }),
    ];
    const listNotices = vi.fn((_q?: unknown) => answers.shift()!());
    const s = createBeaconsStore(client({ listNotices }));
    const ids = () => s.getState().notices.map((n) => n.id);
    await s.getState().setFilters({});
    await s.getState().setFilters({ level: 'critical' });
    expect(s.getState().listStatus).toBe('error');
    await s.getState().loadMore(); // the list's "Try again"
    expect(ids()).toEqual(['tw/new']);
    await s.getState().loadMore(); // a later page that fails is tried again as itself
    await s.getState().loadMore();
    expect(ids()).toEqual(['tw/new', 'tw/next']);
    expect(listNotices.mock.calls[4]![0]).toMatchObject({ level: 'critical', cursor: 'c2' });
  });

  it.each(['answer', 'failure'])('keeps the audit of the source picked last, whatever a late %s says', async (late) => {
    let settleFirst!: () => void;
    const record = (source: string) => ({ source }) as never;
    const audit = ({ source }: { source?: string } = {}) =>
      source === 'a'
        ? new Promise<never[]>((resolve, reject) => {
            settleFirst = () => (late === 'answer' ? resolve([record('a')]) : reject(new Error('timed out')));
          })
        : Promise.resolve([record('b')]);
    const s = createBeaconsStore(client({ audit }));
    const first = s.getState().loadAudit('a');
    await s.getState().loadAudit('b');
    settleFirst();
    await first;
    expect(s.getState().audit.map((r) => r.source)).toEqual(['b']);
    expect(s.getState().auditStatus).toBe('idle');
  });
});

describe('knobs', () => {
  it('picks the widget from the declaration through zodal-dials', () => {
    const fields = knobFields({
      DISK: entry as never,
      open: { type: 'int', default: 3, value: 3, overridden: false } as never,
      on: { type: 'bool', default: true, value: true, overridden: false } as never,
    });
    expect(fields.map((f) => [f.name, f.field.widget])).toEqual([
      ['DISK', 'slider'],
      ['open', 'number'],
      ['on', 'switch'],
    ]);
  });

  it('checks a value against the declaration', () => {
    expect(parseKnobValue(entry as never, '90')).toEqual({ ok: true, value: 90 });
    expect(parseKnobValue(entry as never, '120').ok).toBe(false);
    expect(parseKnobValue(entry as never, '9.5').ok).toBe(false);
  });
});

describe('levels (as beaconry.model computes them)', () => {
  it('mirrors default_level and notice_level', () => {
    expect(defaultLevel({ status: 'crit', level: '' })).toBe('critical');
    expect(defaultLevel({ status: 'warn', level: '' })).toBe('needs-action');
    expect(defaultLevel({ status: 'warn', level: 'info' })).toBe('info');
    expect(defaultLevel({ status: 'ok', level: 'critical' })).toBe('info');
    expect(noticeLevel({ checks: [{ status: 'warn', level: '' }, { status: 'crit', level: '' }] })).toBe('critical');
    expect(noticeLevel({ checks: [] })).toBe('info');
  });
});

describe('format', () => {
  it('reads an environment-style knob name as words', async () => {
    const { humanize } = await import('../src/format');
    expect(humanize('DISK_WARN_PCT')).toBe('Disk warn pct');
    expect(humanize('renotify_hours')).toBe('Renotify hours');
  });
});
