"""Response models — the shapes `packages/shared/src/types.ts` describes."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, field_validator

from ..lib.ids import IdParam
from .base import CamelModel

UserRole = Literal["member", "admin", "owner", "guest"]
UserKind = Literal["human", "bot"]
ChannelKind = Literal["public", "private", "dm", "group_dm"]
NotifyLevel = Literal["all", "mentions", "none"]
MessageKind = Literal["user", "system", "bot"]
PresenceState = Literal["active", "away", "offline"]
AgentTaskStatus = Literal["todo", "in_progress", "blocked", "done", "cancelled"]
AgentTaskPriority = Literal["low", "medium", "high", "critical"]
#: How often a scheduled message repeats. None is the schedule that happens once.
ScheduleRepeat = Literal["daily", "weekdays", "weekly"]


class QuietHours(CamelModel):
    """When not to interrupt somebody.

    A shape rather than a bare dict, because this is read by the notify job on every
    message for every recipient, and a value it cannot handle takes the whole job down
    — not just that person's notification, but everyone's in the channel. It was
    `dict[str, Any]`, so `{"enabled": true, "startHour": "nine"}` was stored happily and
    then raised `ValueError` inside `is_snoozed` for every message thereafter. Any member
    could switch off their team's notifications by saving their own preferences once.

    The hours are bounded to a real clock and the days to a real week, so the values that
    reach `int()` and the weekday comparison cannot be anything else.
    """

    enabled: bool = False
    #: Local hour the working window opens; quiet hours are *outside* [start, end).
    start_hour: int = Field(default=9, ge=0, le=23)
    end_hour: int = Field(default=18, ge=0, le=23)
    #: Sunday=0, matching JavaScript's getDay(), which is what the client sends.
    days: list[int] = Field(default_factory=list)

    @field_validator("days")
    @classmethod
    def _real_days(cls, value: list[int]) -> list[int]:
        if any(day < 0 or day > 6 for day in value):
            raise ValueError("A day of the week is 0 (Sunday) through 6.")
        return value


class SidebarSection(CamelModel):
    """A section of your own in the channel list — Slack's "Clients" or "Launch" (M3 · B3).
    Yours alone and synced with your preferences: nobody else's list changes."""

    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=40)
    #: Channels and direct messages, each in at most one section.
    channel_ids: list[Annotated[str, Field(max_length=64)]] = Field(default_factory=list)
    collapsed: bool = False


class UserPrefs(CamelModel):
    theme: Literal["light", "dark", "system"] = "system"
    density: Literal["comfortable", "compact", "airy"] = "comfortable"
    #: Which named theme fills each side; `theme` still decides which side applies.
    theme_light: str = "paper"
    theme_dark: str = "midnight"
    #: Words that trigger a notification anywhere in the workspace.
    keywords: list[str] = Field(default_factory=list)
    #: Quiet hours; notifications are suppressed outside [start, end) local time.
    dnd: QuietHours | None = None
    #: Manual snooze until this ISO timestamp.
    snooze_until: str | None = None
    #: Be reminded when a question of mine goes a day without an answer, in channels
    #: that nudge. Default on: it is private, cheap and about my own message.
    nudges: bool = True
    enter_to_send: bool = True
    language: str | None = None
    auto_translate: bool = False
    #: Email about what was addressed to you while you had no Blob open — a DM, a
    #: mention, a reply in a thread you follow — at most once per window (ADR 0036).
    #: Slack's default, because it is the one people expect.
    email_when_away: Literal["quarter_hour", "hourly", "off"] = "quarter_hour"
    #: Your own sections in the channel list, in the order they show (M3 · B3).
    sidebar_sections: list[SidebarSection] = Field(default_factory=list)


DEFAULT_PREFS = UserPrefs()


class User(CamelModel):
    """Public shape of a user. Never includes password_hash or another user's email."""

    id: str
    kind: UserKind = "human"
    display_name: str
    full_name: str | None = None
    title: str | None = None
    avatar_url: str | None = None
    timezone: str = "UTC"
    role: UserRole = "member"
    status_emoji: str | None = None
    status_text: str | None = None
    status_expires_at: str | None = None
    deactivated: bool = False
    #: An agent whose app is switched off. False for every person, and for an agent that
    #: is installed and enabled. Distinct from `deactivated`, which is retirement:
    #: deactivating a bot releases its handle, so a disabled agent would lose its name to
    #: whoever claimed it next — which is why this is its own field and not that one.
    agent_disabled: bool = False
    #: The workspace's resident agent — the one Blob seeded, in every public channel and
    #: addressed by its DM. What the home view's ask box targets: any other bot may be
    #: somebody's own agent or an app that is not in #general, and a mention there is
    #: dropped with no reply and no error. Only the roster computes it, like the field
    #: above; everywhere else False is the truthful default.
    agent_resident: bool = False
    #: Somebody an import brought over who has not been invited yet (ADR 0042): a name on
    #: old messages, deactivated, and theirs to claim through an invitation to its address.
    placeholder: bool = False


