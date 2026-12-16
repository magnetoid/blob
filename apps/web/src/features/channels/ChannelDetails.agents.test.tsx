// @vitest-environment happy-dom
/** A channel's details offer the agents that would answer you and are not in it yet. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { ChannelWithState } from '@blob/shared';
import { api } from '../../lib/api.ts';
import { useStore } from '../../lib/store.ts';
import { ChannelDetails } from './ChannelDetails.tsx';
import '../../test/overlayChunk.ts';

const CHANNEL = {
  id: 'c1',
  kind: 'public',
  name: 'general',
  posting: 'everyone',
  archivedAt: null,
  legalHoldAt: null,
} as unknown as ChannelWithState;

function show(role: 'member' | 'guest' = 'member') {
  const bot = (id: string, displayName: string) => ({ id, kind: 'bot', displayName, deactivated: false });
  useStore.setState({
    users: {
      b1: bot('b1', 'Rex'),
      b2: bot('b2', 'Janus'),
      b3: bot('b3', 'Somebody’s own'),
      u2: { id: 'u2', kind: 'human', displayName: 'Ana', deactivated: false },
    },
    currentUser: { id: 'u-me', displayName: 'Me', role, prefs: {} },
    membershipVersion: {},
    retention: null,
  } as never);
  render(<ChannelDetails channel={CHANNEL} onClose={vi.fn()} onMembers={vi.fn()} />);
}

beforeEach(() => {
  vi.spyOn(api.channels, 'members').mockResolvedValue({ userIds: ['b2'] } as never);
  vi.spyOn(api.agents, 'list').mockResolvedValue({
    agents: [{ botUserId: 'b1' }, { botUserId: 'b2' }],
  } as never);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('adding an agent from a channel’s details', () => {
  it('offers the ones not here before anything is typed, and nobody else', async () => {
    const add = vi.spyOn(api.channels, 'addMembers').mockResolvedValue({ ok: true });
    show();
    const rex = await screen.findByRole('button', { name: /Rex/ });
    expect(screen.queryByRole('button', { name: /Somebody/ })).toBeNull();
    expect(screen.queryByRole('button', { name: /Ana/ })).toBeNull();

    fireEvent.click(rex);
    await waitFor(() => expect(add).toHaveBeenCalledWith('c1', ['b1']));
  });

  it('asks nothing on behalf of a guest, who may add nobody', async () => {
    show('guest');
    await waitFor(() => expect(api.channels.members).toHaveBeenCalled());
    expect(api.agents.list).not.toHaveBeenCalled();
  });
});
