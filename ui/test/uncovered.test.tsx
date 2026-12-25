// "Acknowledge all" says which critical checks still repeat, when the answer names some.
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import type { BeaconsClient } from '../src/client';
import { BeaconsProvider, SettingsPanel } from '../src/react';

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
