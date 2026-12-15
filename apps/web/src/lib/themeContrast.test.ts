import { describe, expect, it } from 'vitest';
import { toHex } from './color.ts';
import { contrastRatio, themeContrastIssues, themePalette } from './themeContrast.ts';

describe('theme contrast', () => {
  it('uses the WCAG relative-luminance ratio', () => {
    expect(contrastRatio('#000000', '#ffffff')).toBe(21);
    expect(contrastRatio('#ffffff', '#ffffff')).toBe(1);
    expect(contrastRatio('rgb(0 0 0 / 50%)', '#ffffff')).toBeCloseTo(3.98, 1);
  });

  it('accepts a readable semantic palette', () => {
    expect(
      themeContrastIssues({
        '--background': '#ffffff',
        '--card': '#ffffff',
        '--sidebar': '#f2f2f2',
        '--foreground': '#000000',
        '--card-foreground': '#111111',
        '--muted-foreground': '#555555',
        '--sidebar-foreground': '#000000',
        '--primary': '#0b4f2f',
        '--primary-foreground': '#ffffff',
        '--destructive': '#8a1c12',
      }),
    ).toEqual([]);
  });

  it('accepts an oklch palette, which is how shadcn writes its own', () => {
    expect(
      themeContrastIssues({
        '--background': 'oklch(1 0 0)',
        '--card': 'oklch(1 0 0)',
        '--sidebar': 'oklch(0.985 0 0)',
        '--foreground': 'oklch(0.145 0 0)',
        '--card-foreground': 'oklch(0.145 0 0)',
        '--muted-foreground': 'oklch(0.54 0 0)',
        '--sidebar-foreground': 'oklch(0.145 0 0)',
        '--primary': 'oklch(0.205 0 0)',
        '--primary-foreground': 'oklch(0.985 0 0)',
        '--destructive': 'oklch(0.577 0.245 27.325)',
      }),
    ).toEqual([]);
  });

  it('measures an unreadable oklch pair as well as a hex one', () => {
    const issues = themeContrastIssues({
      '--background': 'oklch(1 0 0)',
      '--muted-foreground': 'oklch(0.9 0 0)',
    });
    expect(issues).toEqual([
      expect.stringMatching(/^secondary text on page is 1\.\d\d:1; it needs 4\.5:1$/),
    ]);
  });

  it('does not read the keys the stylesheet used before shadcn', () => {
    // `--accent` is shadcn's hover wash now, `--bg` and `--text` are bridge names: a
    // palette written in them is not a palette this check knows how to read.
    expect(
      themeContrastIssues({
        '--bg': '#ffffff',
        '--text': '#eeeeee',
        '--accent': '#eeeeee',
        '--accent-contrast': '#ffffff',
      }),
    ).toEqual([]);
  });

  it('names unreadable semantic pairs', () => {
    const issues = themeContrastIssues({
      '--background': '#ffffff',
      '--foreground': '#eeeeee',
      '--primary': '#eeeeee',
      '--primary-foreground': '#ffffff',
      '--sidebar': '#ffffff',
      '--sidebar-foreground': '#eeeeee',
      '--destructive': '#eeeeee',
    });

    expect(issues).toContain('primary text on page is 1.16:1; it needs 4.5:1');
    expect(issues).toContain('text on primary actions is 1.16:1; it needs 4.5:1');
    expect(issues).toContain('primary text in the sidebar is 1.16:1; it needs 4.5:1');
    expect(issues).toContain('danger text on page is 1.16:1; it needs 4.5:1');
  });

  describe('the pairs the sidebar draws', () => {
    const ground = { '--sidebar': '#ffffff', '--sidebar-foreground': '#000000' };

    it('accepts a sidebar whose text, badge and selected channel all read', () => {
      expect(
        themeContrastIssues({
          ...ground,
          '--sidebar-accent': '#f2f2f2',
          '--sidebar-accent-foreground': '#111111',
          '--sidebar-primary': '#0b4f2f',
          '--sidebar-primary-foreground': '#ffffff',
        }),
      ).toEqual([]);
    });

    it('says when secondary text, mixed from the sidebar text, is hard to read', () => {
      // #767676 is 4.54:1 on white, which passes as primary text; at 60% over white it is
      // lighter than that and does not.
      expect(
        themeContrastIssues({ '--sidebar': '#ffffff', '--sidebar-foreground': '#767676' }),
      ).toEqual([
        'secondary text in the sidebar (--sidebar-muted-foreground on --sidebar) is ' +
          '2.25:1; it needs 4.5:1',
      ]);
    });

    it('judges secondary text by the theme’s own colour where it sets one', () => {
      const pale = { '--sidebar': '#ffffff', '--sidebar-foreground': '#767676' };
      expect(themeContrastIssues({ ...pale, '--sidebar-muted-foreground': '#333333' })).toEqual([]);
      expect(
        themeContrastIssues({ ...ground, '--sidebar-muted-foreground': '#aaaaaa' }),
      ).toEqual([
        'secondary text in the sidebar (--sidebar-muted-foreground on --sidebar) is ' +
          '2.32:1; it needs 4.5:1',
      ]);
    });

    it('says when the selected channel’s text is hard to read on its own wash', () => {
      // #888888 is 3.54:1 on white, so the badge shape passes; on its own 13% wash it does not.
      expect(
        themeContrastIssues({ '--sidebar': '#ffffff', '--sidebar-primary': '#888888' }),
      ).toEqual([
        'selected channel text (--sidebar-primary on its own wash over --sidebar) is 3.10:1; ' +
          'it needs 4.5:1',
      ]);
    });

    it('mixes a translucent sidebar text as the browser does, by its alpha', () => {
      // 80% black reads 12.6:1 as primary text. At 60% over white, color-mix() weighs each
      // side by its alpha, so what is drawn is #858585; read as opaque it would be #666666
      // at 5.74:1, and pass.
      expect(
        themeContrastIssues({
          '--sidebar': '#ffffff',
          '--sidebar-foreground': 'rgb(0 0 0 / 80%)',
        }),
      ).toEqual([
        'secondary text in the sidebar (--sidebar-muted-foreground on --sidebar) is ' +
          '3.71:1; it needs 4.5:1',
      ]);
    });

    it('draws a translucent brand’s wash at its own alpha', () => {
      // The wash is 13% of a colour already at 55%. Its text reads 4.57:1 on what is drawn,
      // and 4.40:1 on the darker wash an opaque brand would leave.
      expect(
        themeContrastIssues({
          '--sidebar': '#ffffff',
          '--sidebar-primary': 'rgb(0 0 0 / 55%)',
        }),
      ).toEqual([]);
    });

    it('says when the badge colour is hard to see on the sidebar', () => {
      const issues = themeContrastIssues({
        '--sidebar': '#ffffff',
        '--sidebar-primary': '#cccccc',
      });
      expect(issues).toContain(
        'badge colour on the sidebar (--sidebar-primary on --sidebar) is 1.61:1; it needs 3:1',
      );
    });

    it('says when text on the badge or on the highlight is hard to read', () => {
      const issues = themeContrastIssues({
        '--sidebar-primary': '#0b4f2f',
        '--sidebar-primary-foreground': '#0d5a35',
        '--sidebar-accent': '#f2f2f2',
        '--sidebar-accent-foreground': '#eeeeee',
      });
      expect(issues).toContainEqual(
        expect.stringMatching(
          /^text on sidebar badges \(--sidebar-primary-foreground on --sidebar-primary\) is 1\.\d\d:1; it needs 4\.5:1$/,
        ),
      );
      expect(issues).toContainEqual(
        expect.stringMatching(
          /^text on the sidebar highlight \(--sidebar-accent-foreground on --sidebar-accent\) is 1\.\d\d:1; it needs 4\.5:1$/,
        ),
      );
    });

    it('does not read a sidebar it was given only half of', () => {
      expect(themeContrastIssues({ '--sidebar-primary': '#cccccc' })).toEqual([]);
    });

    it('falls back to --primary’s pair where the sidebar’s brand is unset, as theme.css does', () => {
      // `--sidebar-primary` is `var(--primary)` by default, so a theme that sets only
      // `--primary` wears it on the sidebar, and is judged by it there.
      const issues = themeContrastIssues({
        '--sidebar': '#ffffff',
        '--primary': '#cccccc',
        '--primary-foreground': '#ffffff',
      });
      // Each names the sidebar's token, which an admin may set to fix the sidebar alone.
      expect(issues).toContainEqual(
        expect.stringMatching(/^badge colour on the sidebar \(--sidebar-primary on --sidebar\)/),
      );
      expect(issues).toContainEqual(
        expect.stringMatching(/^selected channel text \(--sidebar-primary on its own wash/),
      );
      expect(issues).toContainEqual(
        expect.stringMatching(/^text on sidebar badges \(--sidebar-primary-foreground on/),
      );
    });

    it('judges the sidebar’s own brand where a theme sets it, not --primary', () => {
      expect(
        themeContrastIssues({
          '--sidebar': '#ffffff',
          '--primary': '#cccccc',
          '--primary-foreground': '#ffffff',
          '--sidebar-primary': '#0b4f2f',
          '--sidebar-primary-foreground': '#ffffff',
        }).filter((issue) => /sidebar|selected/i.test(issue)),
      ).toEqual([]);
    });
  });
});

describe('the palette the theme editor checks', () => {
  const base = {
    '--primary': '#171717',
    '--primary-foreground': '#fafafa',
    '--sidebar-primary': '#171717',
    '--sidebar-primary-foreground': '#fafafa',
  };

  it('is the base where the theme sets nothing', () => {
    expect(themePalette(base, {})).toEqual(base);
  });

  it('lets the sidebar’s brand follow an edited --primary, as the page does', () => {
    expect(themePalette(base, { '--primary': '#7a4f22' })).toMatchObject({
      '--primary': '#7a4f22',
      '--sidebar-primary': '#7a4f22',
      '--sidebar-primary-foreground': '#fafafa',
    });
    expect(themePalette(base, { '--primary-foreground': '#ffffff' })).toMatchObject({
      '--sidebar-primary-foreground': '#ffffff',
    });
  });

  it('mixes the sidebar’s secondary text from the edited sidebar, as the page does', () => {
    // The page's value is a `color-mix()`, which `toHex` cannot read, so the base the editor
    // hands over holds its "#000000" fallback: that must never be shown or judged.
    const sidebar = {
      '--sidebar': '#ffffff',
      '--sidebar-foreground': '#000000',
      '--sidebar-muted-foreground': '#000000',
    };
    const drawn = (tokens: Record<string, string>) =>
      toHex(themePalette(sidebar, tokens)['--sidebar-muted-foreground']!);
    expect(drawn({})).toBe('#666666');
    expect(drawn({ '--sidebar': '#000000', '--sidebar-foreground': '#ffffff' })).toBe('#999999');
    expect(drawn({ '--sidebar-muted-foreground': '#333333' })).toBe('#333333');
  });

  it('keeps the sidebar’s brand where the theme sets it', () => {
    expect(
      themePalette(base, { '--primary': '#7a4f22', '--sidebar-primary': '#14508c' }),
    ).toMatchObject({ '--primary': '#7a4f22', '--sidebar-primary': '#14508c' });
  });
});
