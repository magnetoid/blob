# Slack-style Templates and Personal Themes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Two Slack-style templates ("Blob classic", light and dark) anybody may choose, and themes a person makes for themselves from six colours, readable by construction.

**Architecture:** Everything drawn on `--sidebar` stops borrowing page colours and reads the sidebar's own tokens, which is what lets a sidebar differ sharply from its page. The templates are then two more rows in `PRESETS`. A personal theme is a `themes` row with `owner_user_id` set; six colours are expanded to a full hex palette by one client module, and the server checks the palette's readable pairs before storing it.

**Tech Stack:** FastAPI, `text()` SQL, Alembic, pytest (API); React, Tailwind 4, shadcn on Base UI, zustand, vitest (web); `packages/shared` types.

**Spec:** `docs/superpowers/specs/2026-12-15-slack-style-templates-and-personal-themes-design.md` — read it first; this plan argues from it.

## Global Constraints

- Three parts, three pull requests, merged in order; **a merge to `main` deploys to both live sites**, so nobody merges without the owner's word. Branch from `main` for each part.
- Defaults stay `paper` and `midnight`. No existing preset's stored values change. The 36 themeable names do not change. (One exception, the owner's, 2026-12-15: `--sidebar-muted-foreground` is the 37th, and High contrast sets it — migration 0080. A template or a personal theme leaves it unset unless its mix fails 4.5:1.)
- All SQL is `text()` with bound parameters, in `services/`; routers hold none. No `session.add(`, no `select(`, no `OFFSET`.
- Error codes are a contract: FastAPI's 422 stays remapped to 400 `invalid_input`; new refusals use `bad_request(..., "invalid_token")`, `conflict(...)`, `not_found(...)` from `lib/errors.py`.
- CSS: no rule under `styles/app/` reads a shadcn variable; no new token name that Tailwind or shadcn owns; nothing keyed on `.dark`; themed values are literal colours only.
- First load: 237 KB JS / 46 KB CSS gzip, 235.5 KB measured on 2026-12-14. The editor and its derivation module must not be in a first-load chunk; no first-load import of `ui/dialog`, `ui/popover`.
- Commit `apps/web/src/lib/cn-tables.ts` whenever a build rewrites it. One change per commit, messages in the repository's prose style.
- Gates per part: `pnpm check`, `(cd apps/api && uv run alembic check)`, `torsor guard --strict --severity error`, `pnpm build && node scripts/bundle-budget.mjs`.
- Copy, exactly: "Only you see this", "Templates", "Your themes", "Make your own", "Save theme".

## Review Focus

1. A person with twenty themes saves a twenty-first → refused with a sentence, nothing stored (Task 6).
2. A personal theme's id sent to the admin routes, or a workspace theme's id sent to the personal routes → 404, row untouched (Task 6).
3. The chosen personal theme is deleted on another device → this device falls back to a theme of the same mode and does not paint a half palette (Task 9).
4. A six-colour choice whose page and text are nearly the same colour → the editor names "Text" or "Page", Save is disabled, and the server refuses the same payload if sent anyway (Tasks 5, 7, 8).
5. A workspace whose admin already owns the slug `blob-classic` → their theme is kept, and bootstrap does not write on every load (Task 4).

---

# Part 1 — The ground reads its own colours (PR 1, no intended visible change)

**Amended while building (2026-12-15).** What was built differs from the tasks below in
these points, and the spec's §1 has the reasons:

- The selected row is `--ground-selected` — `--sidebar-primary` at 13% — with
  `--sidebar-primary` text, not `--sidebar-accent`; `--ground-selected` was kept, not
  removed.
- `GROUND_MUTED_SHARE` is 0.60, not 72%, and `--ground-muted` mixes in sRGB
  (`color-mix(in srgb, …)`), as every check of it computes.
- `SHAPE_PAIRS` is `--sidebar-primary` on `--sidebar` only, and a check of the selected
  row's text on its own wash was added beside the secondary-text one.
- `--sidebar-primary` and its foreground follow `--primary`'s pair by default
  (`var(--primary)`, `var(--primary-foreground)`) in light and dark, not dark's copied
  values; the contrast checks fall back to `--primary`'s pair where a palette leaves the
  sidebar's unset.

### Task 1: Ground tokens

**Files:**
- Modify: `apps/web/src/styles/tokens.css:205-215`, `apps/web/src/styles/theme.css` (dark `--sidebar-primary` pair, both dark blocks), `apps/web/src/styles/theme.test.ts:105-142`
- Test: `apps/web/src/styles/ground.test.ts` (create)

