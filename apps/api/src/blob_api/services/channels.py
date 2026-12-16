"""Channel membership and access.

`assert_channel_access` is the single authorization path for anything channel-scoped.
One helper means one place to audit and one place to test.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.visibility import VIEWER_IS_GUEST
from ..lib.errors import channel_gone, conflict, forbidden, not_found, unique_violation
from ..lib.ids import new_id
from ..schemas.base import require_iso
from ..schemas.models import BrowsableChannel, Channel, ChannelWithState
from . import seeded
from .serialize import channel_event, membership_event, to_channel, to_channel_with_state

#: Channels every new member joins automatically.
DEFAULT_CHANNELS = ("general", "random")

CHANNEL_STATE_SELECT = """
  SELECT c.id, c.kind, c.name, c.topic, c.description, c.created_by,
         c.archived_at, c.last_message_id, c.created_at, c.nudge_unanswered, c.posting,
         c.legal_hold_at,
         cm.notify_level, cm.is_starred, cm.joined_at,
         rs.last_read_message_id, rs.mention_count,
         CASE WHEN c.kind IN ('dm', 'group_dm')
              THEN (SELECT array_agg(m2.user_id) FROM channel_members m2
                     WHERE m2.channel_id = c.id)
              ELSE NULL END AS member_ids,
         w.id AS work_id
    FROM channels c
    LEFT JOIN channel_members cm ON cm.channel_id = c.id AND cm.user_id = :user_id
    LEFT JOIN read_states  rs ON rs.channel_id = c.id AND rs.user_id = :user_id
    LEFT JOIN work_items   w  ON w.channel_id = c.id
