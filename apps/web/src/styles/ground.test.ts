/**
 * The ground — the channel list, the top bar and the console nav — draws with the
 * sidebar's own colours. Read as text, like theme.test.ts, because happy-dom resolves no
 * `var()`.
 */

import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { contrastRatio, type Rgb } from '../lib/color.ts';
import { colourOf, GROUND_MUTED_SHARE, mix, palettes, resolve, STYLES } from './testColours.ts';

const tokensCss = readFileSync(join(STYLES, 'tokens.css'), 'utf8');
const tokensCode = tokensCss.replace(/\/\*[\s\S]*?\*\//g, '');

/** What `tokens.css` declares for a custom property, whitespace collapsed. */
function declaration(name: string): string {
  const found = new RegExp(`${name}\\s*:\\s*([^;]+);`).exec(tokensCode);
  expect(found, `${name} is declared in tokens.css`).not.toBeNull();
  return found![1]!.replace(/\s+/g, ' ').trim();
}

type Mode = 'light' | 'dark';

/** The colour theme.css gives `name` in `mode`, through one `var()`. */
function colour(name: string, mode: Mode): Rgb {
  const { light, darkByOs } = palettes('theme.css');
  return colourOf(mode === 'light' ? light : darkByOs, name, `${mode} ${name}`);
}

describe('styles/tokens.css — the ground', () => {
  it('derives the ground washes from the sidebar, never from the page', () => {
    expect(declaration('--ground-hover')).toContain('var(--sidebar-foreground)');
    expect(declaration('--ground-press')).toContain('var(--sidebar-foreground)');
    expect(declaration('--ground-hover')).toContain('6%');
    expect(declaration('--ground-press')).toContain('10%');
    expect(declaration('--ground-muted')).toContain('var(--sidebar-foreground)');
    expect(declaration('--ground-muted')).toContain('var(--sidebar)');
    expect(declaration('--ground-muted')).toContain(`${Math.round(GROUND_MUTED_SHARE * 100)}%`);
    // An opaque mix's colour depends on the space it is mixed in, and every check of
    // secondary text on the ground computes in sRGB.
    expect(declaration('--ground-muted')).toContain('in srgb');
    // The selected row's wash is the sidebar's brand over the ground, as it was the page's
    // brand before.
    const selected = declaration('--ground-selected');
    expect(selected).toContain('var(--sidebar-primary)');
    expect(selected).toContain('13%');
    expect(selected).not.toContain('--blob-accent');
    expect(selected).not.toMatch(/var\(--primary\)/);
    expect(selected).not.toContain('--text');
  });

  it('gives legacy CSS the ground’s colours through bridges of its own', () => {
    // `styles/app/` may not read shadcn's names (tokenNames.test.ts), so a legacy rule on
    // the ground — the call bar — reads these instead of `--text`, `--text-4`,
    // `--blob-accent` and `--hairline`, which are the page's.
    expect(declaration('--text-on-ground')).toBe('var(--sidebar-foreground)');
    expect(declaration('--muted-on-ground')).toBe('var(--ground-muted)');
    expect(declaration('--brand-on-ground')).toBe('var(--sidebar-primary)');
    expect(declaration('--hairline-on-ground')).toBe('var(--sidebar-border)');
  });

  it.each<Mode>(['light', 'dark'])('keeps secondary text on the ground at 4.5:1 in %s', (mode) => {
    // `--ground-muted` mixes in sRGB, as `mix` does, so this is the colour the browser draws.
    const text = mix(
      colour('--sidebar-foreground', mode),
      colour('--sidebar', mode),
      GROUND_MUTED_SHARE,
    );
    expect(contrastRatio(text, colour('--sidebar', mode))).toBeGreaterThanOrEqual(4.5);
  });

  it('gives the ground the same brand as the page, light and dark', () => {
    // A `var()`, not a copy: a theme that sets only `--primary` keeps its brand on the
    // ground too, and one that sets `--sidebar-primary` itself still wins (inline style).
    const { light, darkByOs, darkByChoice } = palettes('theme.css');
    for (const [block, palette] of [
      ['light', light],
      ['dark (OS)', darkByOs],
      ['dark (chosen)', darkByChoice],
    ] as const) {
      for (const [name, page] of [
        ['--sidebar-primary', '--primary'],
        ['--sidebar-primary-foreground', '--primary-foreground'],
      ] as const) {
        expect(palette.declarations.get(name), `${block} ${name}`).toBe(`var(${page})`);
        expect(resolve(palette, name), `${block} ${name}`).toBe(palette.declarations.get(page));
      }
    }
  });
});

const SRC = join(STYLES, '..');
const read = (file: string) => readFileSync(join(SRC, file), 'utf8');

/**
 * Every file that draws on the ground (the channel list, the top bar and the console nav),
 * and so wears the sidebar's colours and `--ground-*`, never the page's. A denylist, not an
 * allow-list: these files are nearly all non-colour utilities and `sidebar-*` ones, so the
 * page's names are the short list to keep complete, and a new page colour fails by name.
 * Menus, popovers, dialogs and tooltips sit on their own surface and live in other files
 * (AccountMenu, WorkspaceMenu), which this test does not read.
 */
const GROUND_FILES = [
  'features/channels/Sidebar.tsx',
  'features/console/ConsoleNav.tsx',
  'features/shell/TopBar.tsx',
  'features/shell/WorkspaceSwitcher.tsx',
];

const PAGE_COLOURS = new RegExp(
  [
    ...[
      'text-foreground',
      'text-muted-foreground',
      'text-secondary-foreground',
      'text-accent-foreground',
      'text-card-foreground',
      'text-primary',
      'text-primary-foreground',
      'bg-primary',
      'bg-primary-foreground',
      'bg-muted',
      'bg-accent',
      'bg-secondary',
      'bg-background',
      'border-ring',
      'border-border',
      'border-input',
      'text-destructive',
      'bg-destructive',
    ].map((name) => `(?<![\\w-])${name}(?![\\w-])`),
    '--blob-accent',
    '--text\\)',
    '--bg\\)',
  ].join('|'),
  'g',
);

/**
 * The only places a page colour may stand on the ground: an element on a page surface of its
 * own. Each is pinned to the quoted string that also holds `surface`, so the allowance
 * cannot be satisfied by any other element.
 */
const ALLOWANCES: Record<string, { surface: string; colour: string; reason: string }[]> = {
  'features/shell/TopBar.tsx': [
    {
      surface: 'bg-card',
      colour: 'text-muted-foreground',
      reason: 'the search field is a bg-card surface on the ground, so its text keeps page colours',
    },
  ],
};

/** The quoted string (', " or `) around `index`, which is what a className is. */
function quotedAround(source: string, index: number): string {
  let start = index;
  while (start > 0 && !`'"\``.includes(source[start - 1]!)) start -= 1;
  const quote = source[start - 1];
  const end = source.indexOf(quote ?? '"', index);
  return source.slice(start, end === -1 ? source.length : end);
}

/** The page colours a file draws with that no allowance covers, as `name@line`. */
function pageColours(file: string): string[] {
  const source = read(file);
  const allowances = ALLOWANCES[file] ?? [];
  const found: string[] = [];
  for (const match of source.matchAll(PAGE_COLOURS)) {
    const allowed = allowances.some(
      (allowance) =>
        match[0] === allowance.colour &&
        quotedAround(source, match.index).includes(allowance.surface),
    );
    if (!allowed) found.push(`${match[0]}@${source.slice(0, match.index).split('\n').length}`);
  }
  return found;
}

describe("the ground's components", () => {
  it.each(GROUND_FILES)('%s draws nothing with a page colour', (file) => {
    expect(pageColours(file)).toEqual([]);
  });

  it.each(Object.entries(ALLOWANCES))(
    '%s uses each of its allowances, once',
    (file, allowances) => {
      for (const { surface, colour } of allowances) {
        const used = [
          ...read(file).matchAll(new RegExp(`(?<![\\w-])${colour}(?![\\w-])`, 'g')),
        ].filter((match) => quotedAround(read(file), match.index).includes(surface));
        expect(used, `${colour} beside ${surface}`).toHaveLength(1);
      }
    },
  );
});

/** The legacy bridges onto the page's colours, which a rule drawn on the ground must not read. */
const PAGE_BRIDGES =
  /var\((--(?:text(?:-[2-5]|-body|-label|-faint)?|blob-accent(?:-[\w-]+)?|hairline(?:-soft|-strong|-popover)?|surface[\w-]*|bg))\)/g;

describe('the call bar', () => {
  it('reads the ground’s colours everywhere but its controls, a surface of their own', () => {
    // The bar sits on `--bg-sidebar` at the foot of the channel list (or under the top bar
    // on a phone), so its title, count, live dot, speaking ring and border read the
    // `--*-on-ground` bridges. `.call-ctl` buttons carry their own `--surface-hover`.
    const css = read('styles/app/calls.css').replace(/\/\*[\s\S]*?\*\//g, '');
    const found: string[] = [];
    let rules = 0;
    for (const [, selector, body] of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      if (!/\.call-(?:bar|people|person)/.test(selector!) || /\.call-ctl/.test(selector!)) continue;
      rules += 1;
      for (const [, name] of body!.matchAll(PAGE_BRIDGES)) {
        found.push(`${selector!.trim()} reads ${name}`);
      }
    }
    expect(rules).toBeGreaterThan(5);
    expect(found).toEqual([]);
  });
});
