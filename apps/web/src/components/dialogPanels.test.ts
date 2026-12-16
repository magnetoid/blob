/**
 * Every dialog brings its own panel.
 *
 * The shell (`overlays/DialogImpl.tsx`) places, dims and animates, and paints nothing: the
 * first element of the body is the visible panel, with the background, the padding and the
 * edges. A body without one is text floating over the page it is meant to cover. "Install an
 * agent" shipped that way, and no test could see it — every control was there and worked.
 *
 * The shell does not scroll either, so the panel has to: the same window was taller than a
 * laptop's screen and its last two buttons were below it, out of reach.
 */

import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

const SRC = new URL('..', import.meta.url).pathname;

/** What paints a panel: the legacy class, the lightbox's own, and the palette's constant. */
const PANEL = /className=(?:"(?:dialog|lightbox)(?:\s[^"]*)?"|\{CARD\})/;

/** The dialog's own two halves, which hand a body on rather than being one. */
const SHELL = ['components/Dialog.tsx', 'components/overlays/DialogImpl.tsx'];

/** Where a JSX opening tag ends: the first `>` outside its braces and its strings. */
function tagEnd(source: string, from: number): number {
  let depth = 0;
  let quote = '';
  for (let at = from; at < source.length; at++) {
    const char = source[at]!;
    if (quote) {
      if (char === quote) quote = '';
    } else if (char === '"' || char === '`') quote = char;
    else if (char === '{') depth++;
    else if (char === '}') depth--;
    else if (char === '>' && depth === 0) return at;
  }
  return -1;
}

/** The opening tag of the first element inside each `<Dialog>` in a file. */
function bodies(source: string): string[] {
  const code = source.replace(/\/\*[\s\S]*?\*\//g, '');
  return [...code.matchAll(/<Dialog\s/g)].map((match) => {
    const inside = tagEnd(code, match.index) + 1;
    const opens = code.indexOf('<', inside);
    return code.slice(opens, tagEnd(code, opens) + 1);
  });
}

const files = readdirSync(SRC, { recursive: true, encoding: 'utf8' })
  .filter((file) => file.endsWith('.tsx') && !file.includes('.test.'))
  .filter((file) => !SHELL.includes(file));

const dialogs = files.flatMap((file) =>
  bodies(readFileSync(join(SRC, file), 'utf8')).map((tag) => ({ file, tag })),
);

describe('a dialog’s panel', () => {
  it('finds the dialogs it is checking', () => {
    expect(dialogs.length).toBeGreaterThanOrEqual(19);
  });

  it.each(dialogs)('is drawn in $file', ({ tag }) => {
    expect(tag).toMatch(PANEL);
  });

  it('knows a body that has none', () => {
    const [tag] = bodies('<Dialog label="x" onClose={() => set(a > b)}><div className="flex gap-2">');
    expect(tag).toBe('<div className="flex gap-2">');
    expect(tag).not.toMatch(PANEL);
  });

  it('fits the window and scrolls what does not', () => {
    const css = readFileSync(join(SRC, 'styles/app/dialogs-settings.css'), 'utf8');
    const rule = css.match(/\n\.dialog \{([^}]*)\}/)?.[1] ?? '';
    expect(rule).toMatch(/max-height:\s*calc\(100dvh/);
    expect(rule).toMatch(/overflow-y:\s*auto/);
  });
});
