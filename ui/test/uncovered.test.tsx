// "Acknowledge all" says which critical checks still repeat, when the answer names some.
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import type { BeaconsClient } from '../src/client';
import { BeaconsProvider, SettingsPanel } from '../src/react';
import type { Ack } from '../src/schemas';
import { createBeaconsStore } from '../src/store';

afterEach(cleanup);

const view = { source: 'tw', knobs: {}, policy: {}, silences: [], acks: [] };
const made = { id: 'a-1', keys: ['all'], ts: '2026-12-04T10:00:00Z', by: 'me', reason: null };

/** The panel once "Acknowledge all" was confirmed and `answer` came back. */
async function acknowledged(answer: object) {
  const client = { settings: async () => structuredClone(view), ack: async () => answer } as unknown as BeaconsClient;
  render(
    <BeaconsProvider client={client}>
      <SettingsPanel source="tw" />
    </BeaconsProvider>,
  );
  fireEvent.click(await screen.findByRole('button', { name: 'Acknowledge all…' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Acknowledge all', hidden: true }));
  const item = await waitFor(() => screen.getByText('all').closest('li')!);
  return item;
}

describe('an acknowledgement of all', () => {
  it('names the checks it leaves uncovered, on the acknowledgement', async () => {
    const item = await acknowledged({ ...made, uncovered: ['db', 'svc:web'] });
    const said = screen.getByRole('alert');
    expect(item.contains(said)).toBe(true);
    expect(said.textContent).toMatch(/db, svc:web\. .*each from its notice, or all again once the retry arrives/);
  });

  it.each([{}, { uncovered: [] }])('says nothing more when it covers them all', async (rest) => {
    await acknowledged({ ...made, ...rest });
    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.queryByText(/still repeat/i)).toBeNull();
  });
});

describe('the checks left uncovered, once the settings are loaded again', () => {
  const all = { ...made, uncovered: ['db', 'svc:web'] };

  /** A store over a server that, as the real one, never repeats `uncovered` in the settings. */
  function served(...answers: Ack[]) {
    const acks: Ack[] = [];
    const store = createBeaconsStore({
      settings: async () => structuredClone({ ...view, acks }),
      ack: async () => {
        const { uncovered, ...kept } = answers.shift()!;
        acks.push(kept);
        return uncovered ? { ...kept, uncovered } : kept;
      },
    } as unknown as BeaconsClient);
    return { store, acks, left: () => store.getState().settings.tw!.acks.map((a) => a.uncovered) };
  }

  it('keeps those that still repeat, without the one acknowledged from its notice', async () => {
    const { store, left } = served(all, { ...made, id: 'a-2', keys: ['db'] });
    const { loadSettings, ack } = store.getState();
    await loadSettings('tw');
    await ack('tw', 'all');
    await ack('tw', 'db');
    expect(left()).toEqual([['svc:web'], undefined]);
    await loadSettings('tw');
    expect(left()).toEqual([['svc:web'], undefined]);
  });

  it('forgets one that was acknowledged elsewhere', async () => {
    const { store, acks, left } = served(all);
    await store.getState().loadSettings('tw');
    await store.getState().ack('tw', 'all');
    acks.push({ ...made, id: 'a-9', keys: ['svc:web'] });
    await store.getState().loadSettings('tw');
    expect(left()).toEqual([['db'], undefined]);
  });

  it('keeps them when all was acknowledged elsewhere, which may have left them too', async () => {
    const { store, acks, left } = served(all);
    await store.getState().loadSettings('tw');
    await store.getState().ack('tw', 'all');
    acks.push({ ...made, id: 'a-9' });
    await store.getState().loadSettings('tw');
    expect(left()).toEqual([['db', 'svc:web'], undefined]);
  });

  it('lists an acknowledgement once, also when the settings had it before its answer came', async () => {
    const { store, left } = served(all);
    const { ack, loadSettings } = store.getState();
    const answer = ack('tw', 'all');
    await loadSettings('tw');
    await answer;
    expect(left()).toEqual([['db', 'svc:web']]);
  });

  it('takes the word of the last acknowledgement of all', async () => {
    const { store, left } = served(all, { ...made, id: 'a-2', uncovered: ['db'] });
    await store.getState().loadSettings('tw');
    await store.getState().ack('tw', 'all');
    await store.getState().ack('tw', 'all');
    await store.getState().loadSettings('tw');
    expect(left()).toEqual([undefined, ['db']]);
  });
});
