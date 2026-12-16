/** Offers to bring in an agent you have just asked something in a channel it is not in.
 *
 * An agent hears a mention only where it is a member, and one that is not says nothing at
 * all: the message went out, the name was highlighted, and no answer ever came. Slack
 * offers to invite whoever you mentioned that is not here, and so does this — for agents,
 * where the one press also has it answer what you already wrote.
 */

import { useState } from 'react';
import { api } from '../../lib/api.ts';
import { useStore } from '../../lib/store.ts';
import { showError } from '../../lib/toasts.ts';
import type { Absent } from './absentAgents.ts';

export function AddAbsentAgents({ absent, onDone }: { absent: Absent; onDone: () => void }) {
  const channel = useStore((s) => s.channels[absent.channelId]);
  const [adding, setAdding] = useState(false);
  const names = absent.agents.map((agent) => agent.name).join(' and ');
  const one = absent.agents.length === 1;

  async function add() {
    setAdding(true);
    try {
      await api.channels.addMembers(
        absent.channelId,
        absent.agents.map((agent) => agent.id),
        absent.messageId,
      );
      onDone();
    } catch (err) {
      showError(err);
      setAdding(false);
    }
  }

  return (
    <div className="ephemeral-note" role="status">
      <div className="ephemeral-body">
        {names} {one ? 'isn’t' : 'aren’t'} in #{channel?.name ?? 'this channel'}, so{' '}
        {one ? 'it' : 'they'} didn’t see that.
      </div>
      <div className="ephemeral-actions">
        <button
          type="button"
          className="btn btn-primary"
          disabled={adding}
          onClick={() => void add()}
        >
          {adding ? 'Adding…' : `Add ${names}`}
        </button>
        <button type="button" className="btn btn-ghost" onClick={onDone}>
          Not now
        </button>
        <span className="ephemeral-meta">Only visible to you</span>
      </div>
    </div>
  );
}
