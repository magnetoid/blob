/** Who is in this channel, and what it is for.
 *
 * `GET /api/channels/:id/members` was already being called — for a count rendered next
 * to an icon, on a button that did nothing when pressed. `POST .../members` and
 * `PATCH /api/channels/:id` were called by nothing at all, so a channel's topic could
 * be set by typing `/topic` and its people could be added only by an admin, in a console
 * named after the server.
 *
 * Members are fetched when this opens rather than held in the store: the list is read
 * rarely, it is the kind of thing that goes stale quietly, and `member.joined` already
 * arrives on the socket for anyone who needs to react to it.
 */

import { useEffect, useMemo, useState } from 'react';
import type { ChannelWithState } from '@blob/shared';
import { api, ApiError } from '../../lib/api.ts';
import { useStore } from '../../lib/store.ts';
import { Avatar } from '../../components/Avatar.tsx';
import { Dialog } from '../../components/Dialog.tsx';
import { useFetch } from '../../lib/useFetch.ts';
import { byDisplayName } from '../../lib/format.ts';
import { keptFor } from '../../lib/retention.ts';

interface Props {
  channel: ChannelWithState;
  onClose: () => void;
  /** Hand the true count back: the header caches one, and adding somebody here is the
   *  one moment it is guaranteed to be wrong. */
  /** The ids, not their count: the header names people and agents separately. */
  onMembers: (userIds: string[]) => void;
}

