// @vitest-environment happy-dom
/**
 * Connecting an agent of your own, start to finish in one window: a name, one command,
 * and — once it has dialled in — the channels it should be in.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { api, type MyAgent } from '../../lib/api.ts';
import * as navigation from '../../lib/navigation.ts';
import { useStore } from '../../lib/store.ts';
import { ConnectAgentDialog } from './ConnectAgentDialog.tsx';
import '../../test/overlayChunk.ts';

const REX = {
  id: 'p1',
  name: 'Rex',
  slug: 'rex',
  description: null,
  runtime: 'socket',
  status: 'enabled',
  online: false,
  botUserId: 'b1',
} as unknown as MyAgent;

const MINTED = { agent: REX, botToken: 'tok-1', signingSecret: 'sig-1' } as never;

beforeEach(() => {
  useStore.setState({ activeChannelId: 'c2' } as never);
  vi.spyOn(api.agents, 'mine').mockResolvedValue({ agents: [REX] });
  vi.spyOn(api.agents, 'channels').mockResolvedValue({
    channels: [
      { id: 'c1', name: 'general', kind: 'public', joined: true },
      { id: 'c2', name: 'launch', kind: 'public', joined: false },
      { id: 'c3', name: 'random', kind: 'public', joined: false },
    ],
  } as never);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

/** Named, and its command on the screen. */
async function named() {
  const attach = vi.spyOn(api.agents, 'attach').mockResolvedValue(MINTED);
  const onClose = vi.fn();
  render(<ConnectAgentDialog onClose={onClose} />);
  const field = await screen.findByRole('textbox', { name: /What is it called/ });
  fireEvent.change(field, { target: { value: ' Rex ' } });
  fireEvent.submit(field);
  await screen.findByText(/^curl .*BLOB_BOT_TOKEN=tok-1/);
  return { attach, onClose };
}

/** … and then connected. */
async function connected() {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const opened = await named();
  vi.mocked(api.agents.mine).mockResolvedValue({ agents: [{ ...REX, online: true }] });
  await vi.advanceTimersByTimeAsync(3500);
  await screen.findByText('Rex is connected.');
  return opened;
}

describe('connecting a new agent', () => {
  it('needs a name of three letters or more', async () => {
    const attach = vi.spyOn(api.agents, 'attach').mockResolvedValue(MINTED);
    render(<ConnectAgentDialog onClose={vi.fn()} />);
    const field = await screen.findByRole('textbox', { name: /What is it called/ });
    fireEvent.change(field, { target: { value: 'Re ' } });
    expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Next' }).disabled).toBe(true);
    fireEvent.submit(field);
    expect(attach).not.toHaveBeenCalled();
  });

  it('then shows the one command, and waits out loud', async () => {
    const { attach } = await named();
    expect(attach).toHaveBeenCalledWith('Rex');
    expect(screen.getByRole('status').textContent).toBe('Waiting for Rex to connect…');
    // Return takes the command, with nothing to reach for first.
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Copy command' }));
  });

  it('says what the server said when it would not have it', async () => {
    vi.spyOn(api.agents, 'attach').mockRejectedValue(new Error('boom'));
    render(<ConnectAgentDialog onClose={vi.fn()} />);
    const field = await screen.findByRole('textbox', { name: /What is it called/ });
    fireEvent.change(field, { target: { value: 'Rex' } });
    fireEvent.submit(field);
    expect(await screen.findByText('Could not make the command.')).toBeTruthy();
    // The name is still there to change and send again.
    expect((field as HTMLInputElement).value).toBe('Rex');
  });

  it('moves on by itself when the agent connects, and stops asking', async () => {
    await connected();
    expect(screen.queryByText(/^curl /)).toBeNull();
    const asked = vi.mocked(api.agents.mine).mock.calls.length;
    await vi.advanceTimersByTimeAsync(10_000);
    expect(vi.mocked(api.agents.mine).mock.calls.length).toBe(asked);
  });

  it('then offers your channels, the one you came from first, each a press away', async () => {
    const join = vi.spyOn(api.agents, 'joinChannel').mockResolvedValue({ ok: true } as never);
    await connected();
    const list = await screen.findByRole('group', { name: 'Add Rex to' });
    const rows = within(list).getAllByRole<HTMLButtonElement>('button');
    expect(rows.map((row) => row.textContent)).toEqual([
      '#launchAdd',
      '#generalAdded',
      '#randomAdd',
    ]);
    expect(rows[1]!.disabled).toBe(true);

    fireEvent.click(rows[0]!);
    expect(join).toHaveBeenCalledWith('p1', 'c2');
    await waitFor(() => expect(rows[0]!.textContent).toBe('#launchAdded'));
    expect(rows[2]!.textContent).toBe('#randomAdd');
  });

  it('or opens a conversation with it', async () => {
    const open = vi.spyOn(navigation, 'showDirectMessage').mockResolvedValue();
    const { onClose } = await connected();
    fireEvent.click(screen.getByRole('button', { name: 'Message Rex' }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(open).toHaveBeenCalledWith('b1');
  });
});

describe('connecting one again', () => {
  it('replaces its command only when asked to, since the old one stops working', async () => {
    const reconnect = vi.spyOn(api.agents, 'reconnect').mockResolvedValue(MINTED);
    render(<ConnectAgentDialog agent={REX} onClose={vi.fn()} />);
    expect(await screen.findByText(/The old one stops working/)).toBeTruthy();
    expect(reconnect).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Get a new command' }));
    expect(await screen.findByText(/^curl .*BLOB_BOT_TOKEN=tok-1/)).toBeTruthy();
    expect(reconnect).toHaveBeenCalledWith('p1');
  });
});