**Interfaces:**
- Produces: custom properties `--ground-hover`, `--ground-press` (mixed from `--sidebar-foreground` at 6% and 10%), `--ground-muted` (`--sidebar-foreground` mixed toward `--sidebar`; start at 72% foreground), and `--ground-selected` **removed**. Dark `--sidebar-primary` = dark `--primary`, dark `--sidebar-primary-foreground` = dark `--primary-foreground`.

- [ ] **Step 1: Write the failing tests** in `ground.test.ts`, using the colour helpers `theme.test.ts` already has (export them from a shared `styles/testColours.ts` if they are local):

```ts
it('derives the ground washes from the sidebar, never from the page', () => {
  expect(declaration('--ground-hover')).toContain('var(--sidebar-foreground)');
  expect(declaration('--ground-press')).toContain('var(--sidebar-foreground)');
  expect(tokensCss).not.toMatch(/--ground-selected/);
});
it.each(['light', 'dark'])('keeps secondary text on the ground at 4.5:1 in %s', (mode) => {
  expect(contrast(mixed('--sidebar-foreground', '--sidebar', GROUND_MUTED_SHARE, mode), colour('--sidebar', mode))).toBeGreaterThanOrEqual(4.5);
});
it('gives dark the same brand on the ground as on the page', () => {
  expect(colour('--sidebar-primary', 'dark')).toEqual(colour('--primary', 'dark'));
});
```