class CurrentUser(User):
    """The signed-in user sees more of themselves than of others."""

    email: str
    prefs: UserPrefs
    #: Whether this person administers the server — their address is in
    #: `instance_admins` — which `role` cannot say: a role belongs to one workspace, and
    #: this is a fact about the person across all of them. The admin console draws the
    #: server's own pages by it, mirroring `require_instance_admin`. No default, so that
    #: nothing serialises a person without asking.
    is_instance_admin: bool


class Workspace(CamelModel):
    id: str
    name: str
    slug: str
    created_at: str


class Channel(CamelModel):
    id: str
    kind: ChannelKind
    #: null for DMs — clients render the other member's name instead.
    name: str | None = None
    topic: str | None = None
    description: str | None = None
    created_by: str | None = None
    archived_at: str | None = None
    last_message_id: str | None = None
    created_at: str
    #: Present only for dm / group_dm.
    member_ids: list[str] | None = None
    #: Set when this channel is a work channel (ADR 0014): the assignment's id.
    work_id: str | None = None
    #: The room's switch for nudging whoever asked a question nobody answered (ADR 0015).
    nudge_unanswered: bool = False
    #: Who may post at the top level: everyone, or the workspace's admins — an
    #: announcement channel, where everybody else replies in threads (M3 · B3).
    posting: Literal["everyone", "admins"] = "everyone"
    #: On legal hold since (ADR 0039): kept past the workspace's retention. Shown to the
    #: people in it — a hold on a conversation is not a secret from them.
    legal_hold_at: str | None = None


class BrowsableChannel(CamelModel):
    """A public channel as the directory lists it.

    Deliberately not `ChannelWithState`: the directory answers a different question —
    "what is there, how busy is it, am I in it" — and folding a member count into the
    sidebar's own query would make every bootstrap pay for a number only this screen
    shows.
    """

    id: str
    name: str | None = None
    topic: str | None = None
    description: str | None = None
    created_at: str
    archived_at: str | None = None
    member_count: int
    joined: bool


class ScheduledMessage(CamelModel):
    """A message waiting to be sent. Only ever the author's own."""

    id: str
    channel_id: str
    body: str
    thread_root_id: str | None = None
    send_at: str
    created_at: str
    #: Why it did not go, when it did not go.
    last_error: str | None = None
    #: None is the schedule that happens once.
    repeat: ScheduleRepeat | None = None
    #: When a repeating one last went out. `sendAt` is always the *next* occurrence, so
    #: without this a recurring row gives the client no way to say "sent, and again on
    #: Monday".
    last_sent_at: str | None = None


class Membership(CamelModel):
    notify_level: NotifyLevel
    is_starred: bool
    joined_at: str


class ChannelWithState(Channel):
    """A channel as it appears in the sidebar, with this user's own state folded in."""

    membership: Membership | None = None
    has_unread: bool = False
    mention_count: int = 0
    last_read_message_id: str | None = None


class Attachment(CamelModel):
    id: str
    filename: str
    mime: str
    size_bytes: int
    width: int | None = None
    height: int | None = None
    url: str
    thumb_url: str | None = None
    #: 'voice' is a recording made in the composer. Its transcript is the message body.
    kind: Literal["file", "voice"] = "file"
    duration_ms: int | None = None
    #: 64-100 peaks, 0-255, for drawing the bars without fetching the audio.
    waveform: list[int] | None = None
    transcript_status: Literal["none", "pending", "done", "failed"] = "none"
    transcript_provider: str | None = None


class Reaction(CamelModel):
    emoji: str
    #: Users who reacted, in the order they reacted.
    user_ids: list[str]


class LinkPreview(CamelModel):
    url: str
    title: str | None = None
    description: str | None = None
    #: Blob's own copy of the page's picture (`/api/messages/{id}/preview-image`), never
    #: the page's address for it: a reader's browser fetching it there would tell a third
    #: party who read the message (M3 · B3).
    image_url: str | None = None
    #: The picture's size, so the row is the right height before its bytes arrive.
    image_width: int | None = None
    image_height: int | None = None
    site_name: str | None = None


class PollOption(CamelModel):
    id: str
    text: str
    count: int = 0
    #: Who chose it, oldest first — None for an anonymous poll, which never says.
    voter_ids: list[str] | None = None


class Poll(CamelModel):
    """The poll a message asks (ADR 0041), the same for every reader. Its question is the
    message's body."""

    options: list[PollOption]
    multiple: bool = False
    anonymous: bool = False
    #: How many people have chosen anything.
    voters: int = 0
    closed_at: str | None = None


