// A slider commits what the person set, never the value the browser rounded to its grid.
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { knobFields } from '../src/knobs';
import { KnobControl } from '../src/react/KnobControl';
import type { KnobEntry } from '../src/schemas';

afterEach(cleanup);

// A browser rounds the value given to a range input to its step grid, counted from `min`;
// jsdom keeps it as it is, so the rounding is added here.
const proto = HTMLInputElement.prototype;
const native = Object.getOwnPropertyDescriptor(proto, 'value')!;
beforeAll(() => {
  Object.defineProperty(proto, 'value', {
    ...native,
    set(this: HTMLInputElement, value: string) {
      const [min, step] = [Number(this.min), Number(this.step || 1)];
      const onGrid = min + Math.round((Number(value) - min) / step) * step;
      native.set!.call(this, this.type === 'range' && value !== '' ? String(onGrid) : value);
    },
  });
});
afterAll(() => {
  Object.defineProperty(proto, 'value', native);
});

const hours = {
  type: 'float',
  value: 6.25,
  default: 6,
  min: 0.25,
  max: 168,
  unit: 'h',
  overridden: false,
} as const;

function slider(onCommit = vi.fn(async () => true), entry: KnobEntry = hours) {
  const [knob] = knobFields({ renotify_hours: entry });
  const view = render(<KnobControl knob={knob!} onCommit={onCommit} />);
  const input = screen.getByRole('slider') as HTMLInputElement;
  const save = (value: number) =>
    view.rerender(<KnobControl knob={{ ...knob!, entry: { ...hours, value } }} onCommit={onCommit} />);
  return { input, onCommit, save };
}

describe('the slider of a value that is off its step grid', () => {
  it('has a value the browser rounds, which is what this file is about', () => {
    expect(slider().input.value).toBe('6');
  });

  it('commits nothing when it is only passed through with the keyboard', () => {
    const { input, onCommit } = slider();
    fireEvent.focus(input);
    fireEvent.keyUp(input, { key: 'Tab' });
    fireEvent.blur(input);
    expect(onCommit).not.toHaveBeenCalled();
  });

  it('commits nothing when it is pressed and released where it was', () => {
    const { input, onCommit } = slider();
    fireEvent.pointerDown(input);
    fireEvent.pointerUp(input);
    fireEvent.blur(input);
    expect(onCommit).not.toHaveBeenCalled();
  });

  it('commits a step made with the keyboard, and not again once it is saved', () => {
    const { input, onCommit, save } = slider();
    fireEvent.change(input, { target: { value: '7' } });
    fireEvent.keyUp(input, { key: 'ArrowRight' });
    expect(onCommit).toHaveBeenCalledExactlyOnceWith(7);
    save(7);
    fireEvent.blur(input);
    expect(onCommit).toHaveBeenCalledTimes(1);
    save(6.25); // set back elsewhere: off the grid again, and not moved here
    fireEvent.blur(input);
    expect(onCommit).toHaveBeenCalledTimes(1);
  });

  it('commits a drag on release', () => {
    const { input, onCommit } = slider();
    fireEvent.pointerDown(input);
    fireEvent.change(input, { target: { value: '24' } });
    expect(onCommit).not.toHaveBeenCalled();
    fireEvent.pointerUp(input);
    expect(onCommit).toHaveBeenCalledExactlyOnceWith(24);
  });
});

describe('a slider whose range starts between two steps', () => {
  /** What is committed when the browser's own value goes to `value`. */
  function moveTo(value: number, entry?: KnobEntry) {
    const { input, onCommit } = slider(undefined, entry);
    fireEvent.change(input, { target: { value: String(value) } });
    const shown = screen.getByRole('status').textContent;
    fireEvent.keyUp(input, { key: 'ArrowRight' });
    return { input, onCommit, shown };
  }

  it.each([1, 6, 24, 168])('reaches %d whole hours', (value) => {
    expect(moveTo(value, { ...hours, value: 7 }).onCommit).toHaveBeenCalledExactlyOnceWith(value);
  });

  it('reaches both ends of the range, and nothing beyond them', () => {
    const odd = { ...hours, min: 0.25, max: 167.5 };
    const low = moveTo(0, odd);
    expect(low.onCommit).toHaveBeenCalledExactlyOnceWith(0.25);
    expect(low.shown).toMatch(/^0\.25/);
    cleanup();
    const high = moveTo(168, odd);
    expect([high.input.min, high.input.max]).toEqual(['0', '168']);
    expect(high.onCommit).toHaveBeenCalledExactlyOnceWith(167.5);
  });

  it.each([
    { min: 0.25, max: 24 },
    { min: 0.5, max: 168 },
    { min: 0.75, max: 168 },
    { min: 0.25, max: 167.25 },
  ])('commits the ends themselves, not the step beside them: $min to $max', (range) => {
    for (const end of ['min', 'max'] as const) {
      const entry = { ...hours, ...range, value: 12 };
      const { input, onCommit } = slider(undefined, entry);
      fireEvent.change(input, { target: { value: input[end] } });
      expect(input.value).toBe(input[end]);
      fireEvent.keyUp(input, { key: 'ArrowRight' });
      expect(onCommit).toHaveBeenCalledExactlyOnceWith(range[end]);
      cleanup();
    }
  });

  it('leaves a range that starts on a step as it is', () => {
    const { input } = slider(undefined, { ...hours, min: 2.5, max: 20, value: 3 });
    expect([input.min, input.max, input.step]).toEqual(['2.5', '20', '0.5']);
  });
});