"""


async def list_for_user(
    session: AsyncSession, user_id: str, workspace_id: str
) -> list[ChannelWithState]:
    """Channels the user belongs to, plus public channels they could join."""
    rows = (
        await session.execute(
            text(
                CHANNEL_STATE_SELECT
                + f"""
                 WHERE c.workspace_id = :workspace_id
                   AND (cm.user_id IS NOT NULL
                        OR (c.kind = 'public' AND c.archived_at IS NULL
                            AND NOT {VIEWER_IS_GUEST}))
                 ORDER BY c.kind, lower(c.name) NULLS LAST, c.created_at
                """
            ),
            {"user_id": user_id, "workspace_id": workspace_id},
        )
    ).fetchall()
    return [to_channel_with_state(row) for row in rows]


async def browse(
    session: AsyncSession,
    user_id: str,
    workspace_id: str,
    *,
    query: str = "",
    include_archived: bool = False,
    limit: int = 200,
) -> list[BrowsableChannel]:
    """The channel directory: what exists, how busy it is, whether you are in it.

    Public channels only. A private channel the asker is not in must not appear here at
    all — its existence is private, which is the same reason opening one answers 404
    rather than 403. Private channels the asker *is* in are already in their sidebar, so
    listing them again would be noise rather than discovery.

    The member count is a grouped join rather than a correlated subquery per row, and it
    lives on this endpoint rather than in the sidebar's query so that a bootstrap does
    not pay for a number only this screen shows.
    """
    rows = (
        await session.execute(
            text(
                f"""
                SELECT c.id, c.name, c.topic, c.description, c.created_at,
                       c.archived_at,
                       COALESCE(counts.member_count, 0) AS member_count,
                       (mine.user_id IS NOT NULL) AS joined
                  FROM channels c
                  LEFT JOIN (
                        SELECT channel_id, COUNT(*) AS member_count
                          FROM channel_members
                         GROUP BY channel_id
                  ) counts ON counts.channel_id = c.id
                  LEFT JOIN channel_members mine
                         ON mine.channel_id = c.id AND mine.user_id = :user_id
                 WHERE c.workspace_id = :workspace_id
                   AND c.kind = 'public'
                   AND NOT {VIEWER_IS_GUEST}
                   AND (:include_archived OR c.archived_at IS NULL)
                   AND (
                        :query = ''
                        OR c.name ILIKE '%' || :query || '%'
                        OR COALESCE(c.description, '') ILIKE '%' || :query || '%'
                        OR COALESCE(c.topic, '') ILIKE '%' || :query || '%'
                   )
                 ORDER BY (mine.user_id IS NOT NULL) DESC,
                          COALESCE(counts.member_count, 0) DESC,
                          lower(c.name)
                 LIMIT :limit
                """
            ),
            {
                "user_id": user_id,
                "workspace_id": workspace_id,
                "query": query.strip(),
                "include_archived": include_archived,
                "limit": limit,
            },
        )
    ).fetchall()

    return [
        BrowsableChannel(
            id=str(row.id),
            name=row.name,
            topic=row.topic,
            description=row.description,
            created_at=require_iso(row.created_at),
            archived_at=require_iso(row.archived_at) if row.archived_at else None,
            member_count=row.member_count,
            joined=row.joined,
        )
        for row in rows
    ]


async def visible_to(
    session: AsyncSession, user_id: str, workspace_id: str, *, limit: int
) -> list[Channel]:
    """Channels this member can see: public ones, plus private ones they were let into —
    and for a guest, only the ones they were let into."""
    rows = (
        await session.execute(
            text(
                f"""
                SELECT c.*
                  FROM channels c
                  LEFT JOIN channel_members cm
                         ON cm.channel_id = c.id AND cm.user_id = :user_id
                 WHERE c.workspace_id = :ws
                   AND ((c.kind = 'public' AND NOT {VIEWER_IS_GUEST})
                        OR cm.user_id IS NOT NULL)
                   AND c.kind IN ('public', 'private')
                 ORDER BY c.name
                 LIMIT :limit
                """
            ),
            {"ws": workspace_id, "user_id": user_id, "limit": limit},
        )
    ).fetchall()
    return [to_channel(row) for row in rows]


async def id_by_name(session: AsyncSession, workspace_id: str, name: str, *, user_id: str) -> str:
    """The channel a #name means to this member.

    A private channel they are not in must not even resolve by name: answering "no such
    channel" for one they cannot see and a permission error for one they can is how a
    name gets confirmed — and any member can mint a bot token for themselves, so the
    rule has to hold on the app API and for an assistant as much as in the client.
    """
    row = (
        await session.execute(
            text(
                f"""
                SELECT c.id FROM channels c
                  LEFT JOIN channel_members cm
                         ON cm.channel_id = c.id AND cm.user_id = :user_id
                 WHERE c.workspace_id = :ws AND lower(c.name) = :name
                   AND ((c.kind = 'public' AND NOT {VIEWER_IS_GUEST})
                        OR cm.user_id IS NOT NULL)
                """
            ),
            {"ws": workspace_id, "name": name.lower(), "user_id": user_id},
        )
    ).fetchone()
    if row is None:
        raise not_found("There is no channel by that name.")
    return str(row.id)


async def update_settings(
    session: AsyncSession,
    channel_id: str,
    *,
    name: str | None,
    topic: str | None,
    description: str | None,
    nudge_unanswered: bool | None,
    given: set[str],
    posting: str | None = None,
) -> None:
    """The channel's own settings. Topic and description may be cleared, so for those
    "was it sent" (`given`) is what decides, not "is it None"."""
    await session.execute(
        text(
            """
            UPDATE channels
               SET name = COALESCE(:name, name),
                   topic = CASE WHEN :has_topic THEN :topic ELSE topic END,
                   description = CASE WHEN :has_description THEN :description
                                      ELSE description END,
                   nudge_unanswered = COALESCE(:nudge_unanswered, nudge_unanswered),
                   posting = COALESCE(:posting, posting)
             WHERE id = :id
            """
        ),
        {
            "id": channel_id,
            "name": name,
            "has_topic": "topic" in given,
            "topic": topic,
            "has_description": "description" in given,
            "description": description,
            "nudge_unanswered": nudge_unanswered,
            "posting": posting,
        },
    )


async def set_archived(session: AsyncSession, channel_id: str, *, archived: bool) -> None:
    await session.execute(
        text(f"UPDATE channels SET archived_at = {'now()' if archived else 'NULL'} WHERE id = :id"),
        {"id": channel_id},
    )


async def update_membership(
    session: AsyncSession,
    channel_id: str,
    user_id: str,
    *,
    notify_level: str | None,
    is_starred: bool | None,
) -> None:
    """One person's settings for a channel: how loud it is, and whether it is starred."""
    await session.execute(
        text(
            """
            UPDATE channel_members
               SET notify_level = COALESCE(:notify_level, notify_level),
                   is_starred   = COALESCE(:is_starred, is_starred)
             WHERE channel_id = :channel_id AND user_id = :user_id
            """
        ),
        {
            "channel_id": channel_id,
            "user_id": user_id,
            "notify_level": notify_level,
            "is_starred": is_starred,
        },
    )