class Message(CamelModel):
    id: str
    channel_id: str
    author_id: str | None = None
    kind: MessageKind = "user"
    body: str = ""
    thread_root_id: str | None = None
    also_in_channel: bool = False
    reply_count: int = 0
    reply_user_ids: list[str] = Field(default_factory=list)
    last_reply_at: str | None = None
    mention_user_ids: list[str] = Field(default_factory=list)
    #: Groups this message named, kept as groups — never flattened into the line
    #: above, which means "people this message named directly".
    mention_group_ids: list[str] = Field(default_factory=list)
    mentions_everyone: bool = False
    client_msg_id: str
    edited_at: str | None = None
    deleted_at: str | None = None
    pinned_at: str | None = None
    #: The standing decision this message is the source of (M2 · A8), or None.
    decision_id: str | None = None
    created_at: str
    reactions: list[Reaction] = Field(default_factory=list)
    attachments: list[Attachment] = Field(default_factory=list)
    #: Structured content beside `body`, which stays the plain-text fallback.
    blocks: list[dict[str, Any]] | None = None
    #: Which app posted this, when one did.
    plugin_id: str | None = None
    link_preview: LinkPreview | None = None
    #: Files the workspace's retention took from this message, which kept its words
    #: (ADR 0039) — so a reader sees that something was there.
    files_removed: int = 0
    #: The poll this message asks, when it is one (ADR 0041).
    poll: Poll | None = None


class CustomEmoji(CamelModel):
    name: str
    url: str


class CommandSpec(CamelModel):
    """One slash command, as the composer's autocomplete needs to describe it.

    Sent on bootstrap rather than hardcoded in the client, because the server owns the
    command namespace — which is what lets an app-provided command appear in the
    autocomplete without the client learning anything about it.
    """

    name: str
    usage: str
    summary: str


class ThemeSummary(CamelModel):
    """A theme as every caller sees it.

    Named for the bootstrap payload it was written for, and identical to
    `services/themes.Theme` since that model stopped carrying a `created_at` nobody
    read. The two are one shape; keeping two names for it is the next tidy-up, and it
    is a rename across the theme editor rather than anything this file decides.
    """

    id: str
    slug: str
    name: str
    mode: Literal["light", "dark"]
    tokens: dict[str, str]
    is_preset: bool
    is_enabled: bool


class ThreadSummaryDecision(CamelModel):
    text: str
    message_id: str | None = None


class ThreadSummaryActionItem(CamelModel):
    text: str
    assignee_user_id: str | None = None
    source_message_id: str | None = None


class ThreadSummaryOpenQuestion(CamelModel):
    """A question the thread never answered, pointing at the message that asked it.

    Was a bare string. It carries the message so the client can jump to it and so a
    nudge can find who asked; rows written before this shape are strings and are read
    back as `{text}` with nothing to point at.
    """

    text: str
    message_id: str | None = None
    asked_by_user_id: str | None = None


class ThreadSummary(CamelModel):
    id: str
    channel_id: str
    thread_root_id: str
    created_by: str | None = None
    #: `heuristic-v1` for the keyword scan, `llm:<model>` for a model-written summary.
    #: The client shows which, because the two deserve different amounts of trust.
    provider: str
    overview: str
    decisions: list[ThreadSummaryDecision] = Field(default_factory=list)
    action_items: list[ThreadSummaryActionItem] = Field(default_factory=list)
    open_questions: list[ThreadSummaryOpenQuestion] = Field(default_factory=list)
    participant_ids: list[str] = Field(default_factory=list)
    message_count: int = 0
    created_at: str
    updated_at: str


class AgentTask(CamelModel):
    id: str
    channel_id: str
    thread_root_id: str | None = None
    created_by: str | None = None
    assignee_user_id: str | None = None
    assignee_kind: UserKind | None = None
    summary_id: str | None = None
    title: str
    instructions: str = ""
    status: AgentTaskStatus = "todo"
    priority: AgentTaskPriority = "medium"
    due_at: str | None = None
    completed_at: str | None = None
    outcome: str | None = None
    external_ref: dict[str, str] = Field(default_factory=dict)
    #: The message that handed this task to its agent, which is also the chain its run
    #: is on (ADR 0023). None for a person's task, and once it has changed hands since.
    dispatch_message_id: str | None = None
    created_at: str
    updated_at: str


class AgentNote(CamelModel):
    """A note an agent kept (M2 · A8), for somebody to read, reword or remove: a person their
    own, an admin a conversation's — the same split as `AgentMemory`."""

    id: str
    plugin_id: str
    agent_name: str
    channel_id: str
    channel_name: str | None = None
    channel_kind: str
    body: str
    updated_at: str


