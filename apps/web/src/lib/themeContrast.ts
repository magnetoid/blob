import { composite, contrastRatio as rgbContrast, parseColor, type Rgb } from './color.ts';

interface ContrastPair {
  foreground: string;
  background: string;
  minimum: number;
  /**
   * What the pair is, said in the issue as "<label> is 2.10:1; it needs 4.5:1". The editor
   * labels its fields by token name, so a pair that is not plain page text names the tokens
   * an admin would change.
   */
  label: string;
}

/** WCAG AA for text, which every text pair and derived text below is held to. */
const TEXT_MINIMUM = 4.5;
/** WCAG 1.4.11 for what is not text but has to be seen against what it sits on. */
const SHAPE_MINIMUM = 3;

/**
 * The pairs a theme must keep readable, in shadcn's names — the ones themes are written
 * in. Message text, headings and labels all read `--foreground` now, and everything
 * quieter reads `--muted-foreground`, so two pairs on the page cover what four did.
 */
const PAIRS: ContrastPair[] = [
  {
    foreground: '--foreground',
    background: '--background',
    minimum: TEXT_MINIMUM,
    label: 'primary text on page',
  },
  {
    foreground: '--muted-foreground',
    background: '--background',
    minimum: TEXT_MINIMUM,
    label: 'secondary text on page',
  },
  {
    foreground: '--card-foreground',
    background: '--card',
    minimum: TEXT_MINIMUM,
    label: 'primary text on surfaces',
  },
  {
    foreground: '--sidebar-foreground',
    background: '--sidebar',
    minimum: TEXT_MINIMUM,
    label: 'primary text in the sidebar',
  },
  {
    foreground: '--primary-foreground',
    background: '--primary',
    minimum: TEXT_MINIMUM,
    label: 'text on primary actions',
  },
  {
    foreground: '--destructive',
    background: '--background',
    minimum: TEXT_MINIMUM,
    label: 'danger text on page',
  },
  {
    foreground: '--sidebar-muted-foreground',
    background: '--sidebar',
    minimum: TEXT_MINIMUM,
    label: 'secondary text in the sidebar (--sidebar-muted-foreground on --sidebar)',
  },
  {
    foreground: '--sidebar-accent-foreground',
    background: '--sidebar-accent',
    minimum: TEXT_MINIMUM,
    label: 'text on the sidebar highlight (--sidebar-accent-foreground on --sidebar-accent)',
  },
  {
    foreground: '--sidebar-primary-foreground',
    background: '--sidebar-primary',
    minimum: TEXT_MINIMUM,
    label: 'text on sidebar badges (--sidebar-primary-foreground on --sidebar-primary)',
  },
];

/**
 * What is not text but has to be seen against what it sits on. The unread badge is drawn
 * in `--sidebar-primary` on the sidebar.
 */
const SHAPE_PAIRS: ContrastPair[] = [
  {
    foreground: '--sidebar-primary',
    background: '--sidebar',
    minimum: SHAPE_MINIMUM,
    label: 'badge colour on the sidebar (--sidebar-primary on --sidebar)',
  },
];

/**
 * What the ground derives, from `apps/web/src/styles/tokens.css`:
 * `--sidebar-muted-foreground`, unless a theme sets it, is `--sidebar-foreground` at this
 * share over `--sidebar`, and `--ground-selected` is `--sidebar-primary` at this share over
 * `--sidebar`, read in `--sidebar-primary`. The first is `color-mix(in srgb, …)`, which is
 * `mix`; the second is a wash composited over the sidebar, which is `wash`. Both carry
 * alpha, which a theme's values may have.
 */
const GROUND_MUTED_SHARE = 0.6;
const GROUND_SELECTED_SHARE = 0.13;

/** The check on a mix no name stands for, said like the pairs: by the tokens it is mixed from. */
const DERIVED = {
  selected: {
    minimum: TEXT_MINIMUM,
    label: 'selected channel text (--sidebar-primary on its own wash over --sidebar)',
  },
} satisfies Record<string, Pick<ContrastPair, 'minimum' | 'label'>>;

/**
 * The two names theme.css defaults to another's (`--sidebar-primary: var(--primary)`): a
 * palette that leaves one unset draws it in what it follows.
 */
const FOLLOWS: Record<string, string> = {
  '--sidebar-primary': '--primary',
  '--sidebar-primary-foreground': '--primary-foreground',
};

/** What a palette draws `name` in: its own value, else what the stylesheet derives for it. */
function valueOf(tokens: Record<string, string>, name: string): string | undefined {
  if (name === '--sidebar-muted-foreground') return tokens[name] || mixedSecondary(tokens);
  const leader = FOLLOWS[name];
  return tokens[name] || (leader && tokens[leader]) || undefined;
}

/**
 * The palette a theme draws with, as the editor builds it: the theme's own values over
 * `base`, the built-in ones read off the page. A follower the theme leaves unset takes the
 * theme's value of its leader when the theme sets that, since the base's copy was read
 * while it followed the base's. The sidebar's secondary text is mixed afresh for the same
 * reason, and because the page's value is a `color-mix()` the base cannot hold.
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
  if (!tokens['--sidebar-muted-foreground']) {
    const mixed = mixedSecondary(palette);
    if (mixed) palette['--sidebar-muted-foreground'] = mixed;
    else delete palette['--sidebar-muted-foreground'];
  }
  return palette;
}

/** The sidebar's secondary text where a theme leaves it out, as tokens.css mixes it. */
function mixedSecondary(tokens: Record<string, string>): string | undefined {
  const text = parseColor(tokens['--sidebar-foreground'] ?? '');
  const sidebar = parseColor(tokens['--sidebar'] ?? '');
  if (!text || !sidebar) return undefined;
  const { red, green, blue, alpha } = mix(text, sidebar, GROUND_MUTED_SHARE);
  return `rgb(${[red, green, blue].map((channel) => channel.toFixed(3)).join(' ')} / ${alpha.toFixed(4)})`;
}

/**
 * `color-mix(in srgb, front share, back)`: each side counts by its alpha as well as its
 * share (CSS Color 4 mixes premultiplied), and the result keeps the alpha they leave.
 */
function mix(front: Rgb, back: Rgb, share: number): Rgb {
  const alpha = front.alpha * share + back.alpha * (1 - share);
  const channel = (top: number, bottom: number) =>
    alpha === 0 ? 0 : (top * front.alpha * share + bottom * back.alpha * (1 - share)) / alpha;
  return {
    red: channel(front.red, back.red),
    green: channel(front.green, back.green),
    blue: channel(front.blue, back.blue),
    alpha,
  };
}

/** `color` at `share` over `transparent`, laid on `ground`: a wash, as the page draws it. */
function wash(color: Rgb, ground: Rgb, share: number): Rgb {
  return composite({ ...color, alpha: color.alpha * share }, ground);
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

function issue(pair: Pick<ContrastPair, 'minimum' | 'label'>, ratio: number): string {
  const measured = `${ratio.toFixed(2)}:1; it needs ${pair.minimum}:1`;
  return `${pair.label} is ${measured}`;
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
  const brand = parseColor(valueOf(tokens, '--sidebar-primary') ?? '');
  if (sidebar && brand) {
    const ratio = rgbContrast(brand, wash(brand, sidebar, GROUND_SELECTED_SHARE));
    if (ratio < DERIVED.selected.minimum) issues.push(issue(DERIVED.selected, ratio));
  }
  return issues;
}
