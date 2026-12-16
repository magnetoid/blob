/** Which agents a message asked that were not in the channel to hear it.
 *
 * Only agents that would answer you count. Somebody else's own agent would join and stay
 * silent, so it is not worth asking about; which ones those are is the server's list.
 */

import type { Message } from '@blob/shared';
import { api } from '../../lib/api.ts';
import { useStore } from '../../lib/store.ts';

export interface Absent {
  /** The message that named them. */
  messageId: string;
  channelId: string;
  agents: { id: string; name: string }[];
}

/** The agents `message` asked that were not there to hear it, or null when it asked none. */
export async function absentAgents(message: Message): Promise<Absent | null> {
  const { channels, channelMembers, users, currentUser } = useStore.getState();
  const kind = channels[message.channelId]?.kind;
  const members = channelMembers[message.channelId]?.userIds;
  // A direct message takes nobody new, and a guest may add nobody. Without the member
  // list there is nothing to say: the channel view has read it by the time you can write.
  if ((kind !== 'public' && kind !== 'private') || !members || currentUser?.role === 'guest') {
    return null;
  }
  const missing = message.mentionUserIds.filter(
    (id) => users[id]?.kind === 'bot' && !members.includes(id),
  );
  if (missing.length === 0) return null;

  const { agents } = await api.agents.list();
  const mine = agents.filter((agent) => missing.includes(agent.botUserId));
  return mine.length === 0
    ? null
    : {
        messageId: message.id,
        channelId: message.channelId,
        agents: mine.map((agent) => ({ id: agent.botUserId, name: agent.name })),
      };
}
