import { describe, expect, it } from 'vitest';
import { contrastRatio, themeContrastIssues } from './themeContrast.ts';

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
        expect.stringMatching(
          /^Secondary text in the sidebar is hard to read on the sidebar \(2\.\d\d:1; it needs 4\.5:1\)$/,
        ),
      ]);
    });

    it('says when the selected channel’s colour is hard to read on its own highlight', () => {
      // #888888 is 3.54:1 on white, so the badge shape passes; on its own 13% wash it does not.
      expect(
        themeContrastIssues({ '--sidebar': '#ffffff', '--sidebar-primary': '#888888' }),
      ).toEqual([
        expect.stringMatching(
          /^The selected channel’s colour is hard to read on its own highlight \(3\.\d\d:1; it needs 4\.5:1\)$/,
        ),
      ]);
    });

    it('says when the badge colour is hard to see on the sidebar', () => {
      const issues = themeContrastIssues({
        '--sidebar': '#ffffff',
        '--sidebar-primary': '#cccccc',
      });
      expect(issues).toContainEqual(
        expect.stringMatching(
          /^The sidebar’s badge colour is hard to see on the sidebar \(1\.\d\d:1; it needs 3:1\)$/,
        ),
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
        expect.stringMatching(/^Text on the sidebar’s badges is hard to read \(/),
      );
      expect(issues).toContainEqual(
        expect.stringMatching(/^Text on the sidebar’s highlight is hard to read \(/),
      );
    });

    it('does not read a sidebar it was given only half of', () => {
      expect(themeContrastIssues({ '--sidebar-primary': '#cccccc' })).toEqual([]);
    });
  });
});
