// @vitest-environment happy-dom
/**
 * Asking an agent in a channel it is not in. It hears nothing there and says nothing, so
 * the composer says so and offers the one press that fixes it.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { api } from '../../lib/api.ts';
import { useStore } from '../../lib/store.ts';
import { Composer } from './Composer.tsx';

const REX = { id: 'b1', kind: 'bot', displayName: 'Rex', deactivated: false };
const ANA = { id: 'u2', kind: 'human', displayName: 'Ana', deactivated: false };
const ME = { id: 'u1', kind: 'human', displayName: 'Marko', role: 'member', prefs: { enterToSend: true } };

function seed(overrides: Record<string, unknown> = {}) {
  useStore.setState({
    currentUser: ME,
    users: { u1: ME, u2: ANA, b1: REX },
    channels: { c1: { id: 'c1', kind: 'public', name: 'general', membership: {} } },
    channelMembers: { c1: { version: 0, userIds: ['u1'] } },
    commands: [],
    drafts: {},
    sendMessage: vi.fn(async () => ({ id: 'm1', channelId: 'c1', mentionUserIds: ['b1', 'u2'] })),
    ...overrides,
  } as never);
}

function send(text = '@Rex what broke?') {
  const box = screen.getByPlaceholderText('Message #general');
  fireEvent.change(box, { target: { value: text } });
  fireEvent.keyDown(box, { key: 'Enter' });
}

beforeEach(() => {
  vi.spyOn(api.agents, 'list').mockResolvedValue({
    agents: [{ id: 'p1', name: 'Rex', botUserId: 'b1', mine: true }],
  } as never);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('asking an agent that is not in the channel', () => {
  it('says it did not see it, and adds it to answer what was asked', async () => {
    const add = vi.spyOn(api.channels, 'addMembers').mockResolvedValue({ ok: true });
    seed();
    render(<Composer channelId="c1" placeholder="Message #general" />);
    send();

    // Ana is not here either; she is a person, and reads her own notifications.
    expect(await screen.findByText(/Rex isn’t in #general, so it didn’t see that/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Add Rex' }));
    expect(add).toHaveBeenCalledWith('c1', ['b1'], 'm1');
    await waitFor(() => expect(screen.queryByText(/didn’t see that/)).toBeNull());
  });

  it('goes when you would rather not, and when you write again', async () => {
    seed();
    render(<Composer channelId="c1" placeholder="Message #general" />);
    send();
    fireEvent.click(await screen.findByRole('button', { name: 'Not now' }));
    expect(screen.queryByText(/didn’t see that/)).toBeNull();

    send();
    await screen.findByText(/didn’t see that/);
    useStore.setState({ sendMessage: vi.fn(async () => null) } as never);
    send('never mind');
    await waitFor(() => expect(screen.queryByText(/didn’t see that/)).toBeNull());
  });

  it.each([
    ['it is already there', { channelMembers: { c1: { version: 0, userIds: ['u1', 'b1'] } } }],
    ['it is a direct message', { channels: { c1: { id: 'c1', kind: 'group_dm', membership: {} } } }],
    ['you are a guest', { currentUser: { ...ME, role: 'guest' } }],
    ['the message is still waiting to go', { sendMessage: vi.fn(async () => null) }],
  ])('says nothing when %s', async (_why, overrides) => {
    seed(overrides);
    render(<Composer channelId="c1" placeholder="Message #general" />);
    send();
    await waitFor(() => expect(useStore.getState().sendMessage).toHaveBeenCalled());
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.queryByText(/didn’t see that/)).toBeNull();
    expect(api.agents.list).not.toHaveBeenCalled();
  });

  it('says nothing of somebody else’s own agent, which would not answer', async () => {
    vi.mocked(api.agents.list).mockResolvedValue({ agents: [] } as never);
    seed();
    render(<Composer channelId="c1" placeholder="Message #general" />);
    send();
    await waitFor(() => expect(api.agents.list).toHaveBeenCalled());
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.queryByText(/didn’t see that/)).toBeNull();
  });
});
