/**
 * Blob's custom properties and Tailwind's (and shadcn's) share one namespace.
 *
 * A shared name breaks one side or the other, silently, and which side depends on the
 * layer. Tailwind's own variables live in its `theme` layer, which the `legacy` layer
 * Blob's tokens are declared in outranks, so a Blob `--text-xs: 11px` would replace
 * Tailwind's `--text-xs` for every utility that reads it. shadcn's variables
 * (`theme.css`) are unlayered, which outranks `legacy`, so a Blob `--accent` or
 * `--radius` would be replaced by shadcn's — and every legacy rule that read Blob's would
 * quietly get shadcn's value instead. The collision is invisible at review time: both
 * sides are legitimate CSS. A name Blob owns that Tailwind or shadcn also owns therefore
 * carries a `--blob-` prefix, and this test is what stops the next token from drifting
 * back.
 *
 * Reading is guarded too. The legacy CSS reaches shadcn's palette only through the
 * bridge in `tokens.css` (`--bg: var(--background)` …), so a `var(--accent)` under
 * `styles/app/` is either a leftover of Blob's old accent — which now paints shadcn's
 * hover grey — or a conversion that skipped the bridge.
 */

import { readFileSync, readdirSync } from 'node:fs';
import { join, relative, resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

const WEB = new URL('../..', import.meta.url).pathname;
const STYLES = join(WEB, 'src/styles');

/** Every `--name:` a stylesheet declares. Comments go first: Blob's prose names tokens. */
function declared(css: string): Set<string> {
  const code = css.replace(/\/\*[\s\S]*?\*\//g, '');
  const names = new Set<string>();
  for (const match of code.matchAll(/(?:^|[;{\s])(--[A-Za-z0-9_-]+)\s*:/g)) {
    names.add(match[1]!);
  }
  return names;
}

/** `app.css` and everything under `styles/app/`: the CSS that predates Tailwind. */
function legacyFiles(): string[] {
  return [
    join(STYLES, 'app.css'),
    ...readdirSync(join(STYLES, 'app'), { recursive: true, encoding: 'utf8' })
      .filter((file) => file.endsWith('.css'))
      .map((file) => join(STYLES, 'app', file)),
  ];
}

function blobTokens(): Set<string> {
  const names = new Set<string>();
  for (const file of [join(STYLES, 'tokens.css'), ...legacyFiles()]) {
    for (const name of declared(readFileSync(file, 'utf8'))) names.add(name);
  }
  return names;
}

/** Every `var(--name)` a stylesheet reads. Comments go first, as above. */
function read(css: string): string[] {
  const code = css.replace(/\/\*[\s\S]*?\*\//g, '');
  return [...code.matchAll(/var\(\s*(--[A-Za-z0-9_-]+)/g)].map((match) => match[1]!);
}

/**
 * The variables shadcn's components read, from its `new-york` theme and its sidebar
 * block. Tailwind's own come out of the installed package so a new release cannot add a
 * name this list does not know about.
 */
const SHADCN = [
  '--background',
  '--foreground',
  '--card',
  '--card-foreground',
  '--popover',
  '--popover-foreground',
  '--primary',
  '--primary-foreground',
  '--secondary',
  '--secondary-foreground',
  '--muted',
  '--muted-foreground',
  '--accent',
  '--accent-foreground',
  '--destructive',
  '--border',
  '--input',
  '--ring',
  '--chart-1',
  '--chart-2',
  '--chart-3',
  '--chart-4',
  '--chart-5',
  '--radius',
  '--sidebar',
  '--sidebar-foreground',
  '--sidebar-primary',
  '--sidebar-primary-foreground',
  '--sidebar-accent',
  '--sidebar-accent-foreground',
  '--sidebar-border',
  '--sidebar-ring',
  '--sidebar-width',
  '--sidebar-width-icon',
  '--sidebar-width-mobile',
];

/** Tailwind's names and shadcn's: the ones Blob may not declare, nor read outside the bridge. */
function reservedNames(): Set<string> {
  const tailwind = declared(
    readFileSync(join(WEB, 'node_modules/tailwindcss/theme.css'), 'utf8'),
  );
  // Guard the guard: an empty theme would make every intersection trivially empty.
  expect(tailwind.size).toBeGreaterThan(300);
  expect(tailwind.has('--text-xs')).toBe(true);
  return new Set([...tailwind, ...SHADCN]);
}

describe('Blob design tokens', () => {
  it('declares no token that Tailwind or shadcn also declares', () => {
    const reserved = reservedNames();
    const collisions = [...blobTokens()].filter((name) => reserved.has(name)).sort();

    expect(collisions).toEqual([]);
  });

  it('reads Tailwind and shadcn variables only through the bridge in tokens.css', () => {
    const reserved = reservedNames();
    // tokens.css is not in this list on purpose: reading shadcn's names is what the
    // bridge is for, and it declares none of them (the test above).
    const files = legacyFiles();
    expect(files.length).toBeGreaterThan(50);

    const reads = files.flatMap((file) =>
      read(readFileSync(file, 'utf8'))
        .filter((name) => reserved.has(name))
        .map((name) => `${relative(STYLES, file)} reads ${name}`),
    );

    expect(reads).toEqual([]);
  });
});

/**
 * The stylesheet's shape is a promise too. Tailwind's `source(none)` and its `@source`
 * list decide which files its utilities are generated from, and the `legacy` layer is
 * what keeps Blob's own CSS ranked above preflight and below a converted component's
 * utilities. Both fail quietly: a stray scan root only makes the sheet bigger, and a
 * legacy import with no layer only changes who wins a tie.
 */
describe('styles/index.css', () => {
  /**
   * Comments go first: the file's own prose names `@source` and `@layer`. A quoted string
   * is kept whole, since a glob such as `**\/*.test.ts` has a `/*` and a `*\/` in it and is
   * not a comment.
   */
  const indexCss = () =>
    readFileSync(join(STYLES, 'index.css'), 'utf8').replace(
      /"[^"\n]*"|\/\*[\s\S]*?\*\//g,
      (match) => (match.startsWith('"') ? match : ''),
    );

  /**
   * Directories and files Tailwind may scan, relative to `src/`. A phase that converts a
   * path adds it here in the same commit as its `@source` — the point of the list is that
   * adding one is deliberate. The files in `components/` that phases 2 and 5 wrote or
   * converted are named one at a time, not `components/`, which still holds legacy markup.
   * `Icon.tsx` is not here: it draws Lucide's glyphs and carries no utility.
   * The consoles came in the same way, a file at a time, until `features/admin` was converted
   * whole — every section, the workspace console and the pages the server's console draws —
   * and is one entry; its tests are excluded in `index.css` with `@source not`, since their
   * strings (`'table'`, `'hidden'`) are not classes. `features/console` and
   * `features/server` followed when phase 3 closed, the same way. `features/settings/` still
   * goes one file at a time: `WhatsNewView` is a pane in the chat, not a console page, and
   * keeps its legacy markup until phase 6.
   */
  const CONVERTED = [
    'components/ui',
    'components/overlays',
    'components/PersonCard.tsx',
    'components/EmojiPicker.tsx',
    'components/EmojiPopover.tsx',
    'components/Toasts.tsx',
    'components/Confirmation.tsx',
    'components/Avatar.tsx',
    'components/EmptyState.tsx',
    'components/ListSkeleton.tsx',
    'features/channels/Sidebar.tsx',
    'features/channels/ChannelMenu.tsx',
    'features/channels/SectionMenu.tsx',
    'features/messages/MessageMenuPanel.tsx',
    'features/messages/SchedulePanel.tsx',
    'features/shell/TopBar.tsx',
    'features/shell/AccountMenu.tsx',
    'features/shell/WorkspaceMenu.tsx',
    'features/shell/WorkspaceSwitcher.tsx',
    'features/palette',
    'features/console',
    'features/admin',
    'features/settings/SettingsConsole.tsx',
    'features/settings/YouSection.tsx',
    'features/settings/ProfileCard.tsx',
    'features/settings/PreferencesCard.tsx',
    'features/settings/NotificationsCard.tsx',
    'features/settings/AccountCard.tsx',
    'features/settings/SecuritySection.tsx',
    'features/settings/AssistantsSection.tsx',
    'features/settings/MyAgentsSection.tsx',
    'features/server',
  ];

  it('scans only converted paths', () => {
    const css = indexCss();
    expect(css).toMatch(/@import\s+"tailwindcss"\s+source\(none\)/);

    const sources = [...css.matchAll(/@source\s+(?:not\s+)?"([^"]+)"/g)].map((m) => m[1]!);
    expect(sources.length).toBeGreaterThan(0);
    for (const source of sources) {
      const fromSrc = relative(join(WEB, 'src'), resolve(STYLES, source));
      expect(CONVERTED.some((dir) => fromSrc === dir || fromSrc.startsWith(`${dir}/`))).toBe(true);
    }
  });

  it('puts the legacy stylesheets in their own layer, ranked between preflight and utilities', () => {
    const css = indexCss();
    const order = css.match(/^@layer\s+([^;{]+);/m);
    expect(order?.[1]?.split(',').map((name) => name.trim())).toEqual([
      'theme',
      'base',
      'legacy',
      'components',
      'utilities',
    ]);
    // The statement has to precede every import, or the order it declares is not the one
    // the browser sees.
    expect(css.indexOf('@layer')).toBeLessThan(css.indexOf('@import'));

    expect(css).toMatch(/@import\s+"\.\/tokens\.css"\s+layer\(legacy\)/);
    expect(css).toMatch(/@import\s+"\.\/app\.css"\s+layer\(legacy\)/);
  });
});

/**
 * A `var(--x)` nothing defines is not an error: the whole declaration is dropped, or the
 * property quietly inherits. Five of them had been sitting in `styles/app/` — a tab strip
 * with no line under it, a hover that did nothing — and reading the CSS does not show it,
 * because the rule looks finished.
 */
describe('every variable the legacy CSS reads', () => {
  /** Set by a component: in its `style`, or by a `[--name:value]` utility. */
  const SET_IN_SCRIPT = /(?:['"]|\[)(--[A-Za-z0-9_-]+)(?:['"]|:)/g;

  it('is defined somewhere', () => {
    const defined = new Set<string>();
    const everyFile = readdirSync(join(WEB, 'src'), { recursive: true, encoding: 'utf8' });
    for (const file of everyFile) {
      const path = join(WEB, 'src', file);
      if (file.endsWith('.css')) for (const name of declared(readFileSync(path, 'utf8'))) defined.add(name);
      if (file.endsWith('.tsx') && !file.includes('.test.')) {
        for (const match of readFileSync(path, 'utf8').matchAll(SET_IN_SCRIPT)) defined.add(match[1]!);
      }
    }

    const missing = legacyFiles().flatMap((file) =>
      read(readFileSync(file, 'utf8'))
        .filter((name) => !defined.has(name))
        .map((name) => `${relative(STYLES, file)}: ${name}`),
    );
    expect(missing).toEqual([]);
  });
});
