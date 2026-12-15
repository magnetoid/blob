import { contrastRatio as rgbContrast, parseColor, type Rgb } from './color.ts';

interface ContrastPair {
  foreground: string;
  background: string;
  minimum: number;
  label: string;
  /** Said as a sentence, with the ratio after it; a pair without one is said by its label. */
  message?: string;
}

/**
 * The pairs a theme must keep readable, in shadcn's names — the ones themes are written
 * in. Message text, headings and labels all read `--foreground` now, and everything
 * quieter reads `--muted-foreground`, so two pairs on the page cover what four did.
 */
const PAIRS: ContrastPair[] = [
  {
    foreground: '--foreground',
    background: '--background',
    minimum: 4.5,
    label: 'primary text on page',
  },
  {
    foreground: '--muted-foreground',
    background: '--background',
    minimum: 4.5,
    label: 'secondary text on page',
  },
  {
    foreground: '--card-foreground',
    background: '--card',
    minimum: 4.5,
    label: 'primary text on surfaces',
  },
  {
    foreground: '--sidebar-foreground',
    background: '--sidebar',
    minimum: 4.5,
    label: 'primary text in the sidebar',
  },
  {
    foreground: '--primary-foreground',
    background: '--primary',
    minimum: 4.5,
    label: 'text on primary actions',
  },
  {
    foreground: '--destructive',
    background: '--background',
    minimum: 4.5,
    label: 'danger text on page',
  },
  {
    foreground: '--sidebar-accent-foreground',
    background: '--sidebar-accent',
    minimum: 4.5,
    label: 'text on the sidebar highlight',
    message: 'Text on the sidebar’s highlight is hard to read',
  },
  {
    foreground: '--sidebar-primary-foreground',
    background: '--sidebar-primary',
    minimum: 4.5,
    label: 'text on the sidebar badge',
    message: 'Text on the sidebar’s badges is hard to read',
  },
];

/**
 * What is not text but has to be seen against what it sits on: WCAG 1.4.11's 3:1. The
 * unread badge is drawn in `--sidebar-primary` on the sidebar.
 */
const SHAPE_PAIRS: ContrastPair[] = [
  {
    foreground: '--sidebar-primary',
    background: '--sidebar',
    minimum: 3,
    label: 'badges on the sidebar',
    message: 'The sidebar’s badge colour is hard to see on the sidebar',
  },
];

/**
 * What the ground draws that no pair names, from `apps/web/src/styles/tokens.css`:
 * `--ground-muted` is `--sidebar-foreground` at this share over `--sidebar`, and
 * `--ground-selected` is `--sidebar-primary` at this share over `--sidebar`, read in
 * `--sidebar-primary`. Both are mixed in sRGB, as `mix` is (`--ground-muted` says
 * `in srgb`, and the wash is composited over the sidebar), so the check is exact.
 */
const GROUND_MUTED_SHARE = 0.6;
const GROUND_SELECTED_SHARE = 0.13;

/**
 * The two names theme.css defaults to another's (`--sidebar-primary: var(--primary)`): a
 * palette that leaves one unset draws it in what it follows.
 */
const FOLLOWS: Record<string, string> = {
  '--sidebar-primary': '--primary',
  '--sidebar-primary-foreground': '--primary-foreground',
};

/** What a palette draws `name` in: its own value, else, for a follower, its leader's. */
function valueOf(tokens: Record<string, string>, name: string): string | undefined {
  const leader = FOLLOWS[name];
  return tokens[name] || (leader && tokens[leader]) || undefined;
}

/**
 * The palette a theme draws with, as the editor builds it: the theme's own values over
 * `base`, the built-in ones read off the page. A follower the theme leaves unset takes the
 * theme's value of its leader when the theme sets that, since the base's copy was read
 * while it followed the base's.
 */
export function themePalette(
  base: Record<string, string>,
  tokens: Record<string, string>,
): Record<string, string> {
  const palette = { ...base, ...tokens };
  for (const [name, leader] of Object.entries(FOLLOWS)) {
    const followed = tokens[leader];
    if (!tokens[name] && followed) palette[name] = followed;
  }
  return palette;
}

/** `front` at `share` over `back`, as `color-mix(in srgb, front share, back)` draws it. */
function mix(front: Rgb, back: Rgb, share: number): Rgb {
  return {
    red: front.red * share + back.red * (1 - share),
    green: front.green * share + back.green * (1 - share),
    blue: front.blue * share + back.blue * (1 - share),
    alpha: 1,
  };
}

/**
 * WCAG contrast of two colour strings, as the theme editor holds them. A value that is
 * not a literal colour scores 1 — reported as unreadable rather than passed unseen.
 */
export function contrastRatio(foreground: string, background: string): number {
  const foregroundRgb = parseColor(foreground);
  const backgroundRgb = parseColor(background);
  if (!foregroundRgb || !backgroundRgb) return 1;
  return rgbContrast(foregroundRgb, backgroundRgb);
}

function issue(pair: ContrastPair, ratio: number): string {
  const measured = `${ratio.toFixed(2)}:1; it needs ${pair.minimum}:1`;
  return pair.message ? `${pair.message} (${measured})` : `${pair.label} is ${measured}`;
}

export function themeContrastIssues(tokens: Record<string, string>): string[] {
  const issues = [...PAIRS, ...SHAPE_PAIRS].flatMap((pair) => {
    const foreground = valueOf(tokens, pair.foreground);
    const background = valueOf(tokens, pair.background);
    if (!foreground || !background) return [];
    const ratio = contrastRatio(foreground, background);
    return ratio < pair.minimum ? [issue(pair, ratio)] : [];
  });

  const sidebar = parseColor(tokens['--sidebar'] ?? '');
  const sidebarText = parseColor(tokens['--sidebar-foreground'] ?? '');
  if (sidebar && sidebarText) {
    const ratio = rgbContrast(mix(sidebarText, sidebar, GROUND_MUTED_SHARE), sidebar);
    if (ratio < 4.5) {
      issues.push(
        `Secondary text in the sidebar is hard to read on the sidebar (${ratio.toFixed(2)}:1; it needs 4.5:1)`,
      );
    }
  }
  const brand = parseColor(valueOf(tokens, '--sidebar-primary') ?? '');
  if (sidebar && brand) {
    const ratio = rgbContrast(brand, mix(brand, sidebar, GROUND_SELECTED_SHARE));
    if (ratio < 4.5) {
      issues.push(
        `The selected channel’s colour is hard to read on its own highlight (${ratio.toFixed(2)}:1; it needs 4.5:1)`,
      );
    }
  }
  return issues;
}
