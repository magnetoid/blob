/** Connect an agent of your own, start to finish, in one window.
 *
 * Three steps, each shown when the one before it is done: a name, the command to paste,
 * and — the moment the agent dials in — where it should go. It was a settings page before,
 * and the last step was not on it: a connected agent sat in no channel, a mention of it
 * there did nothing, and what to do about that was a sentence of small print.
 *
 * For an agent you already have it opens on the second step, after saying what asking for a
 * new command does: its command is shown once, so one that was closed, or that ran on a
 * computer you no longer have, is replaced rather than found. Not asked for on opening,
 * because the old one stops working, and an agent that is only asleep with its laptop comes
 * back by itself.
 */

import { useEffect, useRef, useState, type FormEvent } from 'react';
import { api, ApiError, type AttachedAgent, type MyAgent } from '../../lib/api.ts';
import { Dialog } from '../../components/Dialog.tsx';
import { showDirectMessage } from '../../lib/navigation.ts';
import { useStore } from '../../lib/store.ts';
import { showError } from '../../lib/toasts.ts';
import { useFetch } from '../../lib/useFetch.ts';
import { AgentCommand } from './DesktopAgentSetup.tsx';

/** How soon after one look at a new agent the window looks again, until it has connected. */
const WAITING_MS = 3000;

/** The server's own floor: it makes an address out of the name. */
const SHORTEST_NAME = 3;

interface Props {
  /** An agent you have already, to connect again. Left out, a new one. */
  agent?: MyAgent | undefined;
  onClose: () => void;
}

export function ConnectAgentDialog({ agent, onClose }: Props) {
  const [setup, setSetup] = useState<AttachedAgent | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const connected = useConnected(setup?.agent.id ?? null);
  const name = setup?.agent.name ?? agent?.name;

  async function ask(request: () => Promise<AttachedAgent>) {
    setBusy(true);
    setError(null);
    try {
      setSetup(await request());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not make the command.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog label={name ? `Connect ${name}` : 'Connect your agent'} onClose={onClose}>
      <div className="dialog">
        <h2 className="dialog-title">
          {!setup && !agent && 'Connect your agent'}
          {!setup && agent && `Connect ${agent.name} again`}
          {setup && !connected && `Connect ${setup.agent.name}`}
          {setup && connected && `Where should ${setup.agent.name} help?`}
        </h2>

        {setup && (
          // One line for both steps, so the change in it is announced when it comes.
          <p className="agent-connect-status" role="status">
            <span className="agent-connect-dot" data-online={connected} aria-hidden="true" />
            {connected
              ? `${setup.agent.name} is connected.`
              : `Waiting for ${setup.agent.name} to connect…`}
          </p>
        )}

        {!setup && !agent && (
          <NameIt busy={busy} onName={(given) => ask(() => api.agents.attach(given))} onClose={onClose} />
        )}
        {!setup && agent && (
          <AskAgain
            agent={agent}
            busy={busy}
            onAsk={() => ask(() => api.agents.reconnect(agent.id))}
            onClose={onClose}
          />
        )}
        {setup && !connected && (
          <>
            <AgentCommand
              agentName={setup.agent.name}
              botToken={setup.botToken}
              signingSecret={setup.signingSecret}
              bridgeHref="/api/agents/bridge"
              focusCopy
            />
            <div className="dialog-actions">
              <button className="btn" type="button" onClick={onClose}>
                Close
              </button>
            </div>
          </>
        )}
        {setup && connected && <WhereItHelps agent={setup.agent} onClose={onClose} />}

        {error && (
          <p className="error-text" data-refused="true">
            {error}
          </p>
        )}
      </div>
    </Dialog>
  );
}

/** Whether the agent has dialled in yet, asked until it has. */
function useConnected(agentId: string | null): boolean {
  const { data, loading, reload } = useFetch(
    async () => (agentId ? (await api.agents.mine()).agents : []),
    [agentId],
  );
  const connected = data?.find((agent) => agent.id === agentId)?.online ?? false;
  const waiting = agentId !== null && !connected;

  // Counted from the end of one look to the start of the next, so a server slower than the
  // interval is still heard: starting a look drops the one before it.
  useEffect(() => {
    if (!waiting || loading) return undefined;
    const timer = window.setTimeout(reload, WAITING_MS);
    return () => window.clearTimeout(timer);
  }, [waiting, loading, reload]);

  return connected;
}

function NameIt({
  busy,
  onName,
  onClose,
}: {
  busy: boolean;
  onName: (name: string) => Promise<void>;
  onClose: () => void;
}) {
  const [name, setName] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);
  useEffect(() => inputRef.current?.focus(), []);
  const given = name.trim();

  function submit(event: FormEvent) {
    event.preventDefault();
    if (given.length >= SHORTEST_NAME && !busy) void onName(given);
  }

  return (
    <form className="agent-connect-form" onSubmit={submit}>
      <label className="field">
        <span className="field-label">What is it called?</span>
        <input
          ref={inputRef}
          className="input"
          value={name}
          maxLength={80}
          onChange={(event) => setName(event.target.value)}
        />
        <span className="pref-hint">
          You write @ and this name to ask it something. It answers only you, until you lend
          it to somebody.
        </span>
      </label>
      <div className="dialog-actions">
        <button className="btn" type="button" onClick={onClose}>
          Cancel
        </button>
        <button
          className="btn btn-primary"
          type="submit"
          disabled={given.length < SHORTEST_NAME || busy}
        >
          {busy ? 'One moment…' : 'Next'}
        </button>
      </div>
    </form>
  );
}

