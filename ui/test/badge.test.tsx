// A resolved or recovered notice is badged by its kind, not by the level of what still fails.
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { NoticeBadge } from '../src/react';

afterEach(cleanup);

describe('NoticeBadge', () => {
  it.each([
    ['resolved', 'Resolved'],
    ['recovered', 'Recovered'],
  ] as const)('shows %s as its kind, never as "Needs action"', (kind, word) => {
    render(<NoticeBadge kind={kind} level="needs-action" />);
    expect(screen.getByText(word)).toBeTruthy();
    expect(screen.queryByText('Needs action')).toBeNull();
  });

  it.each(['alert', 'reminder', 'test'] as const)('shows the level of a %s', (kind) => {
    render(<NoticeBadge kind={kind} level="needs-action" />);
    expect(screen.getByText('Needs action')).toBeTruthy();
  });
});
