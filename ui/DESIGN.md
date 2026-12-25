# Beacons: design brief

*Written 2026-12-04 with the design-lead skill. This file is the page's design contract: the builder follows it, the design critic reviews against it, and a change of look is a change here first.*

## 1. What it is, and for whom

- **Kind:** admin (a back office over monitoring notifications and their settings).
- **Who uses it, where:** the person who receives a server's alerts, on a phone, right after a push arrives, often away from a terminal; sometimes at a desk to tune.
- **Top three tasks:** 1. Open the notice that just arrived and see why (checks, values, evidence) and copy the remedy prompt. 2. Quiet what is known: silence a check for a while, or acknowledge a critical one. 3. Tune how alerts repeat (a threshold, the reminder spacing). Search, filters and the audit are secondary.
- **Mode:** productive. **Personality in one word:** competent.

## 2. Look and feel

- **Direction:** Quiet pro (`quiet-pro`): near-neutral surfaces, hairline borders, one restrained accent.
- **Chosen by:** the lead's default for the admin kind (the first pick), said here; the owner can choose another from the gallery.
- **What makes it this page's and not the template's:** the level rail: a 3 px edge in the level's colour on every notice row and check card (red critical, amber needs-action, none for info), always repeated by the level's word. Colour means level and nothing else; the indigo accent is only for focus and controls.
- **Default mode:** follows the system (light `:root`, `.dark` dark); both ship.

```yaml
direction: quiet-pro
fonts: {heading: "Geist", body: "Geist", mono: "Geist Mono", heading_weight: 600}
colour: {background: "#fbfbfb", foreground: "#18181b", primary: "#18181b", accent: "#5b5bd6", critical: "#d93036", needs_action: "#a35c00"}
shape: {radius: "7px", border: "1px", shadow: "0 1px 2px rgb(0 0 0 / .05)"}
density: comfortable
motion: "80-150 ms eases, no bounce; none with reduced motion"
icons: {set: "lucide", stroke: 1.5}
```

## 3. Layout

- **Archetype:** list and detail (`list-detail`). Phone: the list is the screen; a tap pushes the notice. From 840 px: a sidebar, the list on the left, the notice on the right.
- **Screens:** Notifications (list-detail), Settings (a single column of sections), Audit (a list).
- **Chrome budget on a phone:** one bar (home link, title, search, filter) and at most one row of applied-filter chips; the first notice starts at about 7% of a 390 by 844 screen. A bottom bar switches the three destinations.
- **Breakpoints:** single pane under 840 px; sidebar and two panes from 840 px; the list widens at 1200 px. Settings and the notice cap their measure (760 and 820 px).

## 4. Actions and icons

| Action | Tier | Shown as | Icon | Name |
|---|---|---|---|---|
| Search notices | 1 | icon, opens a field that takes over the bar | `search` | Search |
| Filter notices | 1 | icon with a count badge, opens a sheet | `sliders-horizontal` | Filter |
| Back to the dashboard | 1 | icon and label | `chevron-left` | Status |
| Switch section | nav | icon and label | `bell`, `settings-2`, `history` | Notifications, Settings, Audit |
| Copy a remedy prompt | 1 (in a check) | icon and label | `copy` | Copy prompt |
| Silence a check | 2 (in a check) | icon and label, opens a sheet | `bell-off` | Silence… |
| Acknowledge a critical check | 2 (in a check) | icon and label, confirms | `check-check` | Acknowledge… |
| Add a silence, acknowledge all | 2 (in Settings) | icon and label | `plus`, `check-check` | Add silence, Acknowledge all… |
| End a silence | 2 | label | | End now |
| Reset a knob | 2 | icon and label | `rotate-ccw` | Reset to <default> |

## 5. Information architecture

- **Navigation model:** three destinations (bottom bar on a phone, sidebar from 840 px); a notice is a pushed view in Notifications. The location is the state: tab, filters and the open notice are in the URL, so a link from a push can open one notice.
- **Where the top tasks start:** a notice is one tap from launch; silence or acknowledge is one more tap from the notice (plus the sheet); tuning is the Settings tab.

## 6. Interaction rules

- **Empty, loading and error states:** skeleton rows while the first page loads; "No notices yet" (or "No notices match these filters" with Clear filters); a load error says the server's words and offers Try again.
- **Filtering:** in a sheet; each choice applies at once; applied filters show as removable chips and a badge on the filter icon. Search replaces the bar while it has focus.
- **Undo and confirmation (from `undo-toast` advice):** a knob change and an added silence need none (the result stays in view; Reset is beside the knob); ending a silence offers an undo toast that stays until closed (it is the only way back); acknowledging cannot be taken back, so it asks first, with the verb on the button, and one of all names on its row the critical checks it does not cover.
- **Writes:** a knob commits once, on release; the server's refusal shows on the control, in beaconry's words.

## 7. Components

- **Reused:** `@zodal/dials-ui` picks each knob's widget from a Zod schema built from beaconry's declaration; `@tanstack/react-virtual` for the list; `undo-toast` (host-injected) for undo; lucide icons; the quiet-pro tokens.
- **New here:** the notice row, check card, evidence journal and settings sections: nothing else renders beaconry's records.

## 8. Do and do not

- Do: keep colour for levels; repeat every colour with a word; keep remedy prompts copyable in one tap.
- Do not: add a permanent row above the list; add a delete of history (there is none, by design).

## 9. Acceptance checks

- [x] First content item within the top 30% of the phone screen; no horizontal overflow.
- [x] Every icon-only control has a name; touch targets at least 44 px on touch.
- [x] Fonts and colours on screen are the ones in section 2.
- [x] At 1440 px the content uses the width (sidebar, list and notice side by side).
- [x] Back from an open notice returns to the list, not out of the page.

## 10. Decisions

| Date | Decision | Why |
|---|---|---|
| 2026-12-04 | Direction `quiet-pro`, layout `list-detail` | First pick for an admin tool; the task is "read the notice, then act on it" |
| 2026-12-04 | Level rail as the signature | The one thing the owner scans for on a phone is "is anything critical" |