function AskAgain({
  agent,
  busy,
  onAsk,
  onClose,
}: {
  agent: MyAgent;
  busy: boolean;
  onAsk: () => Promise<void>;
  onClose: () => void;
}) {
  const buttonRef = useRef<HTMLButtonElement>(null);
  useEffect(() => buttonRef.current?.focus(), []);
  return (
    <>
      <p className="m-0">
        If its command is still running, {agent.name} comes back by itself once that computer
        is awake and online.
      </p>
      <p className="m-0">
        If not, get a new command. The old one stops working; {agent.name} keeps its name, its
        channels and what it remembers.
      </p>
      <div className="dialog-actions">
        <button className="btn" type="button" onClick={onClose}>
          Cancel
        </button>
        <button
          ref={buttonRef}
          className="btn btn-primary"
          type="button"
          disabled={busy}
          onClick={() => void onAsk()}
        >
          {busy ? 'One moment…' : 'Get a new command'}
        </button>
      </div>
    </>
  );
}

/** The channels you are in, the one you came from first, each a press from having it. */
function WhereItHelps({ agent, onClose }: { agent: MyAgent; onClose: () => void }) {
  const here = useStore((s) => s.activeChannelId);
  const { data, error } = useFetch(
    async () => (await api.agents.channels(agent.id)).channels,
    [agent.id],
  );
  const [added, setAdded] = useState<ReadonlySet<string>>(new Set());
  const [adding, setAdding] = useState<string | null>(null);
  const messageRef = useRef<HTMLButtonElement>(null);
  useEffect(() => messageRef.current?.focus(), []);

  const channels = [...(data ?? [])].sort((a, b) => Number(b.id === here) - Number(a.id === here));

  async function add(channelId: string) {
    setAdding(channelId);
    try {
      await api.agents.joinChannel(agent.id, channelId);
      setAdded((current) => new Set(current).add(channelId));
    } catch (err) {
      showError(err);
    } finally {
      setAdding(null);
    }
  }

  async function message() {
    if (!agent.botUserId) return;
    try {
      await showDirectMessage(agent.botUserId);
      onClose();
    } catch (err) {
      showError(err);
    }
  }

  return (
    <>
      <p className="m-0">
        Add it to a channel and ask with @{agent.name}. In a direct message, just write.
      </p>
      {error && <p className="error-text">Your channels could not be loaded.</p>}
      {data?.length === 0 && (
        <p className="pref-hint">You are not in any channel it could join.</p>
      )}
      {channels.length > 0 && (
        <div className="member-candidates" role="group" aria-label={`Add ${agent.name} to`}>
          {channels.map((channel) => {
            const isIn = channel.joined || added.has(channel.id);
            return (
              <button
                key={channel.id}
                type="button"
                className="member-row"
                disabled={isIn || adding !== null}
                onClick={() => void add(channel.id)}
              >
                <span className="member-name">#{channel.name ?? 'a channel'}</span>
                <span className="muted">
                  {isIn ? 'Added' : adding === channel.id ? 'Adding…' : 'Add'}
                </span>
              </button>
            );
          })}
        </div>
      )}
      <div className="dialog-actions">
        <button className="btn" type="button" onClick={onClose}>
          Done
        </button>
        <button
          ref={messageRef}
          className="btn btn-primary"
          type="button"
          onClick={() => void message()}
        >
          Message {agent.name}
        </button>
      </div>
    </>
  );
}
