/** The Replies by email tile on the Health page (ADR 0044): what an admin is told, and when it is red. */
import { describe, expect, it } from 'vitest';
import { replyByEmailTile } from './model.ts';

const NOW = Date.parse('2026-12-15T10:00:00.000Z');
const base = { enabled: true, at: null, ok: null, error: null, posted: 0, refused: 0 };

describe('the Replies by email tile', () => {
  it('is calm when it is off, because off is a choice', () => {
    expect(replyByEmailTile(undefined, NOW)).toEqual({ value: 'Off', bad: false });
    expect(replyByEmailTile({ ...base, enabled: false }, NOW)).toEqual({ value: 'Off', bad: false });
  });

  it('waits for the first look', () => {
    expect(replyByEmailTile(base, NOW)).toMatchObject({ value: 'Not checked yet', bad: false });
  });

  it('says why the mailbox could not be read', () => {
    const failed = { ...base, at: '2026-12-15T09:59:00Z', ok: false, error: 'LOGIN failed' };
    expect(replyByEmailTile(failed, NOW)).toEqual({
      value: 'Mailbox unreachable',
      bad: true,
      hint: 'LOGIN failed',
    });
  });

  it("counts the day's replies", () => {
    const good = { ...base, at: '2026-12-15T09:59:30Z', ok: true, posted: 4, refused: 1 };
    expect(replyByEmailTile(good, NOW)).toEqual({ value: '4 posted, 1 refused today', bad: false });
  });

  it('turns red when the worker stopped looking', () => {
    const stale = { ...base, at: '2026-12-15T09:40:00Z', ok: true };
    expect(replyByEmailTile(stale, NOW)).toMatchObject({ bad: true });
  });
});
