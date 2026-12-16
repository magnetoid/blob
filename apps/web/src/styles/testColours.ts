/**
 * What the style tests share: a parser just big enough for theme.css and tokens.css, the
 * three palettes a file has, and the colour arithmetic the contrast checks use.
 */

import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect } from 'vitest';
import { parseColor, type Rgb } from '../lib/color.ts';

export const STYLES = new URL('.', import.meta.url).pathname;

export interface Rule {
  /** The selector or at-rule before the brace, whitespace collapsed, quotes single. */
  prelude: string;
  declarations: Map<string, string>;
  /** Anything else that ends in `;` inside the block — `@slot`, `@apply …`. */
  statements: string[];
  children: Rule[];
}

/** `front` at `amount` over `back` — `color-mix(in srgb, front <amount>, back)`. */
export const mix = (front: Rgb, back: Rgb, amount: number): Rgb => ({
  red: front.red * amount + back.red * (1 - amount),
  green: front.green * amount + back.green * (1 - amount),
  blue: front.blue * amount + back.blue * (1 - amount),
  alpha: 1,
});

export const normalise = (text: string) => text.replace(/"/g, "'").replace(/\s+/g, ' ').trim();

/** Just enough of a CSS parser for two hand-written files: blocks, and what is in them. */
export function parse(css: string): Rule[] {
  const code = css.replace(/\/\*[\s\S]*?\*\//g, '');
  function block(start: number): { rule: Omit<Rule, 'prelude'>; end: number } {
    const rule: Omit<Rule, 'prelude'> = {
      declarations: new Map(),
      statements: [],
      children: [],
    };
    let buffer = '';
    const flush = () => {
      const text = normalise(buffer);
      buffer = '';
      if (!text) return;
      const declaration = /^(--[\w-]+)\s*:\s*([\s\S]*)$/.exec(text);
      if (declaration) rule.declarations.set(declaration[1]!, declaration[2]!);
      else rule.statements.push(text);
    };
    let index = start;
    while (index < code.length) {
      const char = code[index]!;
      if (char === '{') {
        const prelude = normalise(buffer);
        buffer = '';
        const inner = block(index + 1);
        rule.children.push({ prelude, ...inner.rule });
        index = inner.end + 1;
      } else if (char === '}') {
        flush();
        return { rule, end: index };
      } else if (char === ';') {
        flush();
        index += 1;
      } else {
        buffer += char;
        index += 1;
      }
    }
    flush();
    return { rule, end: index };
  }
  return block(0).rule.children;
}

export function find(rules: Rule[], prelude: string): Rule {
  const found = rules.filter((rule) => rule.prelude === normalise(prelude));
  expect(found, `exactly one \`${prelude}\` block`).toHaveLength(1);
  return found[0]!;
}

/**
 * What `palette` declares `name` as, through one `var(--other)` declared in the same block —
 * which is how `--sidebar-primary` follows `--primary`. Empty when either is missing.
 */
export function resolve(palette: Rule, name: string): string {
  const value = palette.declarations.get(name) ?? '';
  const other = /^var\((--[\w-]+)\)$/.exec(value)?.[1];
  return other ? (palette.declarations.get(other) ?? '') : value;
}

/** The colour `palette` gives `name`, through one `var()` (`resolve`); a test fails without one. */
export function colourOf(palette: Rule, name: string, label = name): Rgb {
  const value = resolve(palette, name);
  const parsed = parseColor(value);
  expect(parsed, `${label} parses (${value || 'nothing declared'})`).not.toBeNull();
  return parsed!;
}

export const LIGHT = ':root';
export const DARK_MEDIA = '@media (prefers-color-scheme: dark)';
export const DARK_UNCHOSEN = ":root:not([data-theme='light'])";
export const DARK_CHOSEN = ":root[data-theme='dark']";

/** The three blocks a palette has: light, dark by the OS, and dark by the viewer's choice. */
export function palettes(file: string) {
  const rules = parse(readFileSync(join(STYLES, file), 'utf8'));
  return {
    rules,
    light: find(rules, LIGHT),
    darkByOs: find(
      rules.filter((rule) => rule.prelude === DARK_MEDIA).flatMap((rule) => rule.children),
      DARK_UNCHOSEN,
    ),
    darkByChoice: find(rules, DARK_CHOSEN),
  };
}

/**
 * Share of `--sidebar-foreground` that secondary text on the ground is drawn with, over
 * `--sidebar`. `--ground-muted` mixes in sRGB, as `mix` does, so a check made with the two
 * is exact for what the browser draws; every preset is 4.9:1 or better on its sidebar.
 */
export const GROUND_MUTED_SHARE = 0.6;

/** Share of `--sidebar-primary` the selected channel's wash is drawn with (`--ground-selected`). */
export const GROUND_SELECTED_SHARE = 0.13;
