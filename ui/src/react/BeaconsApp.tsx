/**
 * The whole page: Notifications (list and detail), Settings and Audit, with the location
 * as the state (see `../route`). Phone first: one bar, the applied filters as one row of
 * chips, the list, and a bottom bar to switch between the three; from 840 px a sidebar,
 * and the list and the open notice side by side.
 */
import { Bell, ChevronLeft, History, Search, Settings2, SlidersHorizontal, X } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { leaveTo, navigate, useRoute, type Route, type Tab } from '../route';
import type { NoticeFilters as Filters } from '../store';
import { AuditList } from './AuditList';
import { Button } from './Button';
import { useBeacons } from './context';
import { NoticeDetail } from './NoticeDetail';
import { activeFilterCount, FilterChips, FilterSheet, NoticeSearch } from './NoticeFilters';
import { NoticeList } from './NoticeList';
import { SettingsPanel } from './SettingsPanel';

export interface BeaconsAppProps {
  /** The page's name, on the bar and in the tab title. */
  title?: string;
  /** A link out of the page, first on the bar (the dashboard it belongs to). */
  home?: { href: string; label: string };
}

const TABS: { tab: Tab; label: string; icon: typeof Bell }[] = [
  { tab: 'notices', label: 'Notifications', icon: Bell },
  { tab: 'settings', label: 'Settings', icon: Settings2 },
  { tab: 'audit', label: 'Audit', icon: History },
];

function filtersOf(r: Route): Filters {
  return { source: r.source, kind: r.kind, level: r.level, since: r.since, q: r.q };
}

function same(a: Filters, b: Filters) {
  return (['source', 'kind', 'level', 'since', 'q'] as const).every((k) => (a[k] ?? '') === (b[k] ?? ''));
}

function Nav({ route, className }: { route: Route; className: string }) {
  return (
    <nav className={className} aria-label="Sections">
      {TABS.map(({ tab, label, icon: Icon }) => (
        <a
          key={tab}
          href={tab === 'notices' ? '?' : `?tab=${tab}`}
          aria-current={route.tab === tab ? 'page' : undefined}
          onClick={(e) => {
            if (e.metaKey || e.ctrlKey || e.button !== 0) return;
            e.preventDefault();
            navigate({ tab, source: route.source });
          }}
        >
          <Icon size={20} aria-hidden />
          <span>{label}</span>
        </a>
      ))}
    </nav>
  );
}

function SourcePicker({
  route,
  sources,
  current,
  withAll = false,
}: {
  route: Route;
  sources: string[];
  current?: string;
  withAll?: boolean;
}) {
  if (sources.length < 2) return null;
  return (
    <div className="bcn-chips bcn-chips--labelled" role="group" aria-labelledby="bcn-source-label">
      <span id="bcn-source-label" className="bcn-chips__label">
        Source
      </span>
      {withAll ? (
        <button
          type="button"
          className="bcn-chip"
          aria-pressed={!current}
          onClick={() => navigate({ ...route, source: undefined }, { replace: true })}
        >
          All
        </button>
      ) : null}
      {sources.map((s) => (
        <button
          key={s}
          type="button"
          className="bcn-chip"
          aria-pressed={current === s}
          onClick={() => navigate({ ...route, source: s }, { replace: true })}
        >
          {s}
        </button>
      ))}
    </div>
  );
}

