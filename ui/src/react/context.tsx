/**
 * The provider every component reads: the client (the seam to the backend), the store
 * built over it, and the host's way of offering undo.
 *
 * `offerUndo` is a seam too: pass undo-toast's `offerUndo` (or any function taking the
 * same `{ message, undo, context }`), and ending a silence offers to put it back. Without
 * one the components offer no undo, and every change still shows on the thing changed.
 */
import { createContext, useContext, useMemo, type ReactNode } from 'react';
import { useStore } from 'zustand';
import { httpClient, type BeaconsClient } from '../client';
import { createBeaconsStore, type BeaconsActions, type BeaconsState, type BeaconsStore } from '../store';

export interface UndoOffer {
  message: string;
  undo: () => unknown;
  /** How to offer it, for an undo-toast style `offerUndo` (`advise`'s context). */
  context?: unknown;
}

export interface BeaconsContextValue {
  client: BeaconsClient;
  store: BeaconsStore;
  offerUndo?: (offer: UndoOffer) => void;
  /** Who is signed in, when the host knows (shown, never sent: the server sets `by`). */
  user?: string;
}

const Ctx = createContext<BeaconsContextValue | null>(null);

export interface BeaconsProviderProps {
  /** The backend. Default: `httpClient({ baseUrl })`. */
  client?: BeaconsClient;
  /** Used when no `client` is given. */
  baseUrl?: string;
  /** A store to share; default: one made over the client. */
  store?: BeaconsStore;
  offerUndo?: (offer: UndoOffer) => void;
  user?: string;
  children: ReactNode;
}

export function BeaconsProvider({ client, baseUrl, store, offerUndo, user, children }: BeaconsProviderProps) {
  const value = useMemo<BeaconsContextValue>(() => {
    const c = client ?? httpClient({ baseUrl: baseUrl ?? '' });
    return { client: c, store: store ?? createBeaconsStore(c), offerUndo, user };
  }, [client, baseUrl, store, offerUndo, user]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useBeaconsContext(): BeaconsContextValue {
  const v = useContext(Ctx);
  if (!v) throw new Error('beaconry: wrap these components in <BeaconsProvider>');
  return v;
}

/** Select from the beacons store: `useBeacons((s) => s.notices)`. */
export function useBeacons<T>(selector: (s: BeaconsState & BeaconsActions) => T): T {
  return useStore(useBeaconsContext().store, selector);
}