export function ChannelDetails({ channel, onClose, onMembers }: Props) {

  const users = useStore((s) => s.users);
  const currentUser = useStore((s) => s.currentUser);
  const retention = useStore((s) => s.retention);

  const membershipVersion = useStore((s) => s.membershipVersion[channel.id] ?? 0);
  const [topic, setTopic] = useState(channel.topic ?? '');
  // What the channel is for, at more length than a topic line (M3 · B3) — Slack's
  // description, which a channel had a column for and nowhere to write.
  const [description, setDescription] = useState(channel.description ?? '');
  const [savingDescription, setSavingDescription] = useState(false);
  const [savingNudge, setSavingNudge] = useState(false);
  const [savingPosting, setSavingPosting] = useState(false);
  const [savingHold, setSavingHold] = useState(false);
  const [savingTopic, setSavingTopic] = useState(false);
  const [query, setQuery] = useState('');
  const [adding, setAdding] = useState<string | null>(null);
  // `refused` when the line is the answer to something done here — a topic, a person,
  // a setting the server turned down — which settles in; a list that failed to load
  // only fades in.
  const [error, setError] = useState<{ text: string; refused: boolean } | null>(null);

  const archived = channel.archivedAt !== null;
  const isAdmin = currentUser?.role === 'admin' || currentUser?.role === 'owner';
  const topicChanged = topic.trim() !== (channel.topic ?? '');
  const descriptionChanged = description.trim() !== (channel.description ?? '');

  const { data: memberIds, reload: reloadMembers } = useFetch(
    async (): Promise<string[]> => (await api.channels.members(channel.id)).userIds,
    [channel.id, membershipVersion],
    { onError: () => setError({ text: 'Could not load who is in here.', refused: false }) },
  );
  // The header behind this dialog caches a member list, and the moment it is guaranteed
  // to be wrong is when this dialog has just read the true one.
  useEffect(() => {
    if (memberIds) onMembers(memberIds);
  }, [memberIds, onMembers]);

  // The agents that would answer you and are not here yet, offered before anything is
  // typed: an agent hears a mention only where it is a member, and this is where somebody
  // wondering why theirs says nothing comes to look. The server's list, because somebody
  // else's own agent would join and stay silent.
  const mayAdd = !archived && currentUser?.role !== 'guest';
  const { data: askable } = useFetch(
    async (): Promise<string[]> =>
      mayAdd ? (await api.agents.list()).agents.map((agent) => agent.botUserId) : [],
    [mayAdd],
  );

  const members = useMemo(
    () =>
      (memberIds ?? [])
        .map((id) => users[id])
        .filter((user) => user !== undefined)
        .sort(byDisplayName),
    [memberIds, users],
  );

  // Anyone in the workspace who is not already here. Deactivated people are left out:
  // adding one would put a name in the list that can never read it.
  const candidates = useMemo(() => {
    const inHere = new Set(memberIds ?? []);
    const needle = query.trim().toLowerCase();
    if (!needle) {
      if (memberIds === null) return [];
      return (askable ?? [])
        .filter((id) => !inHere.has(id))
        .map((id) => users[id])
        .filter((user) => user !== undefined)
        .sort(byDisplayName);
    }
    return Object.values(users)
      .filter((user) => !user.deactivated && !inHere.has(user.id))
      .filter((user) => user.displayName.toLowerCase().includes(needle))
      .sort(byDisplayName)
      .slice(0, 6);
  }, [users, memberIds, query, askable]);

  async function saveTopic() {
    setSavingTopic(true);
    setError(null);
    try {
      // `channel.updated` comes back over the socket and the store applies it, so the
      // header behind this dialog changes without anything here writing to the store.
      await api.channels.update(channel.id, { topic: topic.trim() || null });
    } catch (err) {
      setError({
        text: err instanceof ApiError ? err.message : 'That topic did not save.',
        refused: true,
      });
    } finally {
      setSavingTopic(false);
    }
  }

  async function saveDescription() {
    setSavingDescription(true);
    setError(null);
    try {
      await api.channels.update(channel.id, { description: description.trim() || null });
    } catch (err) {
      setError({
        text: err instanceof ApiError ? err.message : 'That description did not save.',
        refused: true,
      });
    } finally {
      setSavingDescription(false);
    }
  }

  async function addPerson(userId: string) {
    setAdding(userId);
    setError(null);
    try {
      await api.channels.addMembers(channel.id, [userId]);
      // Re-read rather than guess: the list the server holds is the one the header
      // should show, and `member.joined` bumps the version too when it arrives.
      reloadMembers();
      setQuery('');
    } catch (err) {
      setError({
        text: err instanceof ApiError ? err.message : 'Could not add them.',
        refused: true,
      });
    } finally {
      setAdding(null);
    }
  }

  // The backdrop is presentational. It was role="button" tabIndex={0}, which put a tab
  // stop announced as a button in front of the dialog and answered Space by closing it.
  async function toggleNudge() {
    setSavingNudge(true);
    setError(null);
    try {
      await api.channels.update(channel.id, { nudgeUnanswered: !channel.nudgeUnanswered });
    } catch (err) {
      setError({
        text: err instanceof ApiError ? err.message : 'That setting did not save.',
        refused: true,
      });
    } finally {
      setSavingNudge(false);
    }
  }

  /** Who may post at the top level (M3 · B3). Admins only, like the server says. */
  async function setPosting(posting: 'everyone' | 'admins') {
    setSavingPosting(true);
    setError(null);
    try {
      await api.channels.update(channel.id, { posting });
    } catch (err) {
      setError({
        text: err instanceof ApiError ? err.message : 'That setting did not save.',
        refused: true,
      });
    } finally {
      setSavingPosting(false);
    }
  }

  /** Put this conversation on legal hold, or take it off (ADR 0039). An admin's; the
   *  server asks for a recent sign-in and tells the room, so the row redraws from that. */
  async function toggleHold() {
    setSavingHold(true);
    setError(null);
    try {
      await api.admin.holdConversation(channel.id, !channel.legalHoldAt);
    } catch (err) {
      setError({
        text: err instanceof ApiError ? err.message : 'The hold did not change.',
        refused: true,
      });
    } finally {
      setSavingHold(false);
    }
  }

  const kept = keptFor(retention, channel.legalHoldAt ?? null);

  // Clicking a backdrop is a pointer shortcut; the keyboard path is Escape, bound above.
  return (
    <Dialog label={`About #${channel.name}`} onClose={onClose}>
      <div className="dialog">
        <h2 className="dialog-title">#{channel.name}</h2>

        <label className="field">
          <span className="field-label">Topic</span>
          <input
            className="input"
            value={topic}
            disabled={archived}
            onChange={(event) => setTopic(event.target.value)}
            placeholder="What belongs in here?"
            maxLength={250}
          />
        </label>
        {topicChanged && !archived && (
          <div className="field-actions">
            <button className="btn" onClick={() => void saveTopic()} disabled={savingTopic}>
              {savingTopic ? 'Saving…' : 'Save topic'}
            </button>
            <button className="btn btn-ghost" onClick={() => setTopic(channel.topic ?? '')}>
              Cancel
            </button>
          </div>
        )}

        <label className="field">
          <span className="field-label">Description</span>
          <textarea
            className="input"
            rows={3}
            value={description}
            disabled={archived}
            onChange={(event) => setDescription(event.target.value)}
            placeholder="What is this channel for, and who should be in it?"
            maxLength={2000}
          />
        </label>
        {descriptionChanged && !archived && (
          <div className="field-actions">
            <button
              className="btn"
              onClick={() => void saveDescription()}
              disabled={savingDescription}
            >
              {savingDescription ? 'Saving…' : 'Save description'}
            </button>
            <button
              className="btn btn-ghost"
              onClick={() => setDescription(channel.description ?? '')}
            >
              Cancel
            </button>
          </div>
        )}

        {!archived && isAdmin && (
          <div className="pref-row">
            <div className="grow">
              <label className="pref-label" htmlFor="channel-posting">
                Who can post
              </label>
              <div className="pref-hint">
                Admins only makes this an announcement channel: everybody else replies in
                threads.
              </div>
            </div>
            <select
              id="channel-posting"
              className="input"
              value={channel.posting ?? 'everyone'}
              disabled={savingPosting}
              onChange={(event) =>
                void setPosting(event.target.value as 'everyone' | 'admins')
              }
            >
              <option value="everyone">Everyone</option>
              <option value="admins">Admins only</option>
            </select>
          </div>
        )}

        {!archived && (
          <div className="pref-row">
            <div className="grow">
              <div className="pref-label">Nudge unanswered questions</div>
              <div className="pref-hint">
                When a question here goes a day with no reply, no reaction and nobody else
                saying anything, remind the person who asked — only them, in Later.
              </div>
            </div>
            <button
              className="toggle"
              aria-pressed={channel.nudgeUnanswered}
              aria-label="Nudge unanswered questions"
              disabled={savingNudge}
              onClick={() => void toggleNudge()}
            >
              <span />
            </button>
          </div>
        )}

        {/* How long this conversation keeps things (ADR 0039): the workspace's rule, or
            the hold that suspends it here. An admin places or lifts the hold. */}
        {kept && (
          <div className="pref-row">
            <div className="grow">
              <div className="pref-label">History</div>
              <div className="pref-hint">{kept}</div>
            </div>
            {isAdmin && (
              <button
                className="toggle"
                aria-pressed={Boolean(channel.legalHoldAt)}
                aria-label="Legal hold"
                disabled={savingHold}
                onClick={() => void toggleHold()}
              >
                <span />
              </button>
            )}
          </div>
        )}

        {!archived && (
          <label className="field">
            <span className="field-label">Add a person or an agent</span>
            <input
              className="input"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Start typing a name"
            />
          </label>
        )}

        {candidates.length > 0 && (
          <div className="member-candidates">
            {candidates.map((person) => (
              <button
                key={person.id}
                className="member-row"
                disabled={adding !== null}
                onClick={() => void addPerson(person.id)}
              >
                <Avatar user={person} size="sm" />
                <span className="member-name">
                  {person.displayName}
                  {person.kind === 'bot' && <span className="muted"> agent</span>}
                </span>
                <span className="muted">{adding === person.id ? 'Adding…' : 'Add'}</span>
              </button>
            ))}
          </div>
        )}

        <h3 className="section-label" style={{ marginTop: 4 }}>
          {memberIds === null ? 'Members' : `${memberIds.length} in here`}
        </h3>
        <div className="member-list">
          {memberIds === null && <p className="muted">Loading…</p>}
          {members.map((person) => (
            <div key={person.id} className="member-row" role="listitem">
              <Avatar user={person} size="sm" />
              <span className="member-name">
                {person.displayName}
                {person.id === currentUser?.id && <span className="muted"> (you)</span>}
              </span>
              {/* Somebody's status could be set in Preferences and read nowhere. A
                  list of people is the first place it is worth anything. */}
              {(person.statusEmoji || person.statusText) && (
                <span className="muted member-status">
                  {[person.statusEmoji, person.statusText].filter(Boolean).join(' ')}
                </span>
              )}
              {person.kind === 'bot' && <span className="muted">app</span>}
            </div>
          ))}
        </div>

        {error && (
          <p className="error-text" data-refused={error.refused ? 'true' : undefined}>
            {error.text}
          </p>
        )}

        <div className="dialog-actions">
          <button className="btn" type="button" onClick={onClose}>
            Done
          </button>
        </div>
      </div>
    </Dialog>
  );
}
