/**
 * beaconry (npm): read and tune beaconry monitoring notifications from the browser.
 *
 * - Zod schemas of the Python package's records (`Notice`, `Check`, `SourceSettings`, ...),
 *   kept in agreement with `beaconry schema` by this package's tests.
 * - `httpClient`, the default `BeaconsClient` (the seam every component calls).
 * - `createBeaconsStore`, the page state (zustand + immer).
 * - Knob helpers: a declared knob as a Zod schema and a zodal-dials field.
 *
 * The React components are in `beaconry/react`.
 */
export * from './schemas';
export {
  BeaconsError,
  csrfFrom,
  httpClient,
  type AuditQuery,
  type BeaconsClient,
  type HttpClientOptions,
  type NoticeQuery,
  type SilenceRequest,
} from './client';
export { createBeaconsStore, type BeaconsActions, type BeaconsState, type BeaconsStore, type NoticeFilters } from './store';
export { knobFields, knobSchema, knobsSchema, parseKnobValue, type KnobField } from './knobs';
export { defaultLevel, noticeLevel } from './levels';
export * as format from './format';
