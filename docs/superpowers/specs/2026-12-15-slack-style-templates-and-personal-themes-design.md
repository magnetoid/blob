# Slack-style templates and personal themes — design

2026-12-15. Status: draft, waiting for the owner's approval.

Mock-ups: the private canvas "Blob conversation view, three directions", boards 4
(Slack-familiar), 5a (the picker), 5b and 5c (the same screen in two other templates).
The mock-ups show intent, not pixels: Blob's own components and b0 stay.

## Why

The owner wants Blob to look very close to Slack, and wants each person to be able to
change the look for themselves from ready-made templates. Three bolder restyles were
shown on 2026-12-14 and rejected. "As familiar as Slack" is already a principle of the
project; the most recognisable part of Slack's look that Blob lacks is a dark, coloured
sidebar beside a white page.

Themes are already per person (`prefs.themeLight`, `prefs.themeDark`, twelve presets per
workspace, ADR 0043's colour contract). Two things are missing: a template that looks like
Slack, and a way for a person who is not an admin to make a theme of their own.

## Goals

1. Two new templates, "Blob classic" (light page, dark green sidebar) and "Blob classic
   dark", offered beside the twelve. Nobody's screen changes until they choose one: the
   defaults stay `paper` and `midnight`. (Owner's decision, 2026-12-14.)
2. A person can make, edit and delete themes that are theirs alone: started from any
   theme they can see, changed through six colours, saved to their account, on every
   device they sign in on.
3. A sidebar whose colours differ sharply from the page's is readable everywhere on the
   ground — the channel list and the top bar — in every state.

## Non-goals

- Density, type size, avatar shape, the composer's shape, reactions, the unread line. They
  belong to the conversation, which phases 5b and 5c of the shadcn move rebuild; the
  Slack-style changes there are a follow-up folded into those phases.
- Changing the default look, any existing preset's values, or the 36 themeable names. (The
  owner made one exception on 2026-12-15: a 37th name, `--sidebar-muted-foreground`, which
  High contrast sets so that its sidebar text stays dark. Migration 0080.)
- Sharing a personal theme with somebody else, importing Slack's theme strings, per-channel
  or per-workspace-switcher themes.
- Theming anything but colour.

## Anti-goals

- A person can save a theme they then cannot read. The server refuses it.
- A personal theme is visible to, or changes the screen of, anybody else — an admin
  included. Themes say something about a person; no admin page lists them.
- The first load grows. CI measured 235.5 KB against a 237 KB budget on 2026-12-14, so
  the editor is not first-load code.

## Approaches considered

1. **Templates and personal themes now; density with phases 5b and 5c.** Chosen. Two
   changes of modest size that touch settings, the theme service and the ground's CSS,
   and nothing the open phases are about to rewrite.
2. **Everything at once, density included.** Same result, one very large release to two
   live sites, and conversation markup changed twice.
3. **Templates only.** Quickest, and drops what was asked for.

For where a personal theme lives:

- **A row in `themes` with an owner** (chosen): `owner_user_id` NULL is the workspace's,
  set is one person's — the arrangement `plugins.owner_user_id` already uses. One list,
  one validator, one picker; `prefs.themeLight` keeps naming a slug.
- Tokens inside `prefs`: no migration, but two kinds of theme in two places, a prefs blob
  that grows, and the picker and `pickTheme` each learning a second source.

## Design

### 1. The ground reads its own colours

Today the channel list's rows are drawn with page colours: `text-muted-foreground`,
`--primary` for the selected row's text, the mention badge and the workspace tile, and
`--ground-hover|press` mixed from `--text` (`styles/tokens.css`,
`features/channels/Sidebar.tsx:85-104,235`). The top bar and the consoles' nav already
use shadcn's sidebar tokens (`components/ui/sidebar.tsx:515`,
`features/shell/TopBar.tsx:123,133`), though the top bar's pressed state borrows
`text-primary`. Borrowing works only while the sidebar is a near neighbour of the page.
On dark green under a white page, muted text is dark grey on dark green, the washes
disappear and a `--primary` badge is green on green.

Everything drawn on `--sidebar` — the channel list, the top bar, the consoles' nav, and
the two other surfaces painted with it (`styles/app/auth.css:11`,
`styles/app/calls.css:30`, which either read ground colours too or move to a page
surface) — draws with the sidebar's own tokens, used the way shadcn means them:

| On the ground | Reads |
|---|---|
| text | `--sidebar-foreground` |
| secondary text | `--sidebar-foreground` mixed toward `--sidebar`, kept at 4.5:1 on it |
| hover and press washes | mixed from `--sidebar-foreground` |
| the selected channel | a 13% wash of `--sidebar-primary` with `--sidebar-primary` text — today's look, read from the sidebar |
| a pressed top-bar button, the console nav's current page | `--sidebar-accent` fill as now, `--sidebar-primary` where they borrowed `--primary` |
| brand on the ground: mention badge, workspace tile, pressed top-bar icon | `--sidebar-primary` / `--sidebar-primary-foreground` |
| unread dot, presence dots | their own tokens, as now |

*Amended 2026-12-15, while building.* The first draft drew the selected row with
`--sidebar-accent` and its foreground, shadcn's convention. A computed comparison of the
twelve presets showed every one of them visibly changing — brand-coloured text gone
from the selected channel, and in Paper the fill all but gone — which this release
promised not to do. The selected channel therefore keeps its wash and its coloured
text, taken from `--sidebar-primary`, which every preset already sets to its brand
colour. One case is handled in `styles/theme.css`: b0's dark `--sidebar-primary` is blue
where `--primary` is near-white, which would turn Midnight's selected channel and badge
blue; dark `--sidebar-primary` and its foreground are set to the dark `--primary` pair,
recorded in `theme.test.ts` as a third documented departure from b0. (Then, in review:
they are `var(--primary)` and `var(--primary-foreground)` in light and dark, so a theme
that sets only `--primary` keeps its brand on the ground too; secondary text there,
`--ground-muted`, mixes in sRGB, the space every check of it computes in.) A preset's stored
values are not edited. The cost: a template cannot give the selected channel a solid
fill of its own, as Slack does; Blob classic's is a bright wash with bright text.

How the scope is written is the builder's, within the rules in CLAUDE.md: no shadcn
variable read from `styles/app/`, no new name that collides, nothing keyed on `.dark`.

`READABLE_PAIRS` in `tests/test_themes.py` changes with it: `--muted-foreground` on
`--sidebar` and `--destructive` on `--sidebar` leave once nothing on the ground draws
with them (anything red still drawn there is found and given a ground colour, or the
pair stays); the derived secondary text on `--sidebar`,
`--sidebar-primary-foreground` on `--sidebar-primary`, `--sidebar-primary` as text on
its own 13% wash over `--sidebar`, and `--sidebar-primary` against `--sidebar` at 3:1 (a
badge is a shape, its label is the 4.5:1 pair) come in.

### 2. Two templates

`PRESETS` gains `blob-classic` (light) and `blob-classic-dark` (dark). Starting values,
to be tuned against the tests:

| | Blob classic | Blob classic dark |
|---|---|---|
| `--sidebar` | `#14342A` | `#0F241C` |
| `--sidebar-foreground` | `#E4EEE8` | `#E4EEE8` |
| `--sidebar-primary` / its foreground (the selected channel's wash and text; badges) | `#D8F25A` / `#14342A` | `#D8F25A` / `#0F241C` |
| `--sidebar-accent` / its foreground (a pressed top-bar button) | `#1F4234` / `#FFFFFF` | `#1B3A2E` / `#FFFFFF` |
| `--sidebar-border` | `#2B4C40` | `#234034` |
| `--primary` / its foreground | `#1F6B4C` / `#FFFFFF` | `#3DBA7E` / `#0A1F16` |
| `--ring`, `--sidebar-ring` | the theme's `--primary` | the same |
| page, cards, text | b0 light | `#1A1D21` page, b0 dark otherwise |

`ensure_presets` already inserts what a workspace lacks on its next bootstrap, so
existing workspaces get both without a data migration. A workspace whose admin already
has a theme at one of the two slugs keeps theirs (`ON CONFLICT DO NOTHING`); the count
check must not then write on every page load for that workspace.

`theme-color` keeps following `--background`.

### 3. A theme may be one person's

Schema (one migration, next in sequence; `alembic heads` first):
`themes.owner_user_id` — nullable, `REFERENCES users(id) ON DELETE CASCADE`, indexed with
`workspace_id`. NULL is the workspace's, as every row is today.

Rules:

- `list_themes` returns the workspace's themes plus the caller's own, and nobody else's.
  The bootstrap carries the same list. `Theme` on the wire gains `isMine`.
- A personal theme's slug is generated (`my-` plus random characters), never made from
  its name, so it cannot collide with or shadow a workspace slug and the existing unique
  index stands. Its name need only be unique among that person's themes.
- New routes for any signed-in member, guests included: `PUT /api/themes/mine` (create,
  or update by id) and `DELETE /api/themes/mine/{id}`. Both act only on rows the caller
  owns; somebody else's id is 404. The admin routes act only on rows with no owner.
- Twenty personal themes per person; the twenty-first is refused with a message.
- A personal theme's values are hex only, and the server checks the readable pairs on
  the palette it would produce (the theme's tokens over b0 for its mode) and refuses
  with `invalid_input`-family error naming the pair. The check is the same arithmetic the
  tests use, moved into the service; admin themes are not newly restricted by it.
- Not audited: it is a preference, like choosing a palette. No realtime event: another
  device sees a new theme on its next load.
- Deleting a theme that is chosen falls back as today (`pickThemeForMode` takes the
  first enabled theme of the mode); the client sets the preference back to the template
  the theme started from when it knows it, else the default.
- Leaving a workspace is a deactivation (`services/admin.py:235`), not a deleted row, so a
  person's themes stay and are there again if they are reactivated. The cascade is only
  for a row that is really deleted.

An ADR records this — "a theme is the workspace's or one person's" — and CLAUDE.md's
digest gains the sentence.

### 4. The picker and the editor

`features/settings/PreferencesCard.tsx` keeps its shape: the Light / Dark / System
control, then the palettes for each side. Each side's gallery becomes two groups,
"Templates" (workspace themes, presets first) and "Your themes" (the caller's, then a
"Make your own" tile). A tile of the person's own carries Edit and Delete.

The editor opens from "Make your own" (starting from the theme now chosen for that side)
or from Edit. It is a dialog, loaded lazily like every other overlay:

- Name.
- Six colours, each a native colour input with its hex beside it:

  | Field | Sets |
  |---|---|
  | Sidebar | `--sidebar`; `--sidebar-border` derived from it |
  | Sidebar text | `--sidebar-foreground`; `--sidebar-accent` and its foreground derived |
  | Selected channel | `--sidebar-primary` (its wash, its text, and badges); its foreground is black or white, whichever reads |
  | Buttons and links | `--primary`, `--ring`, `--sidebar-ring`; foreground black or white |
  | Page | `--background`, `--card`, `--popover`; `--muted`, `--secondary`, `--accent`, `--border`, `--input` derived |
  | Text | `--foreground` and the three surface foregrounds; `--muted-foreground` derived at 4.5:1 |

  Every token the six do not cover — `--destructive`, presence, unread, charts, a
  template's own border — is copied from the theme the person started from, so High
  contrast stays high contrast. If a copied colour fails on the chosen page, the message
  names the field to change ("Page"), never a colour the person cannot reach.

  Derivation happens in the client, in one tested module, and what is saved is the full
  set of resulting tokens as hex — the server stores colours, not a recipe, and checks
  what it is given. Editing an existing personal theme reads the six back from its tokens.
- A live preview on this window while the dialog is open, restored on Cancel, as the
  admin editor does.
- A line that says which pair fails, when one does, and Save disabled until none do. The
  server's check is the authority; the client's is the courtesy.
- The mode (light or dark) is the side it was opened from and is not editable.

Words on the page follow the mock-up 5a: "Only you see this", "Templates", "Your themes",
"Make your own", "Save theme".

### 5. Tests and gates

- API: owner isolation (another member, an admin and a guest cannot list, edit or delete
  mine; I cannot touch a workspace theme through the personal routes), the limit, hex
  only, the contrast refusal, the cascade, the two new presets passing every preset test,
  presets reaching an existing workspace.
- Web: the derivation module (six colours in, a palette that passes the pairs out, for
  light and dark sources), the picker's two groups, the editor's preview and restore,
  delete falling back.
- The ground: a test that fails if a row on the ground is drawn with a page token again;
  axe stays green on the pages CI already checks with Blob classic chosen for one run.
- `pnpm check`, `alembic check`, `torsor guard`, the bundle budget and the committed
  `cn-tables.ts` all hold. Protocol parity is untouched (no new event).

### Order of work

Three changes, each shippable alone, each one merge and so one deploy:

1. The ground reads its own colours (no visible change intended; see the comparison in §1).
2. The two templates.
3. Personal themes: migration, service and routes, picker and editor, ADR.

## Left to the builder

- How the ground's scope is expressed in CSS, and the exact mixes.
- Final preset values, within the table's intent and the tests.
- The derivation's formulas.
- Component structure inside settings, and the dialog's layout.