- [ ] **Step 2: Run** `pnpm --filter @blob/web exec vitest run src/styles/ground.test.ts` — expect FAIL.
- [ ] **Step 3: Change the tokens.** Rewrite the comment above them to say what the ground is now. In `theme.test.ts` record the dark `--sidebar-primary` pair as the third documented departure from b0, with the reason (Midnight's mention badge would turn blue).
- [ ] **Step 4: Run** `pnpm --filter @blob/web exec vitest run src/styles` — expect PASS.
- [ ] **Step 5: Commit** — `feat(web): the ground's washes and secondary text come from the sidebar's own colours`.

### Task 2: Everything on the ground draws with ground colours

**Files:**
- Modify: `apps/web/src/features/channels/Sidebar.tsx` (ROW :84-91, BADGE_TONE.mention :103-104, workspace tile :235, every `text-muted-foreground` and `text-(--blob-accent)` in the file), `apps/web/src/features/shell/TopBar.tsx` (:83, :96-145, :235-239), `apps/web/src/features/console/ConsoleNav.tsx` (:63-72, :155-202), `apps/web/src/styles/app/auth.css:11`, `apps/web/src/styles/app/calls.css:30`
- Test: `apps/web/src/styles/ground.test.ts`

**Interfaces:**
- Consumes: Task 1's properties.
- Produces: the mapping below, applied everywhere on the ground.

| Was | Becomes |
|---|---|
| `text-muted-foreground` | `text-(--ground-muted)` |
| selected row: `bg-(--ground-selected)` + `text-(--blob-accent)` | `bg-sidebar-accent` + `text-sidebar-accent-foreground` (both the plain and the `hover:` variants) |
| `bg-(--blob-accent) text-(--blob-accent-contrast)` (badge, workspace tile, top bar tile and dot) | `bg-sidebar-primary text-sidebar-primary-foreground` |
| `aria-pressed:text-primary`, ConsoleNav's `text-primary` | `text-sidebar-accent-foreground` |
| `text-(--blob-accent)` on a ground icon | `text-sidebar-primary` |

The top bar's search field is a `bg-card` surface on the ground: its text keeps page colours. `auth.css` and `calls.css` paint `--bg-sidebar` under page-coloured text: move `.auth` to `var(--bg)` and give `.call-bar` ground text through a legacy bridge token in `tokens.css` (`--text-on-ground: var(--sidebar-foreground)`), not a shadcn variable in `app/`.

- [ ] **Step 1: Write the failing test** — a source scan, so a page token cannot come back:

```ts
it.each(['features/channels/Sidebar.tsx', 'features/console/ConsoleNav.tsx'])(
  '%s draws nothing with a page colour', (file) => {
    const source = read(file);
    expect(source).not.toMatch(/text-muted-foreground|--blob-accent|--ground-selected|text-primary\b/);
  });
it('the top bar borrows a page colour only inside its search field', () => {
  expect(matches(read('features/shell/TopBar.tsx'), /text-muted-foreground|--blob-accent|text-primary\b/g)).toHaveLength(1);
});
```

- [ ] **Step 2: Run it** — expect FAIL.
- [ ] **Step 3: Apply the mapping.** Update the comments that describe the old washes.
- [ ] **Step 4: Run** `pnpm --filter @blob/web exec vitest run` — expect PASS; fix class-name assertions in `Sidebar`, `TopBar` and `ConsoleNav` tests that named the old classes.
- [ ] **Step 5: Compare all twelve presets, before and after.** `pnpm dev`, `pnpm seed`; for each preset, light or dark by its mode, screenshot the chat (a selected channel, a hovered row, a mention badge, an unread row) and `/admin` on `main` and on the branch. Put the pairs in the PR description. **Any preset whose selected row, badge or secondary text visibly changes is listed for the owner and the PR is not merged until they answer.**
- [ ] **Step 6: Commit** — `feat(web): rows, badges and icons on the ground wear the sidebar's colours`.

### Task 3: The readable pairs follow

**Files:**
- Modify: `apps/api/tests/test_themes.py:76-92`, `apps/web/src/lib/themeContrast.ts:15-60`, `apps/web/src/lib/themeContrast.test.ts`, `apps/web/src/styles/theme.test.ts:195-228`

**Interfaces:**
- Produces: `READABLE_PAIRS` (4.5) without `("--muted-foreground", "--sidebar")` and `("--destructive", "--sidebar")`, plus `("--sidebar-primary-foreground", "--sidebar-primary")`; a new `GROUND_MUTED_SHARE = 0.72` and a test that the mix of `--sidebar-foreground` at that share over `--sidebar` is ≥ 4.5; `SHAPE_PAIRS` (3.0): `("--sidebar-primary", "--sidebar")`, `("--sidebar-primary", "--sidebar-accent")`. The same three lists in `themeContrast.ts`, with messages a person can act on.

- [ ] **Step 1:** `grep -rn "destructive\|danger" apps/web/src/features/channels apps/web/src/features/shell apps/web/src/features/console/ConsoleNav.tsx` — anything red still drawn on the ground keeps its pair; record what you found in the commit message.
- [ ] **Step 2: Change the lists and add** `test_every_preset_reads_on_its_ground` (parametrised over `PRESETS`, asserting the mix and `SHAPE_PAIRS`).
- [ ] **Step 3: Run** `(cd apps/api && uv run pytest tests/test_themes.py -q)` and `pnpm --filter @blob/web exec vitest run src/lib/themeContrast.test.ts src/styles` — expect PASS for all twelve presets. A preset that fails is reported to the owner, not edited.
- [ ] **Step 4: Run the part's gates. Commit** — `test: the pairs a theme must pass are the ones the ground draws`. Open PR 1.

---

# Part 2 — The two templates (PR 2)

**Before Task 4.** Part 1 left three debts that a template with a dark sidebar beside a
white page would show, and Part 2 clears them first:

- Ghost buttons on the ground (`components/ui/button.tsx:15-16`) hover and open with
  `bg-muted text-foreground` and focus with `ring-ring` — the page's colours, which
  `styles/ground.test.ts` cannot see because they arrive through the variant.
- The `--blob-accent-wash*` bridges point at `--sidebar-accent` (`styles/tokens.css:75-77`)
  and are read on page surfaces by about thirty legacy rules; a template with a dark
  `--sidebar-accent` would turn those washes dark under page text.
- Task 4's "`B0_HEX[mode]` gains `'--sidebar-accent'` so a tile can show the selected row"
  should read `--sidebar-primary`: the selected row is drawn from it, not from
  `--sidebar-accent`.

### Task 4: Blob classic, light and dark

**Files:**
- Modify: `apps/api/src/blob_api/services/themes.py` (`PRESETS`, `ensure_presets` :412-444), `apps/web/src/features/settings/PreferencesCard.tsx` (`PaletteTile` :275-310), `apps/web/src/lib/theme.ts` (`B0_HEX`)
- Test: `apps/api/tests/test_themes.py`, `apps/web/src/features/settings/PreferencesCard.palettes.test.tsx`

**Interfaces:**
- Produces: presets with slugs `blob-classic` (light) and `blob-classic-dark` (dark), names "Blob classic" and "Blob classic dark", starting values from the spec's table. `B0_HEX[mode]` gains `'--sidebar-accent'` so a tile can show the selected row.

- [ ] **Step 1: Write the failing tests.**

```python
async def test_the_classic_templates_reach_a_workspace_that_already_has_presets(team: dict) -> None:
    themes = (await team["member"].get("/api/themes")).json()["themes"]
    assert {"blob-classic", "blob-classic-dark"} <= {t["slug"] for t in themes if t["isPreset"]}

async def test_an_admins_theme_at_a_template_slug_is_kept_and_bootstrap_stops_writing(...) -> None:
    # delete the preset row, save an admin theme named "Blob classic", bootstrap twice;
    # assert the admin's tokens survive and ensure_presets issues no INSERT on the second call
```

and in the web test: a tile for a theme whose `--sidebar` is `#14342A` paints that colour in its sidebar strip and `--sidebar-accent` in its selected bar.

- [ ] **Step 2: Run** — expect FAIL.
- [ ] **Step 3: Add the presets; tune values until** `test_every_preset_is_readable`, `…reads_on_its_own_red` and `…reads_on_its_ground` pass. Change `ensure_presets`'s guard to compare by slug — `SELECT count(*) FROM themes WHERE workspace_id = :ws AND slug = ANY(:slugs)` against `len(PRESETS)` — so an admin's row at a template slug counts as present.
- [ ] **Step 4: Run** the API theme tests and the web settings tests — expect PASS.
- [ ] **Step 5: Look at it.** Choose each template in the dev server; screenshot the chat, a thread, `/settings`, `/admin`, and a phone width. Axe: run `E2E_BASE_URL=… pnpm --filter @blob/e2e e2e` once with `themeLight: 'blob-classic'` set for the signed-in person (a temporary local change, not committed).
- [ ] **Step 6: Gates. Commit** — `feat: Blob classic — a dark sidebar beside a white page, as a template`. Open PR 2.

---

# Part 3 — Personal themes (PR 3)

### Task 5: The server can judge a palette

**Files:**
- Create: `apps/api/src/blob_api/lib/contrast.py`
- Modify: `apps/api/src/blob_api/services/themes.py`, `apps/api/tests/test_themes.py` (import from the new module instead of defining locally)
- Test: `apps/api/tests/test_contrast.py`

**Interfaces:**
- Produces, in `lib/contrast.py`: `contrast(text: str, ground: str) -> float`, `mix(colour: str, ground: str, share: float) -> str` (the tests' `_contrast` and `_mix`, moved; 6-digit hex only, `ValueError` otherwise).
- Produces, in `services/themes.py`: `B0_HEX: dict[Mode, dict[str, str]]` (the tests' `B0_LIGHT_HEX`/`B0_DARK_HEX`, moved), `READABLE_PAIRS`, `SHAPE_PAIRS`, `GROUND_MUTED_SHARE`, and
  `unreadable_pairs(mode: Mode, tokens: dict[str, str]) -> list[str]` — the pairs, as `"--foreground on --background"`, that fall short for `{**B0_HEX[mode], **tokens}`.

- [ ] **Step 1: Failing tests** in `test_contrast.py`: `contrast("#000000", "#ffffff") == 21`; `unreadable_pairs("light", {}) == []`; `unreadable_pairs("light", {"--foreground": "#fafafa"})` contains `"--foreground on --background"`; `unreadable_pairs("dark", {"--sidebar": "#ffffff"})` names the sidebar pair.
- [ ] **Step 2: Run** — FAIL. **Step 3: Move and implement.** **Step 4: Run** `uv run pytest tests/test_contrast.py tests/test_themes.py -q` — PASS; `uv run mypy src`.
- [ ] **Step 5: Commit** — `refactor(api): the contrast arithmetic the theme tests use becomes the service's`.

### Task 6: A theme may be one person's

**Files:**
- Create: `apps/api/src/blob_api/db/migrations/versions/0079_personal_themes.py` (run `uv run alembic heads` first; rename into sequence if generated by hash), `.torsor/architecture/decisions/0044-a-theme-is-the-workspaces-or-one-persons.md`
- Modify: `apps/api/src/blob_api/db/models.py` (`Theme` :1794), `services/themes.py`, `routers/themes.py`, the bootstrap's call to `list_themes`, `packages/shared/src/types.ts:375`, `packages/shared/openapi.json` (`pnpm openapi`), `CLAUDE.md` (one sentence in the design-layer contract bullet)
- Test: `apps/api/tests/test_personal_themes.py`

**Interfaces:**
- Schema: `themes.owner_user_id UUID NULL REFERENCES users(id) ON DELETE CASCADE`; index `themes_owner (workspace_id, owner_user_id)`.
- `Theme` gains `is_mine: bool` (`isMine` on the wire; `false` for every workspace theme).
- `list_themes(session, workspace_id: str, user_id: str) -> list[Theme]` — rows where `owner_user_id IS NULL OR owner_user_id = :me`, workspace rows first.
- `save_personal_theme(session, workspace_id: str, user_id: str, *, theme_id: str | None, name: str, mode: Mode, tokens: dict[str, Any]) -> Theme`
- `delete_personal_theme(session, workspace_id: str, user_id: str, theme_id: str) -> None`
- `PERSONAL_THEME_LIMIT = 20`
- Routes: `PUT /api/themes/mine` (body `{id?, name, mode, tokens}` → `{theme}`), `DELETE /api/themes/mine/{theme_id}` → `{ok}`; `Depends(current_user)`, guests allowed. `save_theme` and `delete_theme` (admin) add `AND owner_user_id IS NULL`.

Rules the tests pin: slug is `"my-" + new_id().replace("-", "")[-12:]`, never from the name; name 1–40 characters after trimming, unique among the caller's themes (case-insensitive) → `conflict`; values must match `^#[0-9a-fA-F]{6}$` → `invalid_token`; `unreadable_pairs` non-empty → `bad_request("That theme is hard to read: <pair>.", "invalid_token")`; the limit → `bad_request("You can keep twenty themes. Delete one to add another.", "invalid_input")`; not audited; no realtime event.

- [ ] **Step 1: Failing tests**, one per rule, named: `test_a_member_and_a_guest_can_each_keep_a_theme`, `test_nobody_else_sees_mine_not_even_an_admin`, `test_my_theme_rides_on_my_bootstrap_only`, `test_the_admin_routes_answer_404_for_a_personal_theme`, `test_the_personal_routes_answer_404_for_a_workspace_theme_and_for_somebody_elses`, `test_the_twenty_first_is_refused`, `test_only_six_digit_hex_is_stored`, `test_an_unreadable_palette_is_refused_and_names_the_pair`, `test_two_of_mine_cannot_share_a_name_but_two_people_can`, `test_choosing_mine_is_an_ordinary_preference` (set `themeLight` to its slug, read it back), `test_a_deactivated_persons_themes_are_still_there_when_they_return`.
- [ ] **Step 2: Run** `uv run pytest tests/test_personal_themes.py -q` — FAIL.
- [ ] **Step 3: Migration and model**, then `uv run alembic upgrade head && uv run alembic check` — quiet.
- [ ] **Step 4: Service and routes.** **Step 5: Run** the file, then `uv run pytest -q -n 4` — PASS. `pnpm openapi`; `tests/test_guests.py` still passes.
- [ ] **Step 6: Write ADR 0044** (context: admins only until now; decision: `owner_user_id`, as `plugins` does; consequences: no admin view, hex only, the server check) and the CLAUDE.md sentence.
- [ ] **Step 7: Commit** — `feat(api): a theme may be one person's — theirs alone, hex only, refused when it cannot be read`.

### Task 7: Six colours become a palette

**Files:**
- Create: `apps/web/src/features/settings/themeRecipe.ts`
- Test: `apps/web/src/features/settings/themeRecipe.test.ts`

**Interfaces:**
```ts
export interface SixColours { sidebar: string; sidebarText: string; selected: string; brand: string; page: string; text: string }
export type SixField = keyof SixColours;
/** The six a theme shows, read from its tokens over b0 for its mode. */
export function sixFrom(mode: 'light' | 'dark', tokens: Record<string, string>): SixColours;
/** A full palette as 6-digit hex: the six expanded per the spec's table, every other token copied from `source`. */
export function paletteFrom(mode: 'light' | 'dark', six: SixColours, source: Record<string, string>): Record<string, string>;
/** What stops a save: the field to change and a sentence for the person. Empty when it reads. */
export function recipeIssues(mode: 'light' | 'dark', palette: Record<string, string>): { field: SixField; message: string }[];
```
`recipeIssues` wraps `themeContrastIssues` and maps each pair to the one of the six a person can change (a copied `--destructive` failing on the page → `page`).

- [ ] **Step 1: Failing tests:** for every preset in a fixture copied from the API's `PRESETS` slugs and tokens, `recipeIssues(mode, paletteFrom(mode, sixFrom(mode, tokens), tokens))` is `[]`; `paletteFrom` returns only 6-digit hex and only themeable names; `sixFrom(paletteFrom(six))` returns `six`; High contrast's `--border` survives; page `#ffffff` with text `#f0f0f0` yields an issue on `text`; a pale `selected` gets a black foreground and a dark one white.
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement** (mix in sRGB with `lib/color.ts`; derived steps are the builder's, the tests are the contract). **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** — `feat(web): six colours, expanded into a palette that reads`.

### Task 8: The editor

**Files:**
- Create: `apps/web/src/features/settings/ThemeEditorDialog.tsx`
- Modify: `apps/web/src/lib/api/themes.ts`, `apps/web/src/lib/store.ts` (themes list actions)
- Test: `apps/web/src/features/settings/ThemeEditorDialog.test.tsx`

**Interfaces:**
- `api.themes.saveMine(input: { id?: string; name: string; mode: 'light' | 'dark'; tokens: Record<string, string> }): Promise<{ theme: Theme }>`; `api.themes.removeMine(id: string): Promise<{ ok: true }>`.
- Store: `upsertTheme(theme: Theme): void`, `removeTheme(id: string): void`.
- `ThemeEditorDialog({ mode, source, editing, onClose, onSaved }: { mode: 'light' | 'dark'; source: Theme; editing?: Theme; onClose(): void; onSaved(theme: Theme): void })` — rendered through `DialogPresence`, imported only by the lazily loaded settings console; it and `themeRecipe.ts` must not reach a first-load chunk.

Behaviour: a Name field (default `"My ${source.name}"`); six rows in the spec's order, labels "Sidebar", "Sidebar text", "Selected channel", "Buttons and links", "Page", "Text", each `<input type="color">` with a visible `<label>` and its hex beside it; "Started from ⟨source.name⟩"; `previewTheme` on every change and the applied theme restored on Cancel, Escape and unmount; each issue's message under its field via `aria-describedby`, "Save theme" disabled while any exist; a server refusal shown in the dialog without closing it.

- [ ] **Step 1: Failing tests:** opens with the source's six; changing Sidebar calls `previewTheme` with a palette whose `--sidebar` is the new value; Cancel restores; an unreadable Text shows its message and disables Save; Save sends `paletteFrom(...)` to `saveMine` and calls `onSaved`; a 400 keeps the dialog open with the server's sentence.
- [ ] **Step 2–4:** run (FAIL), implement, run (PASS).
- [ ] **Step 5: Commit** — `feat(web): make your own theme — six colours, previewed as you choose`.

### Task 9: The picker shows templates and yours

**Files:**
- Modify: `apps/web/src/features/settings/PreferencesCard.tsx` (:100-120, `PaletteGallery` :244-272, `PaletteTile`), `apps/web/src/lib/theme.ts` (`pickThemeForMode` :66-77)
- Test: `apps/web/src/features/settings/PreferencesCard.palettes.test.tsx`, `apps/web/src/lib/theme.test.ts`

**Interfaces:**
- Consumes: `Theme.isMine`, `ThemeEditorDialog`, `upsertTheme`, `removeTheme`, `api.themes.removeMine`.
- Produces: each side's gallery in two labelled groups inside one radio group — "Templates" (`!isMine && isEnabled`) and "Your themes" (`isMine`) — a "Make your own" tile after the last of yours (source: the theme now chosen for that side), and Edit and Delete on each of yours. The card's description gains "Only you see this".

- [ ] **Step 1: Failing tests:** the two headings and their tiles; "Make your own" opens the editor with the chosen theme as source; a saved theme appears under "Your themes" and becomes the choice (`setPrefs({ themeLight: theme.slug })`); Delete asks first, calls `removeMine`, and when the deleted theme was chosen sets the side back to `paper` or `midnight`; and in `theme.test.ts`, a preference naming a slug that is no longer in the list picks the default preset of that mode (`paper`/`midnight`) before any other.
- [ ] **Step 2–4:** run (FAIL), implement, run (PASS). Arrow keys still move through every tile as one group.
- [ ] **Step 5: Whole-part check:** `pnpm check`; `uv run alembic check`; `torsor guard --strict --severity error`; `pnpm build && node scripts/bundle-budget.mjs` (first load not above PR 2's figure by more than the picker's own markup); commit `cn-tables.ts` if rewritten. In the dev server, as a member and as a guest: make a theme, reload, sign in in a second browser and see it, delete it there, reload the first.
- [ ] **Step 6: Commit** — `feat(web): Templates and Your themes in Preferences`. Open PR 3; add the feature to the README's list and `pnpm stamp` only if this is a release commit.
