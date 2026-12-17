---
type: decision
status: accepted
tags: [adr, design, web, themes, shadcn, tailwind]
links:
  [
    0007-user-content-is-data-never-code,
    0008-one-image-one-origin,
  ]
rules: []
---

# ADR 0043: Blob takes shadcn's look, a phase at a time

## Context

Until now Blob drew itself with its own CSS: about 12,600 lines under
`apps/web/src/styles/app/`, spending a hand-made token vocabulary in `tokens.css`, in the
palette called Meadow — a forest-green accent, warm paper greys, Instrument Sans — and its
inset-card frame. On 2026-10-29 the user asked for shadcn/ui to be applied across Blob.
Asked to narrow it, they chose the whole client rather than the consoles alone, shadcn's
look rather than Meadow's palette under shadcn's components, and preset `b0` from
`ui.shadcn.com/create`. What to do with workspace themes they left to the builder. The
design is `docs/superpowers/specs/2026-10-29-shadcn-whole-app-design.md`; it moves the
client in seven phases, each its own PR and each shippable, and this ADR is written with
the first. The product's behaviour does not change.

The constraint that shaped phase 1: a merge to `main` ships to production, so no phase may
leave a screen half-converted. Phase 1 therefore changes how every screen *looks* — colour,
type, radius — without yet converting a single component.

## Decision

**Blob wears shadcn's preset b0 everywhere, through variables. Tailwind and shadcn's
components come in over the next phases; until the last, the old CSS lives in a layer of
its own and reads shadcn's variables through bridges. A workspace theme is written in
shadcn's colour names.**

- **What b0 resolved to** (shadcn CLI, 2026-10-29): style `base-nova` (shadcn's "Nova"),
  primitives **Base UI** (`@base-ui/react`) and not Radix, icons Lucide, font Inter, radius
  `0.625rem`, base colour neutral, menus default and subtle. Tailwind is v4.3 through
  `@tailwindcss/vite`, configured in CSS. Inter comes from `@fontsource-variable/inter`,
  imported by `styles/index.css` so Vite bundles the woff2 and it is served from this
  origin: the CSP's `font-src 'self' data:` stays, and no font is fetched from a CDN
  (ADR 0008). shadcn's code lives in `apps/web/src/components/ui/`, imported through the
  `@` alias, with `components.json` at `apps/web/`; it is owned code, under Blob's lint and
  types.
- **One stylesheet, in layers.** `styles/index.css` is the only CSS entry. It opens with
  `@layer theme, base, legacy, components, utilities;`, imports Tailwind with
  `source(none)`, and adds an `@source` for each directory whose components have been
  converted — only `components/ui` so far. A path joins that list when its components are
  rewritten and not before: scanning the legacy markup would turn every class-like string
  in it into a utility nobody asked for. shadcn's variables are unlayered, in
  `styles/theme.css`; `tokens.css` and `app.css` are imported into `@layer legacy`, so they
  beat Tailwind's preflight and lose to a utility without an `!important` anywhere.
  Preflight is repaired for the legacy CSS by the block that opens `styles/app/base.css`:
  `revert` on margin, padding, border and the like, skipped inside `[data-slot]` so
  shadcn's own markup keeps the reset it was written against.
- **A name Blob and shadcn both owned is Blob's to give up.** shadcn's variables are
  unlayered and so outrank anything in `legacy`, and Tailwind's own sit in `theme`, which
  `legacy` outranks — either way a shared name silently changes meaning on one side.
  Blob's side was renamed with a `--blob-` prefix before shadcn's variables landed: the
  type scale (`--blob-text-*`), `--blob-radius-*`, `--blob-ease-in|out`,
  `--blob-font-mono`, `--blob-sidebar-width`, and the whole `--accent*` family, because
  `--accent` is Blob's brand green and shadcn's hover wash. `tokenNames.test.ts` fails when
  a Blob token shares a name with Tailwind's theme or shadcn's variables again, and when a
  rule under `styles/app/` reads one of theirs: only `tokens.css`, the bridge, may.
- **The legacy colour tokens are bridges.** `--bg`, `--text`, `--surface`, `--hairline`,
  `--danger` and the rest are `var()`s onto shadcn's variables, so a screen nobody has
  converted wears b0's colours the day this ships, and follows `--background` into dark by
  itself. Blob keeps a value of its own only where shadcn has no word: presence, unread,
  the agents' and people's tints, the backdrop, and every structure token — elevation,
  motion, stacking, density, and the frame. The radius scale is now derived from shadcn's
  `--radius`. The bridges are deleted with the legacy CSS in phase 7.
- **Dark mode keeps Blob's three states.** An explicit choice stamps `data-theme` on
  `<html>`; "system" stamps nothing and follows the OS, live, with no script. shadcn assumes
  a `.dark` class, which would make "system" a JavaScript job and flash on load, so
  `theme.css` writes the dark palette twice — under `@media (prefers-color-scheme: dark)`
  for `:root:not([data-theme='light'])`, and under `:root[data-theme='dark']` — and
  redefines Tailwind's `dark:` with `@custom-variant` to the same two conditions. The two
  copies are held identical by a test, and nothing may key on `.dark`.
- **Departures from b0's values, all for contrast.** Light `--muted-foreground` is
  `oklch(0.54 0 0)` where b0 has `0.556`, which is 4.34:1 on b0's own `--muted` and under
  WCAG AA; 0.54 is 4.64:1. Light `--destructive` is `oklch(0.54 0.22 27.3)` (`#d00114`)
  where b0 has `0.577 0.245 27.325` (`#e7000b`): Blob draws danger text on an 8% tint of
  itself (`.role-pill`, `.task-badge`, `.feedback-kind`, `.janus-banner`), and b0's red is
  4.13:1 there and 4.37:1 on `--muted`, where this one is 4.91:1 and 5.20:1 (5.67:1 on the
  page) — a slightly deeper red than shadcn's. Light `--unread-text` is `#a0663a`, because
  the colour it replaced was 4.42:1 on the page. In dark, an off switch's knob takes
  `--foreground`, through a dark-only bridge, as shadcn's own Switch does: the knob the
  bridge would otherwise give it, `--background`, is 1.7:1 on the off track.
  `styles/theme.test.ts` holds every b0 value, measures the muted grey on every ground it is
  drawn on, and measures destructive on the page, a card, the muted grounds and its own tint.
- **The themeable names are shadcn's, plus Blob's extras.** `services/themes.py` allowlists
  36 names in six groups — Surfaces, Text, Brand, Lines, State (destructive, presence,
  unread), Charts — by string. The groups are written out, not cut from one tuple by index
  as the 44 legacy names were, so adding a name moves nothing else. Only colour is
  themeable: `--radius` and every structural variable are not. A value is a hex colour, an
  `rgb()`/`rgba()`, or an `oklch()` — shadcn's own notation — with literal numbers only and
  ASCII only: no `var()`, no `calc()`, nothing that could carry a second declaration
  (ADR 0007: a theme is data, never CSS).
- **Stored themes were rekeyed, and the presets replaced.** Migration `0078` renames every
  stored theme's tokens old name to new. A name with one home goes there; one shadcn has
  several homes for (`--text` coloured the page, cards, popovers, a hover wash and the
  sidebar) goes to all of them; where the old stylesheet had several names for what shadcn
  has one (five greys of muted text, four hover washes) the first the theme sets fills it;
  thirteen old names have no counterpart and are dropped, listed in the migration's
  docstring, so a custom theme that set one loses that one colour and keeps the rest. `ensure_presets` inserts once and never refreshes, so the same
  migration overwrites the twelve shipped presets by slug with a frozen copy — Paper and
  Midnight are b0 light and dark exactly and set nothing, and the other ten are adjusted
  until every text pair, destructive on the sidebar included, is 4.5:1 against b0's values
  for what they leave unset, and their red reads at 4.5:1 on the 8–9% wash of itself that
  pills and badges are drawn on (`tests/test_themes.py` holds both from then on). None was
  retired: nobody's chosen theme falls back silently. The rewrite is safe to meet twice —
  a dict that already holds a name only the new vocabulary has is left alone — and
  `downgrade` is a best-effort inverse, not a no-op (see "Rolling back" below). The client
  keeps the palette it replays before hydration under `blob.theme.v2`, and never replays
  the old key's palette, because a stored `--accent` would now paint shadcn's hover wash
  in the old brand colour; the one thing it takes from the old key, on the first load
  after the move and until hydration removes it, is the viewer's explicit light or dark
  choice, so that someone who chose dark on a light OS does not see a light page until the
  bootstrap answers.
- **Browser chrome follows the page, not the brand.** The `theme-color` meta and the
  manifest's `theme_color` and `background_color` are `--background` (`#ffffff` light,
  `#0a0a0a` dark when no theme sets one). b0's `--primary` is near-black in light and
  near-white in dark, so a bar in that colour is a stark band over the page in both.
  `lib/theme.ts` writes the chrome as hex, because not every engine reads `oklch()` in a
  `<meta>`; `B0_HEX` carries b0's few values as hex for that and for editor swatches, and a
  test holds them to `theme.css`. The manifest cannot follow dark, and says white.