class AgentMemory(CamelModel):
    """What an agent remembers of one conversation, for somebody to see and clear: a
    person their own (an owned agent's per-person memory), an admin a conversation's."""

    id: str
    plugin_id: str
    agent_name: str
    channel_id: str
    channel_name: str | None = None
    channel_kind: str
    #: Remembered of a thread rather than of the channel as a whole.
    in_thread: bool
    updated_at: str
    #: Bytes of JSON as stored.
    size: int
    #: The start of it, as JSON text.
    preview: str


class MessageTranslation(CamelModel):
    id: str
    message_id: str
    requested_by: str | None = None
    provider: str
    source_language: str | None = None
    target_language: str
    translated_text: str
    cached: bool = False
    created_at: str
    updated_at: str


class UserGroup(CamelModel):
    """A named set of people, mentionable as one handle."""

    id: str
    handle: str
    name: str
    description: str | None = None
    member_count: int = 0


class Bootstrap(CamelModel):
    """Everything the client needs on boot, in one round trip."""

    workspace: Workspace
    user: CurrentUser
    users: list[User]
    channels: list[ChannelWithState]
    custom_emoji: list[CustomEmoji]
    commands: list[CommandSpec]
    themes: list[ThemeSummary]
    #: Ids only. Which messages you saved is per-user state, and putting the flag on
    #: `Message` would mean threading a user id through the select every broadcast is
    #: built from. The Later view fetches the messages themselves.
    saved_message_ids: list[str] = Field(default_factory=list)
    #: Every group in the workspace — the client needs them all to render a mention,
    #: since a message can name a group you are not in.
    groups: list[UserGroup] = Field(default_factory=list)
    #: Which of them are yours, so "mentions you" can include being named as part of a
    #: team. Ids only, for the same reason `saved_message_ids` is.
    my_group_ids: list[str] = Field(default_factory=list)
    muted_group_ids: list[str] = Field(default_factory=list)
    #: The commit this server is running, if the host said which. The client stamps its
    #: own at build time and prefers that; this is what answers when the build could not
    #: read a repository, which is the ordinary case for a deploy from a source tree.
    server_commit: str | None = None
    #: Whether this server has a translation provider. Without one the client draws no
    #: Translate action and no translation preference at all, rather than controls whose
    #: only possible answer is "not configured".
    translation_enabled: bool = False
    #: Who may use @channel, @here and @everyone here (M3 · B3): the client offers them
    #: only to whoever may send them.
    everyone_mentions: Literal["everyone", "admins"] = "everyone"
    #: Whether this server has a speech service (M3 · B2): with one, a voice message
    #: says "Transcribing…" until its words arrive; without one it is only the recording.
    transcription_enabled: bool = False
    #: Whether the reader may connect an agent of their own here: the app policy allows
    #: agents that dial in, and they are not a guest. Without it the client offers no
    #: "Connect an agent", whose only answer would be a refusal.
    own_agents_allowed: bool = False
    #: Whom you tagged most recently, newest first — the `@` picker ranks a tie on how
    #: well a name matches by these. Ids only, and yours alone: see
    #: `services/mention_recency.py`.
    recent_mention_user_ids: list[str] = Field(default_factory=list)
    recent_mention_group_ids: list[str] = Field(default_factory=list)
    #: How long this workspace keeps messages and files, and whether you are on legal hold
    #: (ADR 0039) — null when it keeps everything and you are not.
    retention: RetentionNotice | None = None


class RetentionNotice(CamelModel):
    """The workspace's retention as it reaches you (ADR 0039)."""

    #: Days a message, and a file, is kept; null keeps it.
    message_days: int | None = None
    file_days: int | None = None
    #: You are on legal hold: what you write, and every conversation you are in, is kept
    #: past those windows. Yours to know; nobody else is told who is held.
    held: bool = False


class ReadStateOut(CamelModel):
    channel_id: str
    last_read_message_id: str | None = None
    mention_count: int = 0


class FeedbackTicket(CamelModel):
    id: str
    kind: Literal["bug", "feedback", "feature"]
    title: str
    body: str
    status: Literal["open", "closed"]
    reporter_id: str | None = None
    environment: dict[str, str] = Field(default_factory=dict)
    console_log: str = ""
    has_snapshot: bool = False
    created_at: str
    resolved_at: str | None = None
    resolved_by: str | None = None


# ─── envelopes two routers each used to declare ──────────────────────────────


class MessageOut(CamelModel):
    message: Message


class PollVoteOut(CamelModel):
    """The poll as it stands after your vote, and your own choice — the one thing an
    anonymous poll tells only you."""

    message: Message
    mine: list[str]


class PollMineOut(CamelModel):
    mine: list[str]


class MessagesOut(CamelModel):
    messages: list[Message]


class MembersOut(CamelModel):
    user_ids: list[IdParam]
