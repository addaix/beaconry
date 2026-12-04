# beaconry (npm)

Read and tune [beaconry](https://github.com/addaix/beaconry) monitoring notifications in the browser: Zod schemas of the Python package's records, a typed HTTP client, and React components (a notice list, a notice with its checks and evidence, the settings, the audit).

```bash
npm install beaconry zod react react-dom
```

```tsx
import { BeaconsApp, BeaconsProvider } from 'beaconry/react';
import 'beaconry/styles.css';

<BeaconsProvider baseUrl="/api/monitor/beacons">
  <BeaconsApp title="Notifications" />
</BeaconsProvider>;
```

That is the whole page: notifications (search, filter by source, level, kind and time, a virtualised list, each notice with a copy button per remedy prompt and the evidence journal by unit), settings (knobs as sliders or fields from their declarations, the alert policy, silences, acknowledgements) and the audit. The location is the state: filters and the open notice are in the URL, and Back goes back.

## The pieces

```tsx
import { NoticeList, NoticeDetail, SettingsPanel, AuditList } from 'beaconry/react';

<NoticeList onOpen={(id) => setOpen(id)} />
<NoticeDetail id={open} />
<SettingsPanel source="myserver" />
<AuditList source="myserver" />
```

Without React, `beaconry` (the root entry) gives the schemas (`Notice`, `Check`, `NoticeSummary`, `SourceSettings`, `AuditRecord`, ...), `httpClient`, `createBeaconsStore` (zustand + immer) and the knob helpers (`knobSchema`, `knobFields`).

## The HTTP API it expects

A thin adapter over `beaconry.tools` on the server; `httpClient`'s docstring has the routes (`GET notices`, `GET notices/{id}`, `GET sources`, `GET settings`, `GET audit`, `PUT knobs/{source}/{name}`, `POST silences`, `DELETE silences/{source}/{id}`, `POST acks`). The server sets who made each change from its own sign-in, and beaconry validates every value; a refusal comes back with beaconry's message, which the components show on the control.

## Seams

| Prop | Default | Swap in |
|---|---|---|
| `client` on `BeaconsProvider` | `httpClient({ baseUrl })` | any `BeaconsClient` (a fixture, another transport) |
| `writeHeaders` on `httpClient` | none | `csrfFrom('/auth/csrf')`, or any header getter |
| `offerUndo` on `BeaconsProvider` | no undo toast | undo-toast's `offerUndo` (ending a silence offers to restore it) |

## One schema, two languages

The Python package is the source of truth. `beaconry schema` prints the JSON Schema of every record; it is committed as `schema/beaconry.schema.json` (a Python test keeps it current), and `test/schema-agreement.test.ts` fails when the Zod schemas disagree with it. To change a record: change the Python model, run `beaconry schema > ui/schema/beaconry.schema.json`, then follow in `src/schemas.ts`.

## The standalone page

`npm run build:app` builds `app/` into `dist-app/` with relative URLs, for a host to serve under any path with a `config.js` beside it (`window.BEACONRY_CONFIG = { api, csrf, title, home }`). It uses undo-toast, which must be installed first (`npm install --no-save undo-toast`, or a local checkout until it is on npm). The design brief is `DESIGN.md`.