- **Meadow's palette goes; its frame stays.** This ADR supersedes the Meadow palette — its
  forest-green accent, warm paper greys and Instrument Sans — and keeps Meadow's frame.
  Light is unchanged: `.shell > .pane` and `.shell > .panel` are one card on the ground the
  top bar and the channel list share. In dark the arrangement is shadcn's: the ground
  (`--sidebar`, `oklch(0.205)`) is now *lighter* than the card (`--background`,
  `oklch(0.145)`), where Meadow set the ground below the page so the card lifted. The card is still a card; it no longer rises out of a
  darker well. Phase 4 maps the frame onto shadcn's inset sidebar.
- **The first load may grow to 260 KB gzipped.** It was 217.4 of 220 on `main`, and
  shadcn's overlays on Base UI will not fit in the 2.6 KB left. The user approved the
  ceiling; a phase raises `BUDGET_KB` to what it measures, in its own commit and never past
  260, and only after deleting what its components replace. Phase 1 measures 219.2 KB — the entry chunk
  is 151.6 and React 67.6 — and so leaves `BUDGET_KB` at 220 with 0.8 KB to spare: it fits,
  and the ceiling is raised by phase 2, whose Base UI overlays will not. Phase 7 ratchets
  the number down to what the finished app costs.

## Consequences

- The whole client changes appearance the day phase 1 merges: neutral greys instead of
  Meadow's warm greens, Inter instead of Instrument Sans, shadcn's radius. Every screen is
  readable and nothing is half-converted, but the screens still draw their own markup;
  they will look like b0 in colour before they look like shadcn in structure.
