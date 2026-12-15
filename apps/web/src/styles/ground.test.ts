/**
 * The ground — the channel list, the top bar and the console nav — draws with the
 * sidebar's own colours. Read as text, like theme.test.ts, because happy-dom resolves no
 * `var()`.
 */

import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { contrastRatio, parseColor, type Rgb } from '../lib/color.ts';
import { GROUND_MUTED_SHARE, mix, palettes, STYLES } from './testColours.ts';

const tokensCss = readFileSync(join(STYLES, 'tokens.css'), 'utf8');
const tokensCode = tokensCss.replace(/\/\*[\s\S]*?\*\//g, '');

/** What `tokens.css` declares for a custom property, whitespace collapsed. */
function declaration(name: string): string {
  const found = new RegExp(`${name}\\s*:\\s*([^;]+);`).exec(tokensCode);
  expect(found, `${name} is declared in tokens.css`).not.toBeNull();
  return found![1]!.replace(/\s+/g, ' ').trim();
}

type Mode = 'light' | 'dark';

function colour(name: string, mode: Mode): Rgb {
  const { light, darkByOs } = palettes('theme.css');
  const value = (mode === 'light' ? light : darkByOs).declarations.get(name) ?? '';
  const parsed = parseColor(value);
  expect(parsed, `${mode} ${name} parses`).not.toBeNull();
  return parsed!;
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
    // The selected row's wash is the sidebar's brand over the ground, as it was the page's
    // brand before.
    const selected = declaration('--ground-selected');
    expect(selected).toContain('var(--sidebar-primary)');
    expect(selected).toContain('13%');
    expect(selected).not.toContain('--blob-accent');
    expect(selected).not.toMatch(/var\(--primary\)/);
    expect(selected).not.toContain('--text');
  });

  it.each<Mode>(['light', 'dark'])('keeps secondary text on the ground at 4.5:1 in %s', (mode) => {
    // The test mixes in sRGB while the CSS mixes in oklab; the share's margin over 4.5:1
    // (4.6 across every preset) covers the difference.
    const text = mix(
      colour('--sidebar-foreground', mode),
      colour('--sidebar', mode),
      GROUND_MUTED_SHARE,
    );
    expect(contrastRatio(text, colour('--sidebar', mode))).toBeGreaterThanOrEqual(4.5);
  });

  it('gives dark the same brand on the ground as on the page', () => {
    const { darkByOs, darkByChoice } = palettes('theme.css');
    for (const palette of [darkByOs, darkByChoice]) {
      expect(palette.declarations.get('--sidebar-primary')).toBe(
        palette.declarations.get('--primary'),
      );
      expect(palette.declarations.get('--sidebar-primary-foreground')).toBe(
        palette.declarations.get('--primary-foreground'),
      );
    }
  });
});

const SRC = join(STYLES, '..');
const read = (file: string) => readFileSync(join(SRC, file), 'utf8');
const matches = (source: string, pattern: RegExp) => source.match(pattern) ?? [];

describe('the ground\'s components', () => {
  it.each(['features/channels/Sidebar.tsx', 'features/console/ConsoleNav.tsx'])(
    '%s draws nothing with a page colour',
    (file) => {
      expect(read(file)).not.toMatch(
        /text-muted-foreground|--blob-accent|text-primary\b|bg-primary\b/,
      );
    },
  );

  it('the top bar borrows a page colour only inside its search field', () => {
    // The one allowance: the search field is a `bg-card` surface standing on the ground,
    // so its text keeps page colours.
    expect(
      matches(read('features/shell/TopBar.tsx'), /text-muted-foreground|--blob-accent|text-primary\b/g),
    ).toHaveLength(1);
  });
});