async def get_for_user(
    session: AsyncSession, channel_id: str, user_id: str
) -> ChannelWithState | None:
    row = (
        await session.execute(
            text(CHANNEL_STATE_SELECT + " WHERE c.id = :channel_id"),
            {"user_id": user_id, "channel_id": channel_id},
        )
    ).fetchone()
    return to_channel_with_state(row) if row else None


@dataclass(slots=True)
class ChannelAccess:
    channel_id: str
    kind: Literal["public", "private", "dm", "group_dm"]
    workspace_id: str
    is_member: bool
    archived: bool


async def assert_channel_access(
    session: AsyncSession,
    user_id: str,
    channel_id: str,
    *,
    require_member: bool = False,
    require_writable: bool = False,
) -> ChannelAccess:
    """Authorize a user against a channel.

    Private channels and DMs report 404 rather than 403 to non-members — their very
    existence is private.
    """
    row = (
        await session.execute(
            text(
                """
                SELECT c.id, c.kind, c.workspace_id, c.archived_at, cm.user_id AS member,
                       u.role AS viewer_role
                  FROM channels c
                  -- Scoped by the caller's own workspace, and joined rather than passed
                  -- in so that no call site can forget it. Without this a channel is
                  -- found by id alone, and `is_public` then grants a read to anyone on
                  -- the server — including someone whose account is in another
                  -- workspace entirely. Unreachable while a server held one workspace;
                  -- a cross-tenant read the moment it held two.
                  JOIN users u ON u.id = :user_id AND u.workspace_id = c.workspace_id
                  LEFT JOIN channel_members cm
                         ON cm.channel_id = c.id AND cm.user_id = :user_id
                 WHERE c.id = :channel_id
                """
            ),
            {"user_id": user_id, "channel_id": channel_id},
        )
    ).fetchone()

    if row is None:
        raise channel_gone()

    is_member = row.member is not None
    # Public to the workspace's members; to a guest, a channel they have not joined is as
    # private as any other (ADR 0034) — 404, so its name is not confirmed either.
    is_public = row.kind == "public" and row.viewer_role != "guest"

    if not is_member and not is_public:
        raise channel_gone()
    if not is_member and require_member:
        raise forbidden("Join the channel first.")
    if require_writable and row.archived_at is not None:
        raise forbidden("This channel is archived and read-only.")

    return ChannelAccess(
        channel_id=row.id,
        kind=row.kind,
        workspace_id=row.workspace_id,
        is_member=is_member,
        archived=row.archived_at is not None,
    )


async def member_ids(session: AsyncSession, channel_id: str) -> list[str]:
    rows = (
        await session.execute(
            text("SELECT user_id FROM channel_members WHERE channel_id = :channel_id"),
            {"channel_id": channel_id},
        )
    ).fetchall()
    return [row.user_id for row in rows]


async def add_members(session: AsyncSession, channel_id: str, user_ids: list[str]) -> None:
    """Put people in a channel, refusing anybody who is not in its workspace.

    The check is here rather than at the six call sites, and it is derived from the
    *channel's* workspace inside the query rather than passed in — because a parameter is
    something a call site can forget, which is the reasoning `assert_channel_access` was
    rewritten around after it let one workspace read another's public channels by id.

    Without it this was `INSERT ... SELECT unnest(:user_ids)` with two independent foreign
    keys and no composite constraint, so any member of any channel could plant a `users`
    row from another workspace. `users.id` is a global primary key, so the FK was
    satisfied. That row is not cosmetic: the after-commit broadcast subscribes every live
    socket of the planted id to the channel, and `_by_channel` delivery does not consult
    a connection's workspace — so every message, edit, reaction and typing frame in a
    *private* channel would have been written to a socket signed into another tenant, and
    `ws.py` re-armed it on each reconnect from the same unscoped query.

    `POST /api/dms` two handlers away in `routers/channels` had this exact check all
    along, which is what makes the omission an omission rather than a policy.
    """
    if not user_ids:
        return
    wanted = list(dict.fromkeys(user_ids))
    valid = (
        await session.execute(
            text(
                """
                SELECT count(*)::int AS count
                  FROM users u
                  JOIN channels c ON c.id = :channel_id
                 WHERE u.id = ANY(cast(:user_ids AS uuid[]))
                   AND u.workspace_id = c.workspace_id
                   AND u.deactivated_at IS NULL
                """
            ),
            {"channel_id": channel_id, "user_ids": wanted},
        )
    ).fetchone()
    if (valid.count if valid else 0) != len(wanted):
        # 404 and the same words `open_dm` uses: whether that account exists somewhere
        # else on this server is not the caller's business.
        raise not_found("One of those people is unavailable.")

    await session.execute(
        text(
            """
            INSERT INTO channel_members (channel_id, user_id)
            SELECT :channel_id, unnest(cast(:user_ids AS uuid[]))
            ON CONFLICT DO NOTHING
            """
        ),
        {"channel_id": channel_id, "user_ids": user_ids},
    )
    # A fresh member starts with a clean slate rather than every message unread.
    await session.execute(
        text(
            """
            INSERT INTO read_states (user_id, channel_id, last_read_message_id)
            SELECT unnest(cast(:user_ids AS uuid[])), :channel_id,
                   (SELECT last_message_id FROM channels WHERE id = :channel_id)
            ON CONFLICT DO NOTHING
            """
        ),
        {"channel_id": channel_id, "user_ids": user_ids},
    )