- Two CSS systems coexist for six phases. The stylesheet grew (31.7 to 37.4 KB gzipped at
  Tailwind's arrival, before any legacy rule left), and the entry chunk grows as classes
  replace rules. Each phase deletes the legacy file for what it converts, in the same PR.
- A custom theme survives, rekeyed, on the colours that have a home; colours that had none
  are gone for good. A theme saved before this release and replayed from a browser's
  `blob.theme` is ignored once, its light or dark choice apart, then replaced by the
  server's answer.
- `tests/test_theme_rekey_migration.py` pins the frozen presets and 0078's name lists to the
  live code (`test_the_frozen_presets_are_the_ones_shipped`, and `NEW_NAMES` equal to
  `THEMEABLE_TOKENS`). The first legitimate change to a preset or a themeable name will fail
  them; that is the moment to snapshot the migration's copy, not to edit it.
- Dark mode costs two copies of one palette, kept identical by a test, so that "system"
  works before JavaScript and an explicit choice works after it.
- **Rolling back past 0078 is a database step, not only an image step.** The old client
  applies `--accent` in both vocabularies, so a theme left on the new names would paint
  its hover wash in the brand colour on nine of the twelve presets and on any custom theme
  that set one; the old server refuses to save a rekeyed theme; and an old image cannot
  boot against a database at 0078 (Alembic: "Can't locate revision"). A plain revert PR
  passes CI on a fresh database and then fails to start in production. So run `alembic
  downgrade 0077` from the **new** image, in its running app container (the working
  directory holds `alembic.ini`), and only then repoint `BLOB_IMAGE_TAG` at an older
  commit; the new image's entrypoint upgrades again on every start, so do not restart it
  in between. The downgrade restores the twelve presets exactly and gives each custom
  theme back the colours the old vocabulary has a name for; the thirteen dropped names,
  the fallback greys and washes that shared a home, and the new vocabulary's own
  (`--secondary`, `--chart-*` …) do not come back, and an `oklch()` value, which the old
  grammar refused, is carried over as written. Upgrading again afterwards is safe.
- `CLAUDE.md`'s design-layer section is rewritten for this state, not for the end of the
  migration; phase 7 rewrites it again.

## Alternatives considered

- **Radix primitives under shadcn.** Still offered; rejected because b0 resolves to Base
  UI and the preset is what the user chose. Base UI animates its own exit and returns
  focus itself, which is what lets phase 2 retire `usePresence` and `DialogPresence`.
- **Meadow's palette on shadcn's components.** Rejected by the user: the point was the look.
- **Retiring custom themes.** Rejected: a workspace's saved theme must not disappear
  silently, and the twelve presets are what a person has to choose from.
- **Converting screen by screen, with the old and new palettes side by side.** Rejected:
  production would show a half-converted app for months. Bridging the legacy names onto
  b0's variables makes phase 1 one coherent look.
- **Leaving the legacy CSS unlayered.** Rejected: unlayered rules beat every layer, so no
  utility could ever override a legacy rule without `!important`.
- **shadcn's `.dark` class, or resolving "system" to an attribute in JavaScript.**
  Rejected: either makes the OS preference a script's business, and the page paints in
  the wrong mode until it runs. Blob's attribute-plus-media-query rule already does the
  job, and `@custom-variant` points `dark:` at it.
- **Keeping Blob's `--accent` and renaming shadcn's.** Rejected: shadcn's components and
  its CLI write `--accent`, and every `add` would fight the rename.

## Phase 2: primitives (2026-11-01)

Phase 2 replaced what `components/` draws — Dialog, ConfirmDialog, Confirmation, Menu,
Toasts, EmptyState, ListSkeleton, Avatar, PersonCard and the emoji picker's shell — and
put Icon on Lucide, with every public name and prop unchanged and no caller edited but one
attribute. What it decided, and why:

- **Overlays load after first paint, behind one lazy boundary.** shadcn's dialog, alert
  dialog, dropdown menu and popover stand on Base UI's overlay code and floating-ui.
  Imported statically under Vite 6, Base UI's menu alone took the first load from 219.1 to
  278.7 KB, its popover to 259.7 and its dialog to 243.4, and the chunk holding all four
  generated modules was 72.6 KB gzipped. Holding only what the four `*Impl`s use, it was
  45.2 KB under Vite 6 — smaller too because the Base UI internals and `cn` it shares with
  the avatar now come with the first load — and is 41.8 KB by `scripts/bundle-budget.mjs`'s
  method after the Vite 8 merge (41.9 with the fixes that closed the phase). The user chose
  to keep it off the first load (option A, 2026-10-30). `components/overlays/index.ts` is
  the barrel the chunk is built from and
  `lib/overlays.ts` the only module that imports it — dynamically, once, forgetting a
  failure so the next caller tries again. `preloadOverlays` asks for it once `App` has
  mounted and the browser is idle (`requestIdleCallback` with a 4 s timeout; a timer where
  there is none), and not at all on the unsubscribe or OAuth consent page, which open no
  overlay. `components/lazyOverlay.tsx` makes a component of one export: nothing until the
  chunk is here, and once it is, the overlay in the same render — a dialog's body must be
  in the document before its caller's effects run. Each first-load half mounts its lazy
  half on open and drops it after the exit, so a chunk that failed to load draws nothing
  and logs, and is asked for again on every render of a wrapper still mounted and on the
  next opening. The failure is caught where the import is awaited, not by a boundary round
  the overlay, so a render error in a dialog body or a menu item still reaches the app's
  `ErrorBoundary` and its report. A retry helps a transient failure, in an engine that
  fetches a failed module again; after a deploy mid-session the old chunk answers 404
  every time and only a reload helps. So `lib/staleBuild.ts`, installed in `main.tsx`,
  listens for `vite:preloadError` — which Vite 8's preload helper dispatches on `window`
  when a dynamic import rejects, as the built output shows — and says once per page, in a
  toast, that Blob was updated while the page was open and wants a reload. It does not
  prevent the default, so the import still rejects into `lazyOverlay`'s catch. The toast is
  seen where the app is still standing — the overlays, the calls engine, the terminal's
  xterm; a view that is a plain `React.lazy` (the consoles, help, the call surfaces) falls
  to App's error boundary instead, which replaces the toasts with its own Reload. And it
  says nothing while the browser reports itself offline, where the network is the likelier
  story. (Since 2026-12-17 a page also asks. Waiting for a chunk to fail told nothing to a
  tab that opened nothing new, and its owner went on seeing what had been fixed. Each
  socket that opens — an update closes them all — fetches the page as served and compares
  the files it starts from with its own; different ones mean a toast with a Reload button
  and "Reload to update" in the top bar until it is pressed. A chunk that will not load
  asks the same before it is called an update, and the error boundary says "Blob was
  updated" for a view whose chunk went with one, with the workspace as its other exit; a
  crash in an old tab is still "Something broke". Nothing reloads by itself.)
  `scripts/bundle-budget.mjs` fails the build when a first-load chunk carries
  `OVERLAY_SDK` — `data-base-ui-inert`, `--available-height` or `referenceHidden`, strings
  the browser reads and minification keeps — and when no chunk carries any of them,
  because the guard would then have gone blind.
- **Dialogs are Base UI's.** `components/overlays/DialogImpl.tsx` is the shell: shadcn's
  `Dialog` root and portal, Base UI's backdrop and popup at `--z-modal`, moving on the
  legacy `overlay-in`/`overlay-out`, which travel only by the motion tokens. Base UI draws
  a portal's contents a render or two after the portal, and every form here focuses its
  first field in a mount effect, so `DialogPresence` mounts the shell *above* the component
  that renders `<Dialog>`, and the contents tell it their name, host class, close and
  whether they are an alert through `lib/dialogHost.ts`, in a layout effect. A plain
  `{open && <Dialog/>}` makes a shell of its own, and its body arrives a render later.
  `ConfirmDialogImpl` is shadcn's alert-dialog parts inside that same root, configured as
  Base UI's `AlertDialog.Root` configures it — no dismissal by a click beside it,
  `role="alertdialog"`, focus on the question rather than the answer — so one shell serves
  both and a confirm leaves like any dialog. A dialog holds the top of `lib/useEscape`'s
  stack with a layer that closes nothing (`useEscapeLayer`) and lets Base UI's own listener
  close it, so a panel opened before it never hears the key. The layer is the first load's:
  `DialogPresence` takes it as the dialog opens, because a dialog opened before the chunk
  lands is open but not drawn, and an Escape pressed then went past it to the shell. Until
  the shell reports itself drawn the layer answers the key itself — stopped, default
  prevented — and the shell, once the chunk lands, closes the dialog as soon as the
  contents have registered their close; such a dialog is seen only for its exit. Its popup
  stops every Escape from inside it, which is what keeps Safari's composition-ending Escape
  — sent after `compositionend` with `isComposing: false`, and ignored by Base UI — from
  reaching the shell's listener on `window`, where it closed the thread or marked the
  channel read. A key from outside the popup — focus left on the body when the field it
  was in went away, or on a toast — the layer answers as it answers an early one: nothing
  inside the top popup was there to stop it, and Base UI's listener on `document` in every
  open dialog heard it, so "Confirm it’s you" asked over New channel closed both (found by
  the production smoke, in Chromium and Firefox).
  Focus goes back to the opener as the exit begins, not after it. `DialogPresence` was not
  retired, as the Alternatives above expected: it now holds a dialog through Base UI's exit
  (`onOpenChangeComplete`, with `FALLBACK_MS`, 400 ms, as the backstop rather than the
  floor) and takes its place on the Escape stack, and `usePresence` still holds everything
  that is not Base UI's. Known trades: toasts draw above dialogs, because
  `--z-modal` (90) is below `--z-toast` (110) on the ladder where the native top layer put
  a modal above everything — a toast and its × take clicks over a dialog, and close
  neither kind, because Base UI closes a modal only on a press on its own backdrop; and
  the command palette, a plain mount, takes focus a frame late — its own mount effect runs
  before its input exists, Base UI focuses the input on the next frame, and a key typed in
  that frame goes to the composer.
- **Menus and popovers are scaffolding until phases 4 and 5** (the user's decision,
  2026-11-01). They are not yet shadcn's DropdownMenu and Popover as shadcn means them. No
  caller was edited, so the callers still own their triggers and their items are
  `<button role="menuitem">`s beside a heading, a select and a time field: Base UI's list
  navigation and typeahead could not walk them, its `useListNavigation` would take the
  arrows from that select and time field, and Escape and a click outside must work before
  the chunk has arrived. So they keep the legacy look and Blob's own keys and dismissal,
  and Base UI only places them (flip, shift, `--available-height`, tracking as the page
  moves — `lib/menuFit.ts` is gone), animates them and focuses them: `MenuImpl`'s root is
  `disabled`, and both Impls cancel every close Base UI asks for. The shared pieces:
  `lib/useDismissal.ts`, the first-load contract — a click outside by `contains`, Escape
  through the stack, focus moving out, all suspended while the caller has a dialog up, and
  focus home on close; `lib/useHeldThroughExit.ts`, which mounts the lazy half while open
  and through its exit; `components/PanelAnchor.tsx`, the zero-size anchor where the old
  panel sat, which the panel is drawn into rather than at the end of `<body>`, because the
  callers' CSS keys on the panel being inside them (`:focus-within`, `:has()`), `contains`
  has to find it there and Tab order is the page's order; `components/overlays/inPlace.ts`,
  with the placement each caller's stylesheet asks for in `--menu-*` or `--popover-*`
  (registered not to inherit, by `@property` rules that sit in the `legacy` layer, which
  Chromium, Firefox and WebKit all honour there — see the browser pass below) and
  `takeFocus`, which moves focus in with `preventScroll` (Base UI's own initial focus
  scrolled the shell 115px when the composer's picker opened, a frame before the panel was
  placed) and only from where the panel was opened or from nowhere; and
  `components/menuItems.ts`, the one selector the arrows walk and focus starts on. The
  focus guards Base UI draws round a portal are hidden — the one after the last item
  swallowed Tab, handing focus to a trigger of Base UI's own that these panels do not have —
  and a canary in `Menu.test.tsx` and `Popover.test.tsx` fails if Base UI's attribute stops
  matching. Because Base UI takes a portalled panel's contents out of the tab order once
  focus leaves it, the keyboard moving focus out closes a menu or a person card, and so
  does it for the emoji picker, whose closing is otherwise its callers'. Not a pointer:
  from a `pointerdown` until the next key the pointer is the input mode, since a tap moves
  focus after the finger lifts, and a press is the click's to judge. A click on an open
  panel's own trigger — `aria-haspopup` with `aria-expanded="true"` — closes it and is
  stopped there. Let through, it reopened the panel in every engine (Codex on #43): a
  close from a listener of the page's commits before React's own handler runs, so the
  trigger's toggle saw the panel shut. That was true on main for the menus; Chrome and
  Firefox made it worse here by closing on the focus the press gave the button. The exit is in the design spec: phase 4 moves the account menu, the
  section menu and ChannelMenu to `DropdownMenuTrigger` and `DropdownMenuItem`, phase 5
  MessageMenu, and SchedulePicker becomes a Popover; then the root's `disabled`, the
  cancel-all, the anchor span, the guard hiding and its canary, the `--menu-*` properties
  and `components/Menu.tsx` go. Phase 5 also moves PersonCard and both emoji pickers to
  `PopoverTrigger`, and with them go `components/Popover.tsx`, `lib/useDismissal.ts`,
  `components/PanelAnchor.tsx`, the picker's pointer-mode focus-out close, the
  `@property --popover-*` rules and `PopoverImpl`'s cancel-every-close.
- **Checked in three engines.** On 2026-11-01, against the dev server and before the Vite 8
  merge, a Playwright 1.64.1 pass signed in as the seed's demo owner ran nine checks in
  each engine — among them a menu's focus and Tab, the schedule menu's placement and
  fields, Escape through a confirm opened from a menu item, the person card's Escape and
  focus return, a toast clicked over a dialog, and the emoji picker's click, tap and Tab —
  and passed Chromium 9/9, Firefox 9/9 and WebKit 8/9. The one miss predates this phase: a mouse click does
  not focus a button in WebKit, so the opener a menu or dialog captures as it opens is the
  message row or `<body>`, and focus goes back there rather than to the trigger; a keyboard
  open goes back correctly, and `main`'s Menu has the same opener logic. Base UI's own
  triggers fix it by construction in phases 4 and 5.
- **Legacy islands.** Legacy markup drawn inside a shadcn part — a dialog's body, the emoji
  picker's search and grid, an empty state's body and action — is wrapped in
  `[data-legacy]`. The preflight repair in `styles/app/base.css` applies inside an island
  and not inside a `[data-slot]` within it: every rule's condition is
  `:where(:not([data-slot], [data-slot] *), [data-legacy] :not([data-slot], [data-legacy] [data-slot] *))`,
  still zero specificity, and `styles/legacyIsland.test.ts` holds every rule to both
  clauses. A selector cannot ask which ancestor is nearest, so an island inside a component
  inside an island is not reached; nothing draws one.
- **Toasts stay on the first load.** A live region has to be in the document before its
  first message for that message to be announced, so `Toasts` is first-load code. It wears
  shadcn's toast surface in utilities and keeps Blob's engine — the store, the exit through
  `usePresence`, the merge that keeps a leaving toast from being read twice — and
  `toasts.css` is deleted. Confirmation is shadcn's muted note on the same engine.
- **First-load primitives.** Avatar is Base UI's with `keepMounted` on the image. Base UI's
  default mounts the `<img>` once it has loaded, with a starting style for a frame, so a
  cached photo faded in again every time a virtualised row remounted — motion keyed to
  mounting; kept mounted, the image reads its own `complete` before paint, and a cached
  photo is there on the first frame with no fade. The initials no longer crossfade into a
  fetched photo: the photo fades in and the letter goes. EmptyState is built from shadcn's
  `Empty` parts, kept to Blob's reading column, and ListSkeleton from its `Skeleton`, which
  pulses shadcn's way and not at all under reduced motion. Icon is a map onto Lucide
  behind the same 40 exports, sizes and strokes; four of them draw a different picture of
  the same thing — Send a paper plane (`SendHorizontal`), Huddle `Headphones`, Poll
  `ChartBar`, LeaveCall `PhoneOff`.
- **`cn` in build mode.** shadcn's parts merge classes with `cn`, which the avatar, the
  skeleton and the empty state bring onto the first load. `cn/vite` compiles merge tables
  for the class groups this client's sources use, and costs 2.2 KB less there than the
  package's whole tables (239.6 KB against 241.8, measured under Vite 6). The plugin writes
  `src/lib/cn-tables.ts` whenever a fresh scan differs, as every build, dev server and
  vitest run starts, so a stale copy never reaches the app or the tests; it is committed
  because the type checker reads it on a fresh checkout, eslint skips it, and CI's `check`
  job fails when the build it has just run rewrote it — left stale, it would land in the
  next person's unrelated commit. A Vite alias sends the CLI files' bare `import { cn } from "cn"` to
  `lib/utils.ts`, so they use the same bound function.
- **The budget.** Measured under Vite 6, the first load was 219.2 KB at phase 1, against a
  `BUDGET_KB` of 220. The overlay boundary, the dismissal contract and anchor and the
  restyled toasts and notes brought it to 220.8; the first-load primitives added about 18.7
  more — `cn` 8.9, Lucide's 39 glyphs (SettingsIcon has no caller) and its runtime 4.6, the
  Base UI code the avatar shares 3.2 and the avatar itself 1.1, the four components 2.3,
  the three `ui/` files 0.7, `class-variance-authority` 0.4, each gzipped alone. So the
  overlays the ceiling was raised for never reached the first load, and the primitives
  spent it. It measured 239.6 to 239.8 KB under Vite 6 as the phase closed, with
  `BUDGET_KB` at 241. After `main`'s move to Vite 8 was merged in, the same code measured
  231.6 KB, and 231.8 with the stale-build notice and the dialog's first-load Escape layer;
  `BUDGET_KB` is 233, 27 KB under the 260 KB ceiling: the measure rounded up, plus 1 KB,
  because the entry chunk embeds the recent commit subjects for "What's new", so the same
  code weighs a few hundred bytes more or less from one commit to the next, and a budget
  with no room would fail a docs commit.
- **One caller edited.** MessageRow's author button says `aria-haspopup="dialog"`, where it
  said `"menu"`: this phase made the person card a named dialog, and left alone the
  attribute would have been wrong.
- **Deferred to phase 7.** About 1 KB of icons that only lazy chunks draw rides the first
  load, because `Icon.tsx` is one module (per-icon modules behind the same exports would
  fix it); and `cva` with `clsx`, about 0.6 KB, is there only for `ui/empty`'s
  `EmptyMedia` variants, which EmptyState does not use.

## Phase 3: the three consoles (2026-11-03)

Phase 3 drew `/settings`, `/admin` and `/server` with shadcn's parts — the frame and its
nav, every section under `features/admin/` and `features/settings/`, the server's pages and
the theme editor — and deleted the legacy CSS wherever a console was its last user. The
consoles are still three lazy chunks, so none of their JavaScript reaches the first load
(their utilities in the stylesheet do; see the budget below). Five calls were made without
the user, and are recorded here as the plan promised:

- **The console nav is shadcn's Sidebar** (`components/ui/sidebar.tsx`, framing all three
  in `features/console/ConsoleShell.tsx`). From 768px the nav is a column on the ground
  and the page is `SidebarInset` beside it; below, the nav is the Sidebar's Sheet, which
  traps focus, closes on Escape and gives focus back to the button that opened it — the
  drawer it replaced did none of the three. The generated component's two global side
  effects are stripped: the `sidebar_state` cookie, which would ride on every request for
  nothing, and the ⌘B shortcut, which no Slack user's fingers expect. Phase 4 reuses the
  component for the channel list.
- **The narrow breakpoint moved from 900px to 768px**, shadcn's own (`hooks/use-mobile.ts`)
  and Tailwind's `md`: the nearest step to where the chat's Meadow frame starts, one pixel
  before it (769px, `styles/app/the-frame.css`). Between 768 and 900 the nav now stays
  beside the page instead of folding into a drawer.
- **Selects stay native** (`ui/native-select`), not Base UI's `Select`. A native select
  keeps the phone's own picker and the platform's keys, brings no popup code into the
  console chunk, and the ~30 select callers and their `fireEvent.change` tests keep their
  semantics.
- **The charts stay hand-drawn**, coloured from the theme; shadcn's `chart` would bring
  recharts, and nothing here needs it. They are not SVG, as the plan said: Health's trend
  (`health/TrendChart.tsx`) is a row of full-height buttons, one per sample, each drawing its
  bar scaled by a custom property and coloured from `--chart-1..5`, and Apps' "Runs this
  week" is a row of bars in `--primary`, scaled the same way. Usage has no chart: it is a
  table.
- **`WhatsNewView` is not a console page.** It lives in `features/settings/` but renders as
  a pane in the chat shell, so it keeps its legacy markup and `which-build-this-is.css`
  until phase 6, and Tailwind still scans `features/settings/` a file at a time;
  `features/console` and `features/server` are one `@source` each, as `features/admin` is.

And what the phase settled on the way:

- **The page body was an island, and is closed.** While the sections were converted a
  group at a time, the body was a `data-legacy` island, so what was not yet converted kept
  the browser defaults `styles/app/base.css` hands back. The cost was the one the phase 2
  addendum named: an island inside a component inside an island is not reached, so the
  islands sections kept inside cards — what an agent remembers and its notes
  (`LegacyRows`) and its terminal, all `features/agentic/`'s, and the chat's own run card
  (`features/messages/AgentRunCard.tsx`) in the run log — went without the repair until
  the end. With every section converted the body is `data-slot="console-body"`: preflight
  holds there as inside any shadcn part, and the islands in its cards are reached. The
  setup panels — Janus's, the bridge's — are islands too, between the cards rather than
  inside them. `base.css` did not change, because its island clause
  already reaches an island inside a component that no island encloses;
  `styles/legacyIsland.test.ts` now asks where the two clauses reach of a reader of their
  own small grammar (happy-dom answers `:not()` with descendant combinators wrongly), and
  `ConsoleShell.test.tsx` holds the body to being no island. The top bar stays one, inside
  the Sidebar's provider. The legacy rules `features/agentic/` still draws with the
  consoles' old classes are one sheet, `app/an-agents-memory-and-setup.css`, which goes
  when that markup is converted.
- **Touch targets are the components'.** The 44px minimum under a coarse pointer is baked
  into the ui components — `pointer-coarse:min-h-11` on the button, input, native select,
  tabs, toggle and the sidebar's menu button, the width too on an icon button, and a 44px
  invisible hit area round a switch and a checkbox, which keep the size they are drawn at —
  and `components/ui/touchTargets.test.ts` holds them to it, so a call site cannot forget.
  One exception: Health's trend columns are full height but cannot be 44px wide, since up
  to 96 samples share the plot's width on a phone; the chart pans by a swipe instead.
- **Rules for the phases after.** A hint is tied to its control with `aria-describedby`
  (shadcn's `FieldDescription` carries no id). The visible label is the accessible name,
  never an `aria-label` over it. A busy button is `focusableWhenDisabled`, so it keeps
  focus. A table scrolls sideways below `md` and never clips. A textarea that can hold long
  text is bounded. A card's list, settings and table are `CardRows`, `CardFields` and
  `CardTable` (`features/console/Card.tsx`).
- **The budget.** In JavaScript the consoles add nothing to the first load but the class
  groups they give `cn-tables.ts`. It measured 232.2 KB as the phase closed, so `BUDGET_KB`
  is 234 — the measure rounded up, plus 1 KB — 26 KB under the ceiling. The stylesheet is
  another matter. The consoles' Tailwind utilities land in the one first-load stylesheet,
  `dist/assets/index-*.css`, which every first paint loads, and it grew from 40.7 KB
  gzipped at phase 2's tip to 46.2 KB at the end of phase 3 (240.7 to 293.9 KB raw). That
  is after deleting 3,139 lines of legacy CSS, the source in `styles/app/` going from 325
  to 255 KB. `scripts/bundle-budget.mjs` measures only the JavaScript `index.html` asks
  for, so it cannot see this. The spec leaves CSS unbudgeted but says it "should end
  smaller than it starts", and it started at 31.5 KB gzipped. Taking that back is phase
  7's, where a stylesheet of the consoles' own, loaded with their chunk, is one way to
  look at it.

## Phase 4: the shell (2026-11-19)

Phase 4 drew the chat shell with shadcn's parts — the channel list on
`components/ui/sidebar.tsx`, inset, with an icon rail and a Sheet below 768px; the top bar;
the account menu, the workspace switcher, the section menu and ChannelMenu as real
`DropdownMenu`s; ⌘K as `Command` — and deleted the shell's legacy CSS where the shell was
its last user: 1,212 lines, three files of them whole (`top-bar.css`,
`view-switching-in-the-bar.css`, `command-palette.css`), the source in `styles/app/` going
from 255 to 226 KB. It made one layout change, and that one was the user's:

- **"Sidebar only" (the user's decision, 2026-11-19).** The top bar's view tabs —
  Messages, Activity, Files, Channels — repeated the sidebar: Channels was Browse
  channels, and Activity overlapped Mentions. So the shell had two navigation systems
  where Slack has one. The tabs went, and the sidebar is the one navigation. Every place a
  tab reached is reachable from the sidebar, Activity and Files as rows of their own, and
  every old URL opens what it opened. It is the one layout change the migration makes, and
  the spec records it as the exception to its no-layout-change non-goal.

The calls made without the user, as the plan listed them and as they turned out:

- **Menus own their triggers through `lazyDropdown`** (`components/lazyDropdown.tsx`), not
  through phase 2's caller-owned `components/Menu.tsx`. Phase 2's addendum expected Base
  UI's own triggers to end the reopen-on-trigger-click trap and WebKit's lost focus return
  by construction, and a statically imported Base UI menu had taken the first load 59.6 KB
  past its budget. So a menu is a module — an ordinary shadcn `DropdownMenu` with its own
  `DropdownMenuTrigger` — imported lazily and preloaded beside the overlay chunk by
  `preloadAlso` (`lib/overlays.ts`). Until it lands, a placeholder trigger stands in: the
  caller's own button, with `aria-haspopup="menu"` and `aria-expanded="false"`. A press on
  it opens the menu once the module arrives, unless the person has moved on first — by Tab,
  by Escape, or by focus going elsewhere — and then the module lands closed. The Escape
  that lets a press go is observed, not consumed, since no menu is on screen for it to
  close. A module that is already here is drawn in the wrapper's first render, with no
  placeholder frame; a focused placeholder hands focus to the real trigger as it is
  swapped; a failed import keeps the placeholder, logs once per attempt and is tried again
  on the next press. Four menus use it: the account menu, the workspace switcher's, the
  section menu and ChannelMenu, which opens from a sidebar row, from the folded rail and
  from the conversation's header through one shared pair (`features/channels/lazyMenus.ts`).
  Each module is under 2 KB gzipped; the Base UI menu code they share with the overlay
  barrel is one lazy chunk, `dropdown-menu-*.js`, which is where `OVERLAY_SDK` now finds its
  marker. A menu's dialogs — Leave, Archive, Move to a section, Rename, Delete — are drawn
  outside its `DropdownMenu`, so they outlive its exit, and every way one ends gives focus
  back to the trigger; a menu closes when the path changes. `components/Menu.tsx` stays for
  MessageMenu and SchedulePicker, which are phase 5's.
- **The phone Sheet is lazy.** The sidebar's mobile branch is
  `components/overlays/SidebarSheetImpl.tsx`, reached through `lazyOverlay`, so `sheet.tsx`
  is not on the first load. It mounts on first open and stays mounted, so that Base UI can
  play its exit — but only while the overlay chunk has loaded: after a failed chunk nothing
  was drawn, and a wrapper left mounted would ask for the chunk again on every render of the
  chat. While it is open, `Sidebar` holds a layer on the shared Escape stack
  (`useEscapeLayer`), which answers an Escape pressed before the chunk has drawn the Sheet,
  and the Sheet's popup stops the key as a dialog's does. So one Escape closes the Sheet
  and nothing behind it — not the thread, and not "mark as read". The consoles' Sheet does
  the same. On a phone the Sheet has a header, the workspace's mark and name, which keeps
  its close button off the first row; choosing a row closes it, and so does arriving
  anywhere else.
- **The shell is `SidebarProvider` with `Sidebar variant="inset" collapsible="icon"`**
  (`app/Workspace.tsx`, `features/channels/Sidebar.tsx`). Views stay `main.pane`, children
  of the provider, and `SidebarInset` is not used: `e2e/contract.e2e.ts` keys on
  `main.pane`, and a second `<main>` would nest. The provider keeps the `.shell` class and
  `data-panel`, `data-panel-kind` and `data-in-call`, which `the-frame.css` and `calls.css`
  read until phase 5, and its own `data-slot` is overridden to nothing: a root with one
  would take `base.css`'s preflight repair away from every legacy view inside it
  (`app/Workspace.shell.test.tsx` pins it). The list's panel is drawn inside its grid cell
  (`absolute inset-y-0`), not fixed to the window as the generated one is, so a call's bar
  keeps the cell under it, and the fold is instant, as it was. The folded rail is 80px: a
  64px `--sidebar-width-icon` (`--blob-sidebar-rail`, 4rem, where the old rail was 84px)
  inside the inset's gap, of 44px rows with the badge in a corner. `:has()` on the
  provider's sidebar child now lays out the folded grid and the folded call bar. A rail
  row's Options button sits in the row's bottom-right corner and is in the tab order, so
  ChannelMenu is reachable folded. The fold is still kept in `localStorage`
  (`blob.sidebar.collapsed`).
- **Activity and Files are rows; Tasks and Activity have their own glyphs.** Activity is a
  new row beside Mentions, not a rename of it: `/activity` opens All and lights Activity,
  `/mentions` opens the Mentions filter and lights Mentions, so nothing a person already
  used went away. Merging the two is left to the user. Files is a row at `/files`, lit for
  `/files?channel=…` too, with the glyph Tasks gave up. Tasks is Lucide `ListTodo`
  (`TaskIcon`) in the sidebar, Home's "Open tasks" and the Tasks empty state — `SquareCheck`
  reads as one finished item, not a list of them — and Activity is `Bell` (`ActivityIcon`),
  as Slack's is. `Icon.tsx` has 41 glyphs.
- **The list's trigger is shadcn's `PanelLeft` button at the bar's left.** Below 768px it
  opens the Sheet ("Open channel list"); from 768px it folds the list to its rail ("Hide
  channel list" / "Show channel list"). The workspace mark is a plain `aria-hidden` mark
  again, in the chat's bar as in the consoles'. Without the tabs the chat's bar has room:
  Search is centred and keeps its label at every width, Invite is an icon on a phone, and
  the account trigger is named for its person and their connection ("Ana (connected)"),
  with the avatar and dot hidden from the name. Feedback from the account menu opens a frame
  after the menu has gone, so its snapshot holds no menu. The bar is converted markup in the
  consoles too, no longer a legacy island there.
- **The narrow breakpoint is 768px everywhere in the shell** — `useIsMobile`'s
  `max-width: 767px`, Tailwind's `md` — so the frame starts at 768px (it was 769) and the
  legacy narrow rules end at 767px (they ended at 768). Phase 3 made the same choice for the
  consoles.
- **The dark frame has a visible ring.** `--elev-frame`'s ring in both dark blocks of
  `tokens.css` went from 7% to 14% white, about 1.4:1 against the ground where it was
  1.2:1. The ground and the card keep b0's values, because Midnight is b0's dark exactly.
- **⌘K is cmdk 1.1.1, pinned, in a chunk of its own** (`features/palette/CommandPalette.tsx`),
  preloaded with the overlays, so cmdk never reaches the first load. It still opens inside
  `components/Dialog.tsx` and keeps its place on the Escape stack. The plan said `lazy()`;
  it is a loader hook (`features/palette/lazyPalette.ts`), for two reasons. React holds a
  Suspense retry back until 300 ms after its fallback committed, so even a chunk the
  preload had landed opened about 400 ms late. And a failed lazy import throws to the app's
  `ErrorBoundary` — "Something broke" over the workspace, for a keystroke — and caches the
  rejection, so ⌘K stayed dead until a reload. Now a palette whose chunk is here is drawn in
  the render that opens it; a chunk that will not load is a toast and a closed palette; and
  the next ⌘K asks for the module again. Chromium and Firefox fetch it again. WebKit keeps a
  failed module for the life of the page and never asks the network twice (seen in the
  production-bundle smoke, 2026-11-21), so there only a reload helps — and
  `lib/staleBuild.ts`'s notice, shown once as the idle preload fails, is gone
  six seconds later. So the toast itself asks for the reload ("Couldn’t open search. Reload
  the page to try again."), which works in every engine, or, offline, says that instead. A ⌘K pressed
  before the chunk lands draws nothing until it does; keys typed in between go where focus
  is, except Enter, which is swallowed so a half-typed query is never sent from the
  composer.
  `ComboboxState` corrects cmdk's input, which hard-codes `aria-expanded="true"` and, when
  cmdk selects a row itself (on opening, on a new query), computes `aria-activedescendant`
  before the new selection is drawn, so it named the row an arrow had left: it writes both
  from the listbox in a layout effect after every commit, and reads cmdk's own markup,
  which is why cmdk is pinned. `vimBindings` is off, because cmdk reads ⌃K as "up" and ⌃K
  opens the palette. Home and End, with any modifier, keep the input's caret; ⌘↑ ⌘↓ and
  ⌥↑ ⌥↓ stay cmdk's. The generated `CommandDialog` is removed, so the chunk cannot pull Base
  UI's dialog in that way; cmdk's own unused Radix dialog rides in the chunk.
- **`SidebarMenuButton`'s `tooltip` prop is stripped,** with its static `Tooltip` import,
  which would have put Base UI's tooltip on the first load. The plan gave rail rows Blob's
  `data-tooltip`; they carry `title` instead, with the name as `aria-label`, because the
  CSS tooltip's `::after` is clipped by the button's `overflow: hidden` and the scrolling
  list. The title is set only on the rail, where no row shows its name, and a person's row
  keeps one while it says their status. The group actions keep `data-tooltip`.

And what the phase settled on the way:

- **Rules for the phases after.**
  - A lazy module is preloaded through `preloadAlso`, registered as it is defined, so it
    starts with the overlay chunk once the browser is idle, and never on a page that opens
    no overlay.
  - A test that opens a lazy module awaits its loader at the module's top level
    (`await ChannelMenu.preload()`, as `test/overlayChunk.ts` does for the overlays). A cold
    import inside `findBy`'s one-second window passed alone and timed out under the full
    suite's load.
  - Nothing a keystroke opens is a `lazy()`. It is a loader hook that draws a module that
    has arrived in the same render and turns a chunk that will not load into a toast.
  - A shadcn wrapper drawn round legacy views gives up its `data-slot`, as the shell's
    provider does, or the preflight repair stops reaching every view inside it.
  - A lazy half kept mounted for its exit is kept only while its chunk has loaded.
  - A first-load half takes its layer on the Escape stack as it opens, and answers an
    Escape that comes before its chunk has drawn it: dialogs since phase 2, the Sheet now.
  - A menu's dialogs are drawn outside its `DropdownMenu`, and every way one ends gives
    focus back to the trigger. A menu closes when the path changes.
  - A generated component's static import of an overlay part is cut, not accepted: the
    sidebar's tooltip, `command.tsx`'s `CommandDialog`.
  - cmdk is bumped only with `ComboboxState` and the a11y tests that pin it checked again.
- **The budget.** The JavaScript first load measures 239.7 KB, against main's 231.5 at
  e6414252, so `BUDGET_KB` is 241 — the measure rounded up, plus 1 KB — 19 KB under the
  ceiling. It was 238.9 until the last fix wave gave the shell's menus and a pending ⌘K
  their layers on the Escape stack, which put `lib/useEscape.ts` on first paint (+0.8 KB). The growth is the shell, all of it in the task that put the sidebar on first
  paint (+9.3 KB): `ui/sidebar.tsx` and the converted list add about 5.6 KB to the entry
  chunk, and they bring Base UI's shared render and DOM helpers (`useRender`, `mergeProps`,
  floating-ui's DOM utilities; the `reason-parts` chunk, 2.6 KB), which on main lived only in
  a lazy chunk. `cn`'s engine and tables (`utils`, 8.7 KB) and clsx with cva (`dist`, 0.5 KB)
  became first-load chunks of their own in the same change, but a build of e6414252 has both
  inside main's entry chunk: they have been on the first load since phase 2, and are not
  growth. ⌘K leaving the entry chunk gave 2.2 KB back. The palette's chunk is 20.97 KB
  gzipped (as Vite reports it), with a 1.35 KB `input-group` chunk beside it. The
  stylesheet now has a budget of its own: `scripts/bundle-budget.mjs` also measures every
  stylesheet `index.html` links, gzipped as the scripts are, and fails past
  `CSS_BUDGET_KB`, or when it finds none. It measures 44.7 KB (291.3 KB raw), against
  main's 45.4 by the same method — 45,424 bytes by `gzip -9` against the 46,152 phase 3
  recorded as 46.2 KB — so the consoles' utilities did not need a stylesheet of their own
  here, and `CSS_BUDGET_KB` is 46, the measure rounded up, plus 1 KB. A phase that grows it
  raises it in the commit that says why. Getting back to the 31.5 KB it started at is still
  phase 7's.
- **Left for later.** Whether Activity and Mentions become one row is the user's call. A
  person row's accessible name starts with the avatar's initial ("A Ana") when there is no
  picture, because the initials are not hidden from it; that predates this phase and is
  `Avatar`'s, for phases 5–6.

## Phase 5a: the conversation's menus and popovers (2026-11-21)

Phase 5 ships as three PRs, stacked: 5a, the menus and popovers; then 5b, the message
list, and 5c, the composer and the right-hand panel, both cut from 5a. The spec lets
phases 5 and 6 split by screen, each PR finished on its own. 5a goes first because it is
behaviour rather than paint, and the other two re-skin files it touches (`MessageRow.tsx`,
`Composer.tsx`). It moved every popup in the conversation onto a trigger of its own — a
message's More actions is a `DropdownMenu`, the schedule clock a `Popover`, the person card
and both emoji pickers open from a `PopoverTrigger` — and then deleted phase 2's
scaffolding. The calls made without the user, as the plan listed them and as they turned
out:

- **One way to own a trigger, for menus and popovers alike.** Phase 4's `lazyDropdown` is
  now `components/lazyTrigger.tsx` — `lazyTrigger(load, { name, popup, mount })`, `popup`
  being `'menu'` or `'dialog'` — on one loader, `lib/lazyModule.ts`, which ⌘K's
  (`features/palette/lazyPalette.ts`) stands on too. `lazyDropdown` is `lazyTrigger` with
  `popup: 'menu'`. The module is an ordinary shadcn `DropdownMenu` or `Popover` with
  `defaultOpen` and its trigger rendered from the caller's button; until it lands, that
  button stands in, says what it opens, and holds a press — the module opens with
  `defaultOpen` when it arrives, unless the person moved on first — with a layer on the
  Escape stack while it waits, and hands focus to the real trigger as it is swapped.
  `features/messages/lazyPopups.ts` is the conversation's four: `MessageMenuPopup`,
  `SchedulePopup`, `PersonCardPopup` and `EmojiPopup`.
- **A row's popups mount on the first press** (`mount: 'press'`). The list is virtualised,
  so a row mounts on every scroll, and each has three popups — More actions, Add reaction
  and the person card — that would otherwise be three closed Base UI roots rebuilt every
  time. Until somebody presses, the row draws the placeholder, which looks and reads the
  same; the press draws the module, open, and from then on it stays drawn for that row's
  life. The composer's emoji picker mounts on press too, since a thread's composer comes
  with every thread. The shell's menus and the clock, one per composer, keep
  `mount: 'arrival'`.
- **Remind me… is a submenu** (`DropdownMenuSub`) of its presets, as Slack's is. Its presets
  used to unfold inline inside the menu.
- **The toolbar is held up by `.message-actions:has([data-popup-open], [data-popup-held])`.**
  Base UI marks an open trigger `data-popup-open`, and the panel is no longer drawn inside
  the row, so the row's `:hover` and `:focus-within` stopped holding the toolbar up the
  moment the pointer left for the popup. The rule asks the toolbar, so it holds for a popup
  opened from the toolbar — More actions, Add reaction — and not for the person card, whose
  trigger is the author's name outside it. `data-popup-held` is the menu's and the picker's
  own, from the open until `onOpenChangeComplete(false)`, because `data-popup-open` goes as
  the close begins while focus comes back only after the 100 ms exit, and the toolbar's
  120 ms hide left one dropped frame between a keyboard user's focus and `<body>`.
- **A dialog opened from a message's menu gives focus back to the row.** By the time it
  closes the toolbar is hidden, and a `visibility: hidden` More actions cannot take focus,
  so focus fell to `<body>`. `DialogPresence` and `DialogImpl` take an opt-in `returnFocus`,
  asked as the dialog leaves; a null answer falls back to where focus was as it opened.
- **A popup whose module will not load says so,** once per attempt however many presses
  were waiting: "Couldn’t open ⟨name⟩. Reload the page to try again.", or, offline, that it
  cannot open while offline. That is ⌘K's wording from phase 4, for the same reason —
  WebKit keeps a failed import until a reload, so another press never helps there — and
  `lib/lazyModule.ts` is now the one place it is said. Phase 4's menus, which only logged a
  failed load, toast it now as well.
- **The clock and both emoji pickers are dialog-kind popovers** (`aria-haspopup="dialog"`).
  The clock holds a list of presets, a Repeat select and a time field, and the pickers a
  search and a grid; under ARIA none of those is a menu item, and Base UI's menu would have
  taken the select's and the field's arrows. The person card was a named dialog already
  (phase 2).
- **Every menu and popover takes its layer on the Escape stack through
  `lib/useMenuEscapeLayer.ts`**, as the shell's menus did in phase 4, its submenus
  included. A submenu's popup is portalled beside its menu's, not inside it, so a key from
  there counted as from outside, and one Escape in Remind me… closed the whole menu; the
  layer now holds every popup an item of the menu opened, at any depth, found by the
  relation assistive tech reads (`aria-haspopup="menu"` and `aria-controls`). The popovers
  were not in the plan's list: without a layer, an Escape inside one opened beside a
  stack layer — the file panel — closed the panel and left the popover open, phase 4's
  defect again. The hook decides by popup and trigger, so nothing in it was menu-only.

And what the phase settled on the way:

- **A menu inside a dialog takes its own Escape.** The spec said `Opening`'s `holds` would
  have to change once a menu inside a dialog was a real one, and the test written first
  (`components/Dialog.test.tsx`, a plain shadcn `DropdownMenu` opened inside `Dialog`)
  failed: Base UI portals the menu into the dialog's portal node, beside its popup, so the
  dialog's layer took a key from the menu for one from outside, closed the dialog, and the
  menu never heard it. `holds` now asks the portal node (`[data-slot="dialog-portal"]`),
  which holds the backdrop, the popup and whatever was portalled from inside it; the first
  Escape closes the menu with focus back on its trigger, and the second the dialog. Blob's
  own menus never met this, because each brings a layer of its own, which is innermost and
  lets the key through to Base UI; a popup that brings none did.
- **What was deleted.** `components/Menu.tsx`, `components/Popover.tsx`,
  `components/PanelAnchor.tsx` and `components/menuItems.ts`;
  `components/overlays/MenuImpl.tsx`, `PopoverImpl.tsx` and `inPlace.ts`, with their
  exports from the overlay barrel — and with them the menu root's `disabled`, both Impls'
  cancel-every-close and the hidden focus guards; `lib/useDismissal.ts` and
  `lib/useHeldThroughExit.ts`; the emoji picker's pointer-mode focus-out close; and their
  tests, the `[data-base-ui-focus-guard]` canary in `Menu.test.tsx` and `Popover.test.tsx`
  among them, and `Popover.chunk.test.tsx` before them. That is 888 lines of source and
  1,241 of tests. In the stylesheets: the `@property --menu-*` and `--popover-*` rules,
  `scheduling.css` whole, most of the emoji picker's sheet, the rule that lifted a message
  row while a panel was open inside it (nothing in a row is a panel now), and
  `--focus-ring-offset`, a knob on the focus ring whose last setter was the emoji cell.
  `styles/legacyIsland.test.ts` lost the case that held the in-place panels to the legacy
  `overlay-in` and `overlay-out`; shadcn's popups are held to reduced motion by "zeroes the
  transforms shadcn animates on an overlay’s first and last frames", the first case of
  that file's reduced-motion block, which stills their transforms.
- **The budget.** The JavaScript first load measures 235.4 KB, against 238.8 at the phase's
  start (6916ce47): the person card and the emoji picker left it for chunks of their own,
  and `Popover.tsx` dropped out of its import graph and was deleted. So `BUDGET_KB` comes
  down from 241 to 237 — the measure rounded up, plus 1 KB — 23 KB under the ceiling. The
  stylesheet measures 44.2 KB, against 44.7, and `CSS_BUDGET_KB` stays 46 by the same rule.
  No chunk `index.html` names carries the code of `MessageMenuPanel`, `SchedulePanel`,
  `EmojiPopover` or `PersonCard`; their names are in the entry chunk only as the paths of
  their dynamic imports.

## Addendum — the ground reads its own colours (2026-12-15)

Two statements above stopped being exact. The departures from b0 are no longer "all for
contrast": a third is structural — `--sidebar-primary` and `--sidebar-primary-foreground`
are `var(--primary)` and `var(--primary-foreground)` in light and in both dark blocks,
where b0 has a literal equal to them in light and a blue in dark. And Midnight is b0 dark
except for that pair. The reason is that everything drawn on `--sidebar` — the channel
list, the top bar, the consoles' nav, the call bar — now draws with the sidebar's own
colours and never the page's (`styles/ground.test.ts`), so the row you are on, the mention
badge and the workspace tile read `--sidebar-primary`, and a theme that sets only
`--primary` must keep its brand there. Secondary text on the ground is no longer
`--muted-foreground` but `--sidebar-foreground` at 60% over `--sidebar`, mixed in sRGB so
the contrast checks are exact; the pairs a theme must pass changed with it
(`tests/test_themes.py`, `lib/themeContrast.ts`). A ghost button on the ground still
hovers with the page's wash, which the next release clears before a template may give the
sidebar a colour unlike its page.

The owner then asked for High contrast's sidebar text to stay dark: the mix is `#616161`
there (5.53:1) where it had been `#333333` (11.29:1), in the palette people pick for
legibility. So the mix is now only the default of a themeable name of Blob's own,
`--sidebar-muted-foreground` — the 37th, in the Text group — and High contrast sets it to
`#333333`. Migration `0080` gives that one colour to every stored High contrast; it leaves
a workspace's own themes alone, a copy of High contrast among them. Its `downgrade` takes
the name out of every theme, because the release before refuses to save one that has it.
The other eleven presets leave it unset and draw what the paragraph above says.
