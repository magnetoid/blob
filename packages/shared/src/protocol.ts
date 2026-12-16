/**
 * WebSocket protocol.
 *
 * The socket only *delivers* events — every write goes through REST, so a socket
 * outage degrades to "no live updates" rather than to data loss, and the client
 * can always resync over HTTP. See "The read path for live updates" in CLAUDE.md.
 */

import type {
  AgentRunCard,
  AgentRunStatus,
  AgentRunView,
  AgentTaskStatus,
  Call,
  CallSettings,
  Channel,
  ChannelWithState,
  Message,
  NotifyLevel,
  PresenceState,
  User,
  UserGroup,
} from './types.ts';

/** Frames the server sends. */
export type ServerEvent =
  | { t: 'hello'; userId: string; serverTime: string }
  | { t: 'pong' }
  | { t: 'message.new'; message: Message }
  | { t: 'message.updated'; message: Message }
  | { t: 'message.deleted'; id: string; channelId: string; threadRootId: string | null }
  /**
   * Retention removed or changed messages in this conversation, up to and including
   * `through` (ADR 0039). One frame per conversation per batch rather than one per message;
   * a client holding history that far back refetches it. `lastMessageId` is present when
   * the conversation's newest message was among them: the newest one history still shows.
   */
  | { t: 'history.trimmed'; channelId: string; through: string; lastMessageId?: string | null }
  | {
      t: 'reaction.added' | 'reaction.removed';
      messageId: string;
      channelId: string;
      /** The thread the message is in, so the store touches one thread list, not all. */
      threadRootId: string | null;
      emoji: string;
      userId: string;
    }
  | {
      t: 'thread.updated';
      rootId: string;
      channelId: string;
      replyCount: number;
      replyUserIds: string[];
      lastReplyAt: string | null;
    }
  /** What the channel *is*, and the same for everybody in it. Your own membership,
   *  unread flag and read cursor never ride a shared payload — `channel.membership`
   *  carries those, to you alone. */
  | { t: 'channel.created' | 'channel.updated'; channel: Channel }
  | { t: 'channel.archived'; channelId: string }
  /** Per-viewer: your standing in one channel. */
  | {
      t: 'channel.membership';
      channelId: string;
      membership: ChannelWithState['membership'];
      hasUnread: boolean;
      mentionCount: number;
      lastReadMessageId: string | null;
    }
  | { t: 'member.joined' | 'member.left'; channelId: string; userId: string }
  | { t: 'typing'; channelId: string; userId: string; threadRootId: string | null }
  | { t: 'presence'; userId: string; state: PresenceState }
  | { t: 'user.updated'; user: User }
  | { t: 'group.upserted'; group: UserGroup }
  | { t: 'group.deleted'; groupId: string }
  /** Per-viewer: whether *you* are in it, which cannot ride a shared payload. */
  | { t: 'group.membership'; groupId: string; isMember: boolean }
  | {
      t: 'read_state.updated';
      channelId: string;
      lastReadMessageId: string | null;
      mentionCount: number;
    }
  /** One of your drafts changed on another of your devices (ADR 0037) — yours alone; an
   * empty body means it is gone. */
  | {
      t: 'draft.updated';
      channelId: string;
      threadRootId: string | null;
      body: string;
      updatedAt: string;
      /** The tab that saved it, so that tab can ignore its own save coming back; null
       * when the server cleared it because the message was sent. */
      device: string | null;
    }
  /** A reminder you set came due — yours alone, on every device you have open. */
  | { t: 'reminder.due'; messageId: string; channelId: string; note: string | null }
  /** An agent began answering — the card that follows renders under its trigger. */
  | {
      /** The work behind a channel changed: an artifact landed, or it finished. The
       * client refetches; the frame carries only what decides whether to. */
      t: 'work.updated';
      workId: string;
      channelId: string;
      status: 'open' | 'done';
      artifactCount: number;
    }
  /** A task here was created or changed — by a person, an app, or the agent run it was
   * handed to. The thread panel refetches its tasks, so the frame carries only what
   * decides whether to. */
  | {
      t: 'task.updated';
      taskId: string;
      channelId: string;
      threadRootId: string | null;
      status: AgentTaskStatus;
    }
  | { t: 'agent_run.started'; run: AgentRunView }
  /** Throttled snapshots of the live card — whole each time, so a reconnect needs no replay. */
  | { t: 'agent_run.updated'; runId: string; channelId: string; card: AgentRunCard }
  | {
      t: 'agent_run.finished';
      runId: string;
      channelId: string;
      status: AgentRunStatus;
      error: string | null;
      postCount: number;
    }
  | { t: 'call.started'; call: Call }
  | { t: 'call.updated'; callId: string; participantIds: string[] }
  | { t: 'call.ended'; callId: string }
  | { t: 'calls.settings'; settings: CallSettings }
  | { t: 'error'; code: string; message: string };

/** Frames the client sends. */
export type ClientFrame =
  | { t: 'ping' }
  /** Replaces this connection's presence subscription set (Slack's presence_sub). */
  | { t: 'presence.sub'; userIds: string[] }
  | { t: 'typing'; channelId: string; threadRootId?: string | null }
  /** Which channel the user is looking at — used to suppress redundant pushes. */
  | { t: 'channel.focus'; channelId: string | null };

/** The error of a run whose agent dials in and was not there to take it. The card says it in
 * its own words and offers the agent's owner the way to connect it again. */
export const AGENT_NOT_CONNECTED = 'that agent is not connected right now';

export const WS_PATH = '/ws';
/** Client heartbeat interval; the server drops a connection after 2 missed beats. */
export const HEARTBEAT_MS = 25_000;
/** Typing indicator lifetime, matched by the Redis key TTL. */
export const TYPING_TTL_MS = 5_000;
/** A client may send at most one typing frame per this interval. */
export const TYPING_THROTTLE_MS = 3_000;

/** Response to GET /api/sync — the reconnect delta. */
export interface SyncResponse {
  /** Channels where the gap was too large to replay; refetch their tail. */
  resyncChannelIds: string[];
  messages: Message[];
  channels: ChannelWithState[];
  readStates: {
    channelId: string;
    lastReadMessageId: string | null;
    mentionCount: number;
  }[];
}

/** Above this many missed messages in one channel we tell the client to refetch. */
export const MAX_REPLAY_PER_CHANNEL = 200;

export interface ChannelUpdatePayload {
  name?: string;
  topic?: string | null;
  description?: string | null;
}

export interface MembershipUpdatePayload {
  notifyLevel?: NotifyLevel;
  isStarred?: boolean;
}

export type { Channel };