async def create_channel(
    session: AsyncSession,
    *,
    workspace_id: str,
    created_by: str,
    name: str,
    kind: str,
    topic: str | None = None,
    description: str | None = None,
    extra_member_ids: list[str] | None = None,
) -> str:
    channel_id = new_id()
    members = list(dict.fromkeys([created_by, *(extra_member_ids or [])]))

    try:
        await session.execute(
            text(
                """
                INSERT INTO channels
                  (id, workspace_id, kind, name, topic, description, created_by)
                VALUES (:id, :workspace_id, :kind, :name, :topic, :description, :created_by)
                """
            ),
            {
                "id": channel_id,
                "workspace_id": workspace_id,
                "kind": kind,
                "name": name,
                "topic": topic,
                "description": description,
                "created_by": created_by,
            },
        )
    except Exception as exc:
        if unique_violation(exc):
            raise conflict(f"#{name} already exists.", "channel_exists") from exc
        raise

    await add_members(session, channel_id, members)

    if kind == "public":
        # The resident agent — the seeded one, with the workspace's switch on — joins this
        # one now, not at the next restart.
        # Membership is what a mention needs: a bot that is not in the room is
        # refused by `assert_channel_access(require_member=True)` and the mention is
        # dropped with no message, no error and no run row — so an agent that was put
        # everywhere at seeding and into nothing founded since answers in the old rooms
        # and is silently deaf in the new ones. Public only: a private channel's
        # membership is the members' call, and `janus_agent.join_public_channels`
        # draws the same line at seeding.
        residents = await _agents_in_every_public_channel(session, workspace_id)
        if joining := [user_id for user_id in residents if user_id not in members]:
            await add_members(session, channel_id, joining)
    return channel_id


async def _agents_in_every_public_channel(session: AsyncSession, workspace_id: str) -> list[str]:
    """The seeded agent, when it is flagged `in_every_public_channel` — see `db/models`.

    **Identity as well as the flag.** The flag is the workspace's switch and the routes
    that set it refuse anything but the seeded row, but nothing takes it *away* when a row
    stops being that agent: `registry.set_owner` writes `owner_user_id` and no more, so an
    admin handing Janus to a person on the app page leaves the flag standing on a row that
    is now theirs. On the flag alone this walked the bot into every channel founded
    afterwards while the console drew the switch off and said a person's own agent is not
    the workspace's to place. Migration 0039 is where the property is written down — the
    flag belongs to the rows the seeders own, by the identity the seeders use.

    Not filtered on the plugin's `status`, on purpose. A disabled agent joins and stays
    quiet; filter it out and the channels founded while it was off are the rooms it is
    deaf in once it is enabled again — the hole this exists to close, reopened by the
    off switch. A retired one is excluded by its bot's `deactivated_at`, which
    `uninstall` sets and nothing unsets.
    """
    rows = (
        await session.execute(
            text(
                f"""
                SELECT u.id FROM users u
                  JOIN plugins p ON p.id = u.bot_plugin_id
                 WHERE u.workspace_id = :ws
                   AND u.kind = 'bot'
                   AND u.deactivated_at IS NULL
                   AND p.in_every_public_channel
                   AND {seeded.SEEDED_AGENT}
                 ORDER BY u.id
                """
            ),
            {"ws": workspace_id},
        )
    ).fetchall()
    return [str(row.id) for row in rows]


async def join(session: AsyncSession, channel_id: str, user_id: str) -> None:
    await add_members(session, channel_id, [user_id])


async def leave(session: AsyncSession, channel_id: str, user_id: str) -> None:
    await session.execute(
        text("DELETE FROM channel_members WHERE channel_id = :channel_id AND user_id = :user_id"),
        {"channel_id": channel_id, "user_id": user_id},
    )


