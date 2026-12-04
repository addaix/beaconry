/**
 * The standalone page: `BeaconsApp` over `httpClient`, with undo-toast for undo, the
 * quiet-pro theme and the Geist fonts. A host serves the build and a `config.js` beside
 * it that sets `window.BEACONRY_CONFIG` (all optional):
 *
 *   { api: "/api/server_status/beacons",   // the beacons API (default: "api", relative)
 *     csrf: "/auth/csrf",                  // where to fetch a CSRF token for writes
 *     title: "Notifications",
 *     home: { href: "../", label: "Status" } }
 */
import '@fontsource-variable/geist';
import '@fontsource-variable/geist-mono';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { offerUndo } from 'undo-toast';
import { UndoToast } from 'undo-toast/react';
import 'undo-toast/styles.css';
import { csrfFrom, httpClient } from '../src';
import { BeaconsApp, BeaconsProvider } from '../src/react';
import '../src/theme.css';
import '../src/styles.css';
import './app.css';

interface Config {
  api?: string;
  csrf?: string;
  title?: string;
  home?: { href: string; label: string };
}

declare global {
  interface Window {
    BEACONRY_CONFIG?: Config;
  }
}

const cfg: Config = window.BEACONRY_CONFIG ?? {};
const client = httpClient({ baseUrl: cfg.api ?? 'api', writeHeaders: cfg.csrf ? csrfFrom(cfg.csrf) : undefined });

// Follow the system's light or dark mode (theme.css: :root is light, .dark is dark).
const dark = window.matchMedia('(prefers-color-scheme: dark)');
const applyMode = () => document.documentElement.classList.toggle('dark', dark.matches);
applyMode();
dark.addEventListener('change', applyMode);

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BeaconsProvider client={client} offerUndo={(o) => offerUndo(o as Parameters<typeof offerUndo>[0])}>
      <BeaconsApp title={cfg.title ?? 'Notifications'} home={cfg.home} />
      <UndoToast />
    </BeaconsProvider>
  </StrictMode>,
);
