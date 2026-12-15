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
    // Secondary text has a themeable name of its own, so a theme may set it; left alone it
    // is mixed from the sidebar's text.
    expect(declaration('--ground-muted')).toBe('var(--sidebar-muted-foreground)');
    const muted = declaration('--sidebar-muted-foreground');
    expect(muted).toContain('var(--sidebar-foreground)');
    expect(muted).toContain('var(--sidebar)');
    expect(muted).toContain(`${Math.round(GROUND_MUTED_SHARE * 100)}%`);
    // An opaque mix's colour depends on the space it is mixed in, and every check of
    // secondary text on the ground computes in sRGB.
    expect(muted).toContain('in srgb');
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
    // `--sidebar-muted-foreground` mixes in sRGB, as `mix` does, so this is the colour the
    // browser draws.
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

/*
 * The scan below reads the class strings written in the files it lists, and nothing else.
 * It cannot see a colour that arrives through a component's variants: shadcn's
 * `Button variant="ghost"` hovers and opens with `bg-muted text-foreground` and focuses
 * with `ring-ring`, all the page's, and the ground's ghost buttons (the top bar's, the
 * console nav's Back) wear them. That is a known gap, left for the next release, because
 * giving those buttons the ground's wash changes hover for every preset.
 */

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
      'text-popover-foreground',
      'text-primary',
      'text-primary-foreground',
      'bg-primary',
      'bg-primary-foreground',
      'bg-muted',
      'bg-accent',
      'bg-secondary',
      'bg-background',
      'bg-card',
      'bg-popover',
      'bg-input',
      'border-ring',
      'border-border',
      'border-input',
      'border-primary',
      'ring-ring',
      'outline-ring',
      'text-destructive',
      'bg-destructive',
    ].map((name) => `(?<![\\w-])${name}(?![\\w-])`),
    // Arbitrary values: `text-(--muted-foreground)`, `bg-[var(--primary)]`.
    ...['--muted-foreground', '--primary', '--foreground'].flatMap((name) => [
      `var\\(${name}\\)`,
      `\\(${name}\\)`,
    ]),
    '--blob-accent',
    '--text\\)',
    '--bg\\)',
  ].join('|'),
  'g',
);

interface Allowance {
  /**
   * What ties the allowance to one element: a class in the same quoted string as the colour
   * (`quoted`), or the JSX element whose attributes hold that string (`element`) — for a
   * surface whose class lives in shadcn's component rather than in this file's string.
   */
  pin: { quoted: string } | { element: string };
  colour: string;
  reason: string;
}

/**
 * The only places a page colour may stand on the ground: an element on a page surface of its
 * own. Each is pinned (`Allowance.pin`), and the test after the scan holds each to exactly
 * one use, so an allowance cannot be satisfied by any other element.
 */
const ALLOWANCES: Record<string, Allowance[]> = {
  'features/shell/TopBar.tsx': [
    {
      pin: { quoted: 'bg-card' },
      colour: 'bg-card',
      reason: 'the search field is a page surface on the ground, like a card',
    },
    {
      pin: { quoted: 'bg-card' },
      colour: 'text-muted-foreground',
      reason: 'the search field is a bg-card surface on the ground, so its text keeps page colours',
    },
  ],
  'features/console/ConsoleNav.tsx': [
    {
      // The field's surface is `bg-background`, set inside shadcn's `SidebarInput`
      // (components/ui/sidebar.tsx), so no string here holds it: the pin is the element.
      pin: { element: 'SidebarInput' },
      colour: 'text-foreground',
      reason: '"Find a setting" is a page surface on the ground, so what is typed is page text',
    },
    {
      // Drawn inside that field, over its `bg-background`; the only SearchIcon in the file.
      pin: { element: 'SearchIcon' },
      colour: 'text-muted-foreground',
      reason: 'the search icon sits inside the page-surface field, so it keeps page colours',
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

/**
 * The JSX element whose opening tag `index` is in: the nearest `<Name` before it. Good
 * enough for a className, which is an attribute of the tag it follows; an attribute holding
 * JSX of its own (`render={<h2 />}`) would answer for that inner element instead.
 */
function elementAround(source: string, index: number): string | undefined {
  const before = source.slice(0, index);
  return [...before.matchAll(/<([A-Za-z][\w.]*)/g)].at(-1)?.[1];
}

function pinned(source: string, index: number, pin: Allowance['pin']): boolean {
  return 'quoted' in pin
    ? quotedAround(source, index).includes(pin.quoted)
    : elementAround(source, index) === pin.element;
}

/** The page colours a file draws with that no allowance covers, as `name@line`. */
function pageColours(file: string): string[] {
  const source = read(file);
  const allowances = ALLOWANCES[file] ?? [];
  const found: string[] = [];
  for (const match of source.matchAll(PAGE_COLOURS)) {
    const allowed = allowances.some(
      (allowance) =>
        match[0] === allowance.colour && pinned(source, match.index, allowance.pin),
    );
    if (!allowed) found.push(`${match[0]}@${source.slice(0, match.index).split('\n').length}`);
  }
  return found;
}

describe("the ground's components", () => {
  it('knows a page colour in every form it is written', () => {
    const caught = (classes: string) => [...classes.matchAll(PAGE_COLOURS)].map(([name]) => name);
    expect(
      caught(
        'bg-card bg-popover text-popover-foreground focus-visible:ring-ring/50 outline-ring/50 ' +
          'dark:bg-input/30 border-primary',
      ),
    ).toHaveLength(7);
    expect(
      caught('text-(--muted-foreground) bg-(--primary) text-[var(--foreground)]'),
    ).toHaveLength(3);
    // The sidebar's own names, and the ground's, are what the ground is drawn with.
    expect(
      caught(
        'text-sidebar-foreground bg-sidebar-primary ring-sidebar-ring text-(--ground-muted) ' +
          'bg-[var(--sidebar-primary)] text-(--sidebar-foreground) border-sidebar-border',
      ),
    ).toEqual([]);
  });

  it.each(GROUND_FILES)('%s draws nothing with a page colour', (file) => {
    expect(pageColours(file)).toEqual([]);
  });

  it.each(Object.entries(ALLOWANCES))(
    '%s uses each of its allowances, once',
    (file, allowances) => {
      const source = read(file);
      for (const { pin, colour } of allowances) {
        const used = [
          ...source.matchAll(new RegExp(`(?<![\\w-])${colour}(?![\\w-])`, 'g')),
        ].filter((match) => pinned(source, match.index, pin));
        expect(used, `${colour} pinned to ${JSON.stringify(pin)}`).toHaveLength(1);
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