async def announce_membership(
    session: AsyncSession,
    after: Any,
    *,
    workspace_id: str,
    channel_id: str,
    bot_id: str,
    joined: bool,
) -> None:
    """Tell the channel an app or agent was just put into it, or taken out.

    What `POST /channels/{id}/members` says of a person. Without it the member list, the
    header's count and who `@` offers first stayed as they were until each client happened
    to reload — so somebody who had just added their agent was told it was not there.

    For a bot alone: a person who joins also has open sockets to subscribe and a sidebar
    waiting for the channel, and a bot has neither.
    """
    # Imported here rather than at module scope: both reach back into services.
    from ..lib.queue import enqueue, fire_and_forget
    from ..plugins import events as plugin_events
    from ..realtime import hub

    event = "member.joined" if joined else "member.left"
    await plugin_events.emit(
        session,
        workspace_id=workspace_id,
        event=event,
        channel_id=channel_id,
        payload={"channelId": channel_id, "userId": bot_id},
    )

    def broadcast() -> None:
        hub.to_channel(channel_id, {"t": event, "channelId": channel_id, "userId": bot_id})
        fire_and_forget(enqueue("deliver_plugin_events"))

    after.add(broadcast)


def dm_key(user_ids: list[str]) -> str:
    """DMs are addressed by their member set, so opening one twice returns one channel."""
    sorted_ids = sorted(set(user_ids))
    return hashlib.sha256(":".join(sorted_ids).encode()).hexdigest()[:32]


async def find_or_create_dm(
    session: AsyncSession, workspace_id: str, user_ids: list[str]
) -> tuple[str, bool]:
    members = sorted(set(user_ids))
    key = dm_key(members)
    kind = "group_dm" if len(members) > 2 else "dm"

    existing = (
        await session.execute(
            text("SELECT id FROM channels WHERE workspace_id = :ws AND dm_key = :key"),
            {"ws": workspace_id, "key": key},
        )
    ).fetchone()
    if existing:
        return existing.id, False

    channel_id = new_id()
    inserted = (
        await session.execute(
            text(
                """
                INSERT INTO channels (id, workspace_id, kind, dm_key, created_by)
                VALUES (:id, :ws, :kind, :key, :created_by)
                ON CONFLICT (workspace_id, dm_key) WHERE dm_key IS NOT NULL DO NOTHING
                RETURNING id
                """
            ),
            {
                "id": channel_id,
                "ws": workspace_id,
                "kind": kind,
                "key": key,
                "created_by": members[0],
            },
        )
    ).fetchone()

    if inserted is None:
        # Another request won the race between our SELECT and our INSERT. Resolve the
        # winner *before* touching membership: adding members to the id we minted —
        # which the old code did — hit a channel row that does not exist, and surfaced
        # to the person as a baffling "One of those people is unavailable."
        row = (
            await session.execute(
                text("SELECT id FROM channels WHERE workspace_id = :ws AND dm_key = :key"),
                {"ws": workspace_id, "key": key},
            )
        ).fetchone()
        if row is None:
            # The winner rolled back after beating us; the field is clear again.
            return await find_or_create_dm(session, workspace_id, user_ids)
        return row.id, False

    await add_members(session, channel_id, members)
    return channel_id, True


def announce_created(
    after: Any,
    channel: Channel,
    *,
    channel_id: str,
    members: list[str],
    views: dict[str, ChannelWithState | None],
    workspace_id: str | None,
) -> None:
    """Tell the people concerned that a channel now exists, past COMMIT.

    Two frames, on purpose. The room gets the channel: to the whole workspace when it
    is public (`workspace_id`), else to its members. Then each member alone gets their
    own standing in it — a public channel's arrival reaches the whole workspace and
    almost nobody there is in it, so the membership half cannot ride the same frame.
    `tests/test_channel_events.py` pins the split. Existing sockets are subscribed
    wherever they are held, because the create may have landed on a sibling process.
    """
    from ..lib.queue import enqueue, fire_and_forget
    from ..realtime import hub

    def broadcast() -> None:
        if workspace_id is not None:
            hub.to_workspace(workspace_id, channel_event("channel.created", channel))
        else:
            hub.to_users(members, channel_event("channel.created", channel))
        for member_id, view in views.items():
            if view is not None:
                hub.to_users([member_id], membership_event(view))
        hub.subscribe_users(members, [channel_id])
        fire_and_forget(enqueue("deliver_plugin_events"))

    after.add(broadcast)
