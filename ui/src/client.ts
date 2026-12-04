/**
 * The typed client of a beaconry HTTP API, behind one interface.
 *
 * `BeaconsClient` is the seam: the components only ever call it. `httpClient` is the
 * default, a `fetch` against a base URL serving the routes below (a thin adapter over
 * `beaconry.tools` on any server). Swap in another implementation (an
 * in-memory fixture, a different transport) by passing it to `BeaconsProvider`.
 *
 * | method | route |
 * |---|---|
 * | `listNotices` | `GET  {base}/notices?source&since&kind&level&q&limit&cursor` |
 * | `getNotice`   | `GET  {base}/notices/{id}` |
 * | `sources`     | `GET  {base}/sources` |
 * | `settings`    | `GET  {base}/settings?source` |
 * | `audit`       | `GET  {base}/audit?source&since&limit` |
 * | `setKnob`     | `PUT  {base}/knobs/{source}/{name}` `{value, reason}` |
 * | `silence`     | `POST {base}/silences` `{source, match, for, until, reason}` |
 * | `unsilence`   | `DELETE {base}/silences/{source}/{id}?reason` |
 * | `ack`         | `POST {base}/acks` `{source, key, reason}` |
 *
 * The server sets who made each change (the signed-in user) and validates every value;
 * a refusal comes back as a `BeaconsError` carrying the server's own message.
 */
import { z } from 'zod';
import {
  Ack,
  AuditRecord,
  Level,
  Notice,
  NoticeKind,
  NoticePage,
  Silence,
  SourceSettings,
} from './schemas';

export interface NoticeQuery {
  source?: string;
  /** A duration (`2d`, `6h`) or an ISO time. */
  since?: string;
  kind?: NoticeKind;
  level?: Level;
  /** Text to find in titles, bodies and checks. */
  q?: string;
  limit?: number;
  /** The `next_cursor` of the previous page. */
  cursor?: string | null;
}

export interface AuditQuery {
  source?: string;
  since?: string;
  limit?: number;
}

export interface SilenceRequest {
  source: string;
  /** A check key or a glob (`svc:*`). */
  match: string;
  /** A duration (`4h`, `2d`; at most 30 days). Give this or `until`. */
  for?: string;
  /** An ISO time. */
  until?: string;
  reason: string;
}

/** Everything the components need from a beaconry backend. */
export interface BeaconsClient {
  listNotices(query?: NoticeQuery, init?: { signal?: AbortSignal }): Promise<NoticePage>;
  getNotice(id: string, init?: { signal?: AbortSignal }): Promise<Notice>;
  sources(): Promise<string[]>;
  settings(source: string): Promise<SourceSettings>;
  allSettings(): Promise<SourceSettings[]>;
  audit(query?: AuditQuery): Promise<AuditRecord[]>;
  setKnob(source: string, name: string, value: unknown, reason?: string): Promise<AuditRecord>;
  silence(request: SilenceRequest): Promise<Silence>;
  unsilence(source: string, id: string, reason?: string): Promise<Silence>;
  ack(source: string, key: string, reason?: string): Promise<Ack>;
}

/** A request the server refused or could not answer; `message` is the server's text. */
export class BeaconsError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = 'BeaconsError';
    this.status = status;
  }
}

export interface HttpClientOptions {
  /** The API root, e.g. `/api/server_status/beacons`. */
  baseUrl: string;
  /** Default: the global `fetch`. */
  fetch?: typeof fetch;
  /**
   * Extra headers for writes (PUT, POST, DELETE), computed per request: the place for a
   * CSRF token (see `csrfFrom`).
   */
  writeHeaders?: () => Promise<Record<string, string>> | Record<string, string>;
}

/**
 * A CSRF header getter that fetches a token once from `url` (which answers
 * `{"csrf": "..."}`) and sends it as `header`; a failed fetch is retried next time.
 */
export function csrfFrom(
  url: string,
  { header = 'X-CSRF-Token', fetch: f = globalThis.fetch.bind(globalThis) } = {},
): () => Promise<Record<string, string>> {
  let pending: Promise<string> | null = null;
  return async () => {
    pending ??= f(url, { credentials: 'same-origin' })
      .then((r) => (r.ok ? r.json() : Promise.reject(new BeaconsError(r.status, 'no CSRF token'))))
      .then((b: { csrf: string }) => b.csrf)
      .catch((e) => {
        pending = null;
        throw e;
      });
    return { [header]: await pending };
  };
}

function query(params: Record<string, unknown>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== '') q.set(k, String(v));
  }
  const s = q.toString();
  return s ? `?${s}` : '';
}

async function errorText(r: Response): Promise<string> {
  try {
    const body = await r.json();
    const d = body?.detail ?? body?.error ?? body;
    return typeof d === 'string' ? d : JSON.stringify(d);
  } catch {
    return `HTTP ${r.status}`;
  }
}

/** The default client: `fetch` against `baseUrl`, every reply parsed by its schema. */
export function httpClient({ baseUrl, fetch: f, writeHeaders }: HttpClientOptions): BeaconsClient {
  const base = baseUrl.replace(/\/+$/, '');
  const doFetch = f ?? globalThis.fetch.bind(globalThis);

  async function call<T>(
    schema: z.ZodType<T>,
    method: string,
    path: string,
    body?: unknown,
    signal?: AbortSignal,
  ): Promise<T> {
    const headers: Record<string, string> = { Accept: 'application/json' };
    if (method !== 'GET') Object.assign(headers, (await writeHeaders?.()) ?? {});
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    const r = await doFetch(base + path, {
      method,
      headers,
      credentials: 'same-origin',
      cache: 'no-store',
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    });
    if (!r.ok) throw new BeaconsError(r.status, await errorText(r));
    return schema.parse(await r.json());
  }

  const enc = encodeURIComponent;
  return {
    listNotices: (qy = {}, init) =>
      call(NoticePage, 'GET', `/notices${query({ ...qy })}`, undefined, init?.signal),
    // A notice id is `<source>/<stamp>-<hex>`: its slash is part of the path.
    getNotice: (id, init) =>
      call(Notice, 'GET', `/notices/${id.split('/').map(enc).join('/')}`, undefined, init?.signal),
    sources: () => call(z.array(z.string()), 'GET', '/sources'),
    settings: (source) => call(SourceSettings, 'GET', `/settings${query({ source })}`),
    allSettings: () => call(z.array(SourceSettings), 'GET', '/settings'),
    audit: (qy = {}) => call(z.array(AuditRecord), 'GET', `/audit${query({ ...qy })}`),
    setKnob: (source, name, value, reason) =>
      call(AuditRecord, 'PUT', `/knobs/${enc(source)}/${enc(name)}`, { value, reason }),
    silence: (req) => call(Silence, 'POST', '/silences', req),
    unsilence: (source, id, reason) =>
      call(Silence, 'DELETE', `/silences/${enc(source)}/${enc(id)}${query({ reason })}`),
    ack: (source, key, reason) => call(Ack, 'POST', '/acks', { source, key, reason }),
  };
}