export function BeaconsApp({ title = 'Notifications', home }: BeaconsAppProps) {
  const route = useRoute();
  const filters = useBeacons((s) => s.filters);
  const setFilters = useBeacons((s) => s.setFilters);
  const loadSources = useBeacons((s) => s.loadSources);
  const loadSettings = useBeacons((s) => s.loadSettings);
  const sources = useBeacons((s) => s.sources);
  const settings = useBeacons((s) => s.settings);
  const [filtering, setFiltering] = useState(false);
  const [searching, setSearching] = useState(false);

  const wanted = useMemo(() => filtersOf(route), [route.source, route.kind, route.level, route.since, route.q]);
  useEffect(() => {
    void loadSources();
  }, [loadSources]);
  const loaded = useRef(false);
  useEffect(() => {
    if (route.tab !== 'notices') return;
    if (!loaded.current || !same(wanted, filters)) {
      loaded.current = true;
      void setFilters(wanted);
    }
  }, [route.tab, wanted, filters, setFilters]);
  useEffect(() => {
    if (route.tab === 'settings' && !route.source) void loadSettings();
  }, [route.tab, route.source, loadSettings]);

  const tabLabel = TABS.find((t) => t.tab === route.tab)!.label;
  useEffect(() => {
    document.title = route.tab === 'notices' ? title : `${tabLabel} · ${title}`;
  }, [route.tab, tabLabel, title]);

  const change = (f: Filters) => navigate({ tab: 'notices', ...f, id: route.id }, { replace: true });
  const allSources = useMemo(() => [...new Set([...sources, ...Object.keys(settings)])].sort(), [sources, settings]);
  // With no source chosen, the settings open on the one that declared knobs (the monitor's).
  const settingsSource =
    route.source ?? allSources.find((s) => Object.keys(settings[s]?.knobs ?? {}).length) ?? allSources[0];
  const count = activeFilterCount(filters);
  const open = (id: string) => navigate({ ...route, id }, { from: location.search });
  const closeDetail = () => leaveTo({ ...route, id: undefined });

  const bar = searching ? (
    <header className="bcn-bar bcn-bar--search">
      <NoticeSearch value={route.q ?? ''} autoFocus onSearch={(q) => change({ ...filters, q: q || undefined })} onDone={() => setSearching(false)} />
      <Button icon={<X size={20} aria-hidden />} label="Close search" variant="quiet" onClick={() => setSearching(false)} />
    </header>
  ) : (
    <header className="bcn-bar">
      {route.id ? (
        <a
          className="bcn-bar__home bcn-bar__back"
          href={`?${new URLSearchParams(Object.entries({ ...filters }).filter(([, v]) => v) as [string, string][])}`}
          onClick={(e) => {
            e.preventDefault();
            closeDetail();
          }}
        >
          <ChevronLeft size={18} aria-hidden />
          <span>Notifications</span>
        </a>
      ) : null}
      {home ? (
        <a className="bcn-bar__home" href={home.href}>
          <ChevronLeft size={18} aria-hidden />
          <span>{home.label}</span>
        </a>
      ) : null}
      <h1 className="bcn-bar__title" data-has-back={route.id ? '' : undefined}>
        {route.tab === 'notices' ? title : tabLabel}
      </h1>
      {route.tab === 'notices' ? (
        <div className="bcn-bar__actions">
          <Button icon={<Search size={20} aria-hidden />} label="Search" variant="quiet" onClick={() => setSearching(true)} />
          <span className="bcn-badge-host">
            <Button
              icon={<SlidersHorizontal size={20} aria-hidden />}
              label={count ? `Filter (${count} applied)` : 'Filter'}
              variant="quiet"
              onClick={() => setFiltering(true)}
            />
            {count ? <span className="bcn-badge" aria-hidden="true">{count}</span> : null}
          </span>
        </div>
      ) : null}
    </header>
  );

  return (
    <div className="bcn-app" data-tab={route.tab} data-detail={route.id ? 'open' : undefined}>
      <Nav route={route} className="bcn-rail" />
      <div className="bcn-main">
        {bar}
        {route.tab === 'notices' ? (
          <div className="bcn-panes">
            <div className="bcn-pane bcn-pane--list">
              <FilterChips filters={filters} onChange={change} />
              <NoticeList
                onOpen={open}
                selectedId={route.id}
                empty={
                  count || filters.q ? (
                    <>
                      <p>No notices match these filters.</p>
                      <Button label="Clear filters" onClick={() => change({})} />
                    </>
                  ) : (
                    <p>No notices yet. When the monitor sends one, it appears here with its checks and evidence.</p>
                  )
                }
              />
            </div>
            <div className="bcn-pane bcn-pane--detail">
              {route.id ? (
                <NoticeDetail key={route.id} id={route.id} />
              ) : (
                <div className="bcn-state bcn-state--placeholder">
                  <p>Pick a notice to see its checks, remedies and evidence.</p>
                </div>
              )}
            </div>
          </div>
        ) : route.tab === 'settings' ? (
          <div className="bcn-page">
            <SourcePicker route={route} sources={allSources} current={settingsSource} />
            {settingsSource ? <SettingsPanel source={settingsSource} /> : <p className="bcn-muted">No source has settings yet.</p>}
          </div>
        ) : (
          <div className="bcn-page">
            <SourcePicker route={route} sources={allSources} current={route.source} withAll />
            <AuditList source={route.source} />
          </div>
        )}
      </div>
      <Nav route={route} className="bcn-tabbar" />
      <FilterSheet open={filtering} onClose={() => setFiltering(false)} filters={filters} onChange={change} />
    </div>
  );
}
