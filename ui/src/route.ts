/**
 * The page's location is its state: which tab, which filters, which notice is open.
 *
 * One module owns the browser history (tw-frontend-ux principle 2): opening a notice and
 * switching tab PUSH an entry, so Back returns to the list; filters and search REPLACE
 * it, so a copied link reopens the same view and Back is not filled with every keystroke.
 */
import { useSyncExternalStore } from 'react';
import type { Level, NoticeKind } from './schemas';

export type Tab = 'notices' | 'settings' | 'audit';

export interface Route {
  tab: Tab;
  /** The open notice's id. */
  id?: string;
  source?: string;
  kind?: NoticeKind;
  level?: Level;
  since?: string;
  q?: string;
}

const TABS: Tab[] = ['notices', 'settings', 'audit'];
const KEYS = ['id', 'source', 'kind', 'level', 'since', 'q'] as const;
const EVENT = 'beacons:navigate';

/** The route a query string describes (unknown values dropped). */
export function parseRoute(search: string): Route {
  const p = new URLSearchParams(search);
  const tab = p.get('tab') as Tab;
  const r: Route = { tab: TABS.includes(tab) ? tab : 'notices' };
  for (const k of KEYS) {
    const v = p.get(k);
    if (v) (r as unknown as Record<string, string>)[k] = v;
  }
  return r;
}

/** The query string of a route: one spelling per route (keys in a fixed order). */
export function formatRoute(r: Route): string {
  const p = new URLSearchParams();
  if (r.tab !== 'notices') p.set('tab', r.tab);
  for (const k of KEYS) {
    const v = r[k];
    if (v) p.set(k, v);
  }
  const s = p.toString();
  return s ? `?${s}` : '';
}

function current(): string {
  return typeof location === 'undefined' ? '' : location.search;
}

/** Go to `route`: a new history entry, or `replace` the current one. Never pushes the URL already shown. */
export function navigate(route: Route, { replace = false, from }: { replace?: boolean; from?: string } = {}) {
  const url = location.pathname + formatRoute(route) + location.hash;
  if (url === location.pathname + location.search + location.hash) return;
  const state = { beacons: true, from: from ?? (history.state?.beacons ? current() : undefined) };
  if (replace) history.replaceState({ ...history.state, ...state, from: history.state?.from }, '', url);
  else history.pushState(state, '', url);
  window.dispatchEvent(new Event(EVENT));
  if (!replace) window.scrollTo?.(0, 0);
}

/** Leave an overlay (the open notice): Back when the entry below is this page, else replace with `parent`. */
export function leaveTo(parent: Route) {
  if (history.state?.beacons && history.state.from !== undefined) history.back();
  else navigate(parent, { replace: true });
}

function subscribe(cb: () => void) {
  window.addEventListener('popstate', cb);
  window.addEventListener(EVENT, cb);
  return () => {
    window.removeEventListener('popstate', cb);
    window.removeEventListener(EVENT, cb);
  };
}

/** The current route, re-read on Back, Forward and `navigate`. */
export function useRoute(): Route {
  const search = useSyncExternalStore(subscribe, current, () => '');
  return parseRoute(search);
}
