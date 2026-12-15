"""SQLAlchemy models mirroring the existing schema exactly.

Fidelity notes, because these are the parts Alembic autogenerate gets wrong if the
model does not spell them out:
  * `messages.search_tsv` is a STORED generated column — `Computed(..., persisted=True)`.
  * Five indexes are partial — `postgresql_where=`.
  * Two are GIN — `postgresql_using="gin"`.
  * One carries a non-default operator class — `postgresql_ops=`.
Without these, the first `--autogenerate` proposes dropping them.

UUID columns use `as_uuid=False` so ids round-trip as strings, matching the TypeScript
server and keeping the UUIDv7 string comparisons that unread state depends on.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT, INET, JSONB, TSVECTOR, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

UUIDStr = UUID(as_uuid=False)
Timestamp = DateTime(timezone=True)


class Base(DeclarativeBase):
    pass


def _now() -> Any:
    return text("now()")


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("workspace_id", "email"),
        CheckConstraint("role IN ('member', 'admin', 'owner', 'guest')", name="users_role_check"),
        CheckConstraint("kind IN ('human', 'bot')", name="users_kind_check"),
        # Mention resolution looks users up by lowercased display name. Partial, so a
        # deactivated user does not hold their name hostage.
        Index(
            "users_display_name_uniq",
            "workspace_id",
            func.lower(text("display_name")),
            unique=True,
            postgresql_where=text("deactivated_at IS NULL"),
        ),
        Index(
            "users_bot_plugin",
            "bot_plugin_id",
            unique=True,
            postgresql_where=text("bot_plugin_id IS NOT NULL"),
        ),
        # Avatars resolve through the same /api/files/<key> lookup as attachments.
        Index(
            "users_avatar_key",
            "avatar_key",
            postgresql_where=text("avatar_key IS NOT NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    email: Mapped[str] = mapped_column(CITEXT, nullable=False)
    password_hash: Mapped[str | None] = mapped_column(Text)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    full_name: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    avatar_key: Mapped[str | None] = mapped_column(Text)
    timezone: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'UTC'"))
    role: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'member'"))
    status_emoji: Mapped[str | None] = mapped_column(Text)
    status_text: Mapped[str | None] = mapped_column(Text)
    status_expires_at: Mapped[Any | None] = mapped_column(Timestamp)
    prefs: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    deactivated_at: Mapped[Any | None] = mapped_column(Timestamp)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    #: A plugin's bot is a real user row, so author_id, avatars and member lists all work
    #: without the client knowing bots exist.
    kind: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'human'"))
    bot_plugin_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("plugins.id", ondelete="SET NULL")
    )
    #: A person on legal hold (ADR 0039, migration 0071): what they wrote, and every
    #: conversation they are in, is skipped by the retention sweep.
    legal_hold_at: Mapped[Any | None] = mapped_column(Timestamp)
    legal_hold_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    #: Made by an import for somebody not yet invited (ADR 0042): deactivated, no
    #: password, and claimed only by accepting an invitation sent to its address.
    placeholder: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class InstanceAdmin(Base):
    """A person who administers the server itself, rather than a workspace on it.

    Keyed on email because under Slack's model one person is several user rows — one per
    workspace they belong to — and the email is what is the same across them. See
    migration 0011.
    """

    __tablename__ = "instance_admins"

    email: Mapped[str] = mapped_column(CITEXT, primary_key=True)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class Session(Base):
    __tablename__ = "sessions"
    __table_args__ = (
        Index("sessions_user", "user_id"),
        Index("sessions_expiry", "expires_at"),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    user_agent: Mapped[str | None] = mapped_column(Text)
    ip: Mapped[str | None] = mapped_column(INET)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    last_seen_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    expires_at: Mapped[Any] = mapped_column(Timestamp, nullable=False)
    #: How this browser signed in — `password`, `passkey`, `sso`, `reset` or `signup`.
    method: Mapped[str | None] = mapped_column(Text)
    #: When this session last proved who it is (M3 · B1): at sign-in, and each time its
    #: person confirms before a sensitive action. A workspace switch carries it over.
    reauth_at: Mapped[Any | None] = mapped_column(Timestamp)


class AccountEvent(Base):
    """One thing that happened to a person's account, for them to look back on (M3 · B1).

    Keyed on the address as well as the account: a person is one row per workspace and
    one password across all of them, so what happened to their sign-in did too.
    """

    __tablename__ = "account_events"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('signed_in', 'confirmed', 'failed', 'password_changed', "
            "'signed_out_elsewhere', 'session_ended', 'passkey_added', 'passkey_removed', "
            "'two_step_on', 'two_step_off', 'sso_linked', 'sso_unlinked')",
            name="account_events_kind_check",
        ),
        CheckConstraint(
            "method IS NULL OR method IN "
            "('password', 'passkey', 'sso', 'reset', 'signup', 'two_step')",
            name="account_events_method_check",
        ),
        Index("account_events_person", "email", text("id DESC")),
        Index("account_events_age", "created_at"),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    email: Mapped[str] = mapped_column(CITEXT, nullable=False)
    user_id: Mapped[str | None] = mapped_column(UUIDStr, ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    method: Mapped[str | None] = mapped_column(Text)
    ip: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class PasskeyOwner(Base):
    """An address that has added a passkey (M3 · B1, ADR 0032): the random handle its
    passkeys carry for it, and whether its password is only half a sign-in."""

    __tablename__ = "passkey_owners"
    __table_args__ = (UniqueConstraint("user_handle", name="passkey_owners_user_handle_key"),)

    email: Mapped[str] = mapped_column(CITEXT, primary_key=True)
    user_handle: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    two_step: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class Passkey(Base):
    """The public half of one WebAuthn credential, and whose it is. The person's, by
    address, like their password: every workspace they are in on this server."""

    __tablename__ = "passkeys"
    __table_args__ = (
        UniqueConstraint("credential_id", name="passkeys_credential_id_key"),
        Index("passkeys_person", "email"),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    email: Mapped[str] = mapped_column(
        CITEXT, ForeignKey("passkey_owners.email", ondelete="CASCADE"), nullable=False
    )
    credential_id: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    public_key: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    sign_count: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    transports: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'::text[]")
    )
    aaguid: Mapped[str | None] = mapped_column(Text)
    backed_up: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    name: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    last_used_at: Mapped[Any | None] = mapped_column(Timestamp)


class SsoProvider(Base):
    """An OpenID Connect provider the server's administrator connected (ADR 0033)."""

    __tablename__ = "sso_providers"
    __table_args__ = (
        CheckConstraint("slug ~ '^[a-z0-9][a-z0-9-]{1,30}$'", name="sso_providers_slug_check"),
        UniqueConstraint("slug", name="sso_providers_slug_key"),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    slug: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    issuer: Mapped[str] = mapped_column(Text, nullable=False)
    client_id: Mapped[str] = mapped_column(Text, nullable=False)
    scopes: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'openid email profile'")
    )
    allowed_domains: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'::text[]")
    )
    link_by_email: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    join_workspace_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="SET NULL")
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    updated_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class SsoProviderSecret(Base):
    """A provider's client secret, apart from its row and never returned."""

    __tablename__ = "sso_provider_secrets"

    provider_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("sso_providers.id", ondelete="CASCADE"), primary_key=True
    )
    client_secret: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class SsoIdentity(Base):
    """Who a provider's subject is here: an address. One subject per address per provider."""

    __tablename__ = "sso_identities"
    __table_args__ = (
        PrimaryKeyConstraint("provider_id", "subject"),
        UniqueConstraint("provider_id", "email", name="sso_identities_provider_email_key"),
        Index("sso_identities_person", "email"),
    )

    provider_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("sso_providers.id", ondelete="CASCADE"), nullable=False
    )
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str] = mapped_column(CITEXT, nullable=False)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    last_used_at: Mapped[Any | None] = mapped_column(Timestamp)


class Invite(Base):
    __tablename__ = "invites"
    __table_args__ = (
        CheckConstraint("role IN ('member', 'admin', 'guest')", name="invites_role_check"),
        Index("invites_workspace", "workspace_id", text("id DESC")),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    email: Mapped[str | None] = mapped_column(CITEXT)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    created_by: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    expires_at: Mapped[Any] = mapped_column(Timestamp, nullable=False)
    accepted_at: Mapped[Any | None] = mapped_column(Timestamp)
    accepted_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    # An invite carries the role it grants, so admins can invite admins.
    role: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'member'"))
    revoked_at: Mapped[Any | None] = mapped_column(Timestamp)
    #: A guest invitation's channels (ADR 0034); empty for every other kind.
    channel_ids: Mapped[list[str]] = mapped_column(
        ARRAY(UUIDStr), nullable=False, server_default=text("'{}'::uuid[]")
    )


class AuditEvent(Base):
    """Append-only record of who did what. Written by every admin mutation."""

    __tablename__ = "audit_events"
    __table_args__ = (
        Index("audit_events_recent", "workspace_id", text("id DESC")),
        Index("audit_events_actor", "actor_id", text("id DESC")),
        Index("audit_events_action", "workspace_id", "action"),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    actor_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    action: Mapped[str] = mapped_column(Text, nullable=False)
    target_type: Mapped[str | None] = mapped_column(Text)
    target_id: Mapped[str | None] = mapped_column(UUIDStr)
    # `metadata` is reserved on DeclarativeBase, so the attribute is renamed.
    meta: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    ip: Mapped[str | None] = mapped_column(INET)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class WorkspaceSettings(Base):
    __tablename__ = "workspace_settings"

    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    updated_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    updated_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )


class WorkspacePolicy(Base):
    """What one workspace may do to the machine it runs on.

    Separate from `workspace_settings` on purpose: that is a JSONB blob a workspace admin
    edits, and policy its own subject can edit is not policy. Only an instance admin
    writes here. See migration 0013 — including why the environment stays the ceiling and
    why a missing row means the column defaults rather than "allowed".
    """

    __tablename__ = "workspace_policies"

    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    may_host_agents: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    may_use_private_endpoints: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    may_connect_socket_agents: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    denied_scopes: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'::text[]")
    )
    #: NULL means no cap.
    max_apps: Mapped[int | None] = mapped_column(Integer)
    #: How many hops an agent's reply may carry a chain past the person who started it.
    #: 0 means only people start runs — the behaviour before migration 0026. The
    #: environment's `AGENT_CHAIN_MAX_DEPTH` is the ceiling, as with every policy field.
    agent_chain_max_depth: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("4")
    )
    updated_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    updated_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )


class PasswordReset(Base):
    __tablename__ = "password_resets"

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    expires_at: Mapped[Any] = mapped_column(Timestamp, nullable=False)
    used_at: Mapped[Any | None] = mapped_column(Timestamp)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class Channel(Base):
    __tablename__ = "channels"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('public', 'private', 'dm', 'group_dm')", name="channels_kind_check"
        ),
        Index(
            "channels_name_uniq",
            "workspace_id",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("kind IN ('public', 'private')"),
        ),
        Index(
            "channels_dm_uniq",
            "workspace_id",
            "dm_key",
            unique=True,
            postgresql_where=text("dm_key IS NOT NULL"),
        ),
        Index("channels_workspace", "workspace_id"),
        CheckConstraint("posting IN ('everyone', 'admins')", name="channels_posting_check"),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str | None] = mapped_column(Text)
    topic: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    archived_at: Mapped[Any | None] = mapped_column(Timestamp)
    # Denormalized so "has unread?" is one UUIDv7 comparison, never a COUNT.
    last_message_id: Mapped[str | None] = mapped_column(UUIDStr)
    # Sorted member-id digest; makes DM creation idempotent.
    dm_key: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    #: The room's switch for nudging whoever asked a question nobody answered. Off by
    #: default; a member's own opt-out is in `users.prefs`. Migration 0029.
    nudge_unanswered: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    #: Who may post at the top level: `everyone`, or `admins` — an announcement channel,
    #: where everybody else replies in threads. Migration 0069.
    posting: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'everyone'"))
    #: On legal hold since, and placed by (ADR 0039, migration 0071): the retention sweep
    #: skips this conversation while it is set.
    legal_hold_at: Mapped[Any | None] = mapped_column(Timestamp)
    legal_hold_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )


class UnansweredNudge(Base):
    """One row per question the nudge sweep has acted on — the once-only ratchet.

    Keyed on the message so the claim is `INSERT ... ON CONFLICT DO NOTHING RETURNING`:
    the row that wins is the worker that nudges, and a question stays claimed even if
    the reminder it produced is later dismissed. Cascades from the message.
    """

    __tablename__ = "unanswered_nudges"
    __table_args__ = (Index("unanswered_nudges_channel", "channel_id", text("nudged_at DESC")),)

    message_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    channel_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    #: Who asked, and so who was nudged.
    user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    nudged_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class ChannelMember(Base):
    __tablename__ = "channel_members"
    __table_args__ = (
        PrimaryKeyConstraint("channel_id", "user_id"),
        # Name matches what Postgres generated for the inline CHECK in 001_init.sql.
        CheckConstraint(
            "notify_level IN ('all', 'mentions', 'none')",
            name="channel_members_notify_level_check",
        ),
        Index("channel_members_user", "user_id"),
    )

    channel_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    joined_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    notify_level: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'mentions'")
    )
    is_starred: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("kind IN ('user', 'system', 'bot')", name="messages_kind_check"),
        # The workhorse: a channel's timeline, newest first.
        Index("messages_channel_id_desc", "channel_id", text("id DESC")),
        Index(
            "messages_thread",
            "thread_root_id",
            "id",
            postgresql_where=text("thread_root_id IS NOT NULL"),
        ),
        # Idempotent sends: retrying the same client_msg_id is a no-op.
        Index("messages_client_idem", "channel_id", "author_id", "client_msg_id", unique=True),
        Index("messages_search", "search_tsv", postgresql_using="gin"),
        Index(
            "messages_body_trgm",
            text("blob_unaccent(body) gin_trgm_ops"),
            postgresql_using="gin",
        ),
        Index("messages_mentions", "mention_user_ids", postgresql_using="gin"),
        Index(
            "messages_pinned",
            "channel_id",
            text("pinned_at DESC"),
            postgresql_where=text("pinned_at IS NOT NULL"),
        ),
        Index("messages_author", "author_id", text("id DESC")),
        Index("messages_last_reply_at", text("last_reply_at DESC NULLS LAST")),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    channel_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    author_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'user'"))
    body: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    thread_root_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="CASCADE")
    )
    also_in_channel: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    reply_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    reply_user_ids: Mapped[list[str]] = mapped_column(
        ARRAY(UUIDStr), nullable=False, server_default=text("'{}'")
    )
    last_reply_at: Mapped[Any | None] = mapped_column(Timestamp)
    mention_user_ids: Mapped[list[str]] = mapped_column(
        ARRAY(UUIDStr), nullable=False, server_default=text("'{}'")
    )
    #: Groups this message named, kept as groups. Deliberately *not* flattened into
    #: `mention_user_ids`, which keeps meaning "people this message named directly" —
    #: five consumers depend on that reading, including the agent dispatcher.
    mention_group_ids: Mapped[list[str]] = mapped_column(
        ARRAY(UUIDStr), nullable=False, server_default=text("'{}'")
    )
    mentions_everyone: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    client_msg_id: Mapped[str] = mapped_column(Text, nullable=False)
    edited_at: Mapped[Any | None] = mapped_column(Timestamp)
    deleted_at: Mapped[Any | None] = mapped_column(Timestamp)
    pinned_at: Mapped[Any | None] = mapped_column(Timestamp)
    pinned_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    #: Folded through `blob_unaccent` so a search for `sta` finds `šta` — migration
    #: 0030. Both sides fold, or neither matches.
    search_tsv: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english', blob_unaccent(body))", persisted=True)
    )
    # Added by 002; link previews live beside the message so an edit cannot forge one.
    link_preview: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Added by 004. `blocks` is structured content; `body` remains the plain-text
    # fallback and the only thing search_tsv is built from.
    plugin_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("plugins.id", ondelete="SET NULL")
    )
    blocks: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    #: Files the retention sweep took from a message that kept its words (ADR 0039,
    #: migration 0071), so a reader sees that something was there.
    files_removed: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))


class MessageVersion(Base):
    """A message's earlier words, kept while it is on legal hold (ADR 0039 addendum,
    migration 0076): written only when the conversation or its writer is held, which the
    writer is shown, and removed when that hold is released."""

    __tablename__ = "message_versions"
    __table_args__ = (
        Index("message_versions_message", "message_id", "id"),
        CheckConstraint("ended_by IN ('edit', 'delete')", name="message_versions_ended_by_check"),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    message_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    written_at: Mapped[Any] = mapped_column(Timestamp, nullable=False)
    replaced_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    #: What ended these words: an edit replaced them, or a delete took them (migration 0077).
    ended_by: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'edit'"))


class Reaction(Base):
    __tablename__ = "reactions"
    __table_args__ = (
        PrimaryKeyConstraint("message_id", "emoji", "user_id"),
        Index("reactions_message", "message_id"),
    )

    message_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    emoji: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class Poll(Base):
    """The poll a message asks (ADR 0041). The question is the message's body; this is the
    options it is asked with, how they may be chosen, and when it closed."""

    __tablename__ = "polls"
    __table_args__ = (
        CheckConstraint(
            "jsonb_typeof(options) = 'array' AND jsonb_array_length(options) BETWEEN 2 AND 10",
            name="polls_options_check",
        ),
    )

    message_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    #: `[{"id": "o1", "text": "…"}, …]`, in the order they are shown.
    options: Mapped[Any] = mapped_column(JSONB, nullable=False)
    multiple: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    #: Who chose what is never served when set — not to the author, not to an admin.
    anonymous: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    closed_at: Mapped[Any | None] = mapped_column(Timestamp)
    closed_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class PollVote(Base):
    """One person's choice of one option. A choice of several is several rows."""

    __tablename__ = "poll_votes"
    __table_args__ = (Index("poll_votes_user", "user_id"),)

    message_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("polls.message_id", ondelete="CASCADE"), primary_key=True
    )
    option_id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class Attachment(Base):
    __tablename__ = "attachments"
    __table_args__ = (
        Index("attachments_message", "message_id"),
        # Sweeper target: uploads never bound to a message.
        Index("attachments_orphans", "created_at", postgresql_where=text("message_id IS NULL")),
        # Every image in every channel renders as GET /api/files/<object_key>; without
        # this the hottest read in the app is a sequential scan.
        Index("attachments_object_key", "object_key"),
        # ⌘K's Files section filters on the name: `ILIKE '%term%'` cannot use a b-tree,
        # and pg_trgm is installed (0032). Mirrors 0044 — `alembic check` compares an
        # index by name, columns and uniqueness, all of which this reflects cleanly.
        Index(
            "attachments_filename_trgm",
            "filename",
            postgresql_using="gin",
            postgresql_ops={"filename": "gin_trgm_ops"},
        ),
        CheckConstraint("kind IN ('file', 'voice')", name="attachments_kind_check"),
        CheckConstraint(
            "transcript_status IN ('none', 'pending', 'done', 'failed')",
            name="attachments_transcript_status_check",
        ),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    message_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="CASCADE")
    )
    uploader_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    object_key: Mapped[str] = mapped_column(Text, nullable=False)
    thumb_key: Mapped[str | None] = mapped_column(Text)
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    mime: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    #: 'voice' is a recording made in the composer: served inline so it plays, its
    #: transcript written into the message body. Everything else is 'file'.
    kind: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'file'"))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    #: 64-100 peaks, 0-255, sampled while recording, so a reader draws the bars without
    #: fetching the audio.
    waveform: Mapped[Any | None] = mapped_column(JSONB)
    transcript_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'none'")
    )
    #: Which engine wrote the transcript — `groq:whisper-large-v3-turbo`, `local:small`.
    #: The same honesty `thread_summaries.provider` keeps (ADR 0015).
    transcript_provider: Mapped[str | None] = mapped_column(Text)
    uploaded_at: Mapped[Any | None] = mapped_column(Timestamp)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class CustomEmoji(Base):
    __tablename__ = "custom_emoji"
    __table_args__ = (PrimaryKeyConstraint("workspace_id", "name"),)

    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    object_key: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class ReadState(Base):
    __tablename__ = "read_states"
    __table_args__ = (PrimaryKeyConstraint("user_id", "channel_id"),)

    user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    channel_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    last_read_message_id: Mapped[str | None] = mapped_column(UUIDStr)
    mention_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    updated_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class ThreadSubscription(Base):
    __tablename__ = "thread_subscriptions"
    __table_args__ = (
        PrimaryKeyConstraint("user_id", "thread_root_id"),
        Index("thread_subs_root", "thread_root_id"),
    )

    user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    thread_root_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    last_read_reply_id: Mapped[str | None] = mapped_column(UUIDStr)
    muted: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class NotificationMail(Base):
    """A message that may go in a person's next away email (ADR 0036, migration 0067).

    Written by the notify job for a DM, a mention or a reply in a followed thread; gone
    once the email is sent, the message is read, or a day has passed. Not history.
    """

    __tablename__ = "notification_mail"
    __table_args__ = (
        PrimaryKeyConstraint("user_id", "message_id"),
        CheckConstraint(
            "reason IN ('dm', 'mention', 'group', 'thread')",
            name="notification_mail_reason_check",
        ),
        Index("notification_mail_queued", "queued_at"),
        Index("notification_mail_message", "message_id"),
    )

    user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    message_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    queued_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class MailReply(Base):
    """What became of one reply to an away email (ADR 0044, migration 0079).

    Keyed on the hash of the inbound mail's own `Message-ID`, which is what makes a mailbox
    read twice post once. Holds no text, subject or address: an outcome, a reason code,
    and the message it became. Gone after thirty days.
    """

    __tablename__ = "mail_replies"
    __table_args__ = (
        CheckConstraint(
            "outcome IN ('posted', 'refused', 'refused_sender', 'dropped_auto', 'dropped',"
            " 'failed')",
            name="mail_replies_outcome_check",
        ),
        Index("mail_replies_received", "received_at"),
        Index("mail_replies_workspace", "workspace_id", "received_at"),
        UniqueConstraint("mail_id_hash", name="mail_replies_mail_id_hash_key"),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    mail_id_hash: Mapped[str] = mapped_column(Text, nullable=False)
    user_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    workspace_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE")
    )
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    message_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="SET NULL")
    )
    received_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class Draft(Base):
    """What somebody typed in a place and has not sent (ADR 0037, migration 0068).

    `place` is the client's own address for it — the channel, or "channel:root" for a
    reply. Theirs alone; gone when the message is sent or after thirty days.
    """

    __tablename__ = "drafts"
    __table_args__ = (
        PrimaryKeyConstraint("user_id", "place"),
        Index("drafts_updated", "updated_at"),
    )

    user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    place: Mapped[str] = mapped_column(Text, nullable=False)
    channel_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    thread_root_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="CASCADE")
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class Export(Base):
    """A request for an export and, once built, where its zip is (M3 · B4, migration 0070).

    `workspace` is the public conversations, an admin's; `personal` is everything one
    person is in, theirs alone. Gone a week after it was made.
    """

    __tablename__ = "exports"
    __table_args__ = (
        CheckConstraint("scope IN ('workspace', 'personal')", name="exports_scope_check"),
        CheckConstraint(
            "status IN ('pending', 'running', 'done', 'failed')", name="exports_status_check"
        ),
        Index("exports_requester", "requested_by", "created_at"),
        Index("exports_workspace", "workspace_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    requested_by: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    scope: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pending'"))
    object_key: Mapped[str | None] = mapped_column(Text)
    bytes: Mapped[int | None] = mapped_column(BigInteger)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    finished_at: Mapped[Any | None] = mapped_column(Timestamp)


class Import(Base):
    """One uploaded export and what became of it (ADR 0042, migration 0075): read, chosen,
    run in steps — each committing its rows with `cursor` — and finished."""

    __tablename__ = "imports"
    __table_args__ = (
        CheckConstraint("source IN ('slack')", name="imports_source_check"),
        CheckConstraint(
            "status IN ('uploading', 'reading', 'ready', 'running', 'done', 'failed', 'cancelled')",
            name="imports_status_check",
        ),
        Index("imports_workspace", "workspace_id", text("created_at DESC")),
        Index(
            "imports_one_running",
            "workspace_id",
            unique=True,
            postgresql_where=text("status = 'running'"),
        ),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    requested_by: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    source: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'slack'"))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'uploading'"))
    object_key: Mapped[str] = mapped_column(Text, nullable=False)
    bytes: Mapped[int | None] = mapped_column(BigInteger)
    include_private: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    copy_files: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    preview: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    progress: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    cursor: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    problems: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    started_at: Mapped[Any | None] = mapped_column(Timestamp)
    heartbeat_at: Mapped[Any | None] = mapped_column(Timestamp)
    finished_at: Mapped[Any | None] = mapped_column(Timestamp)


class ImportPerson(Base):
    """Which Blob account a Slack id became in one import."""

    __tablename__ = "import_people"

    import_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("imports.id", ondelete="CASCADE"), primary_key=True
    )
    slack_id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    invitable: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class ImportConversation(Base):
    """Which Blob conversation a Slack conversation became in one import, and its turn."""

    __tablename__ = "import_conversations"

    import_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("imports.id", ondelete="CASCADE"), primary_key=True
    )
    slack_id: Mapped[str] = mapped_column(Text, primary_key=True)
    channel_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    created: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class UserGroup(Base):
    """A named set of people, mentionable as one handle. Slack's user groups.

    `handle` is what a message says after the `@`, and it is already lowercase — the
    CHECK keeps it inside the intersection of what both mention parsers can tokenise and
    what neither markdown renderer will eat.
    """

    __tablename__ = "user_groups"
    __table_args__ = (
        # Every character class here is excluded for a reason that bites:
        #   * a leading `_` is rejected by `_MENTION_RE`'s `[^\W_]`, so such a handle
        #     could be created and never mentioned;
        #   * `_` anywhere collides with `markdown.tsx`'s `_italic_` rule;
        #   * a space would need the 4-word server limit and the 2-word client one to
        #     agree, and they do not;
        #   * `.` and `'` are stripped as trailing punctuation on both sides.
        CheckConstraint(
            "handle ~ '^[a-z0-9][a-z0-9-]{1,31}$'",
            name="user_groups_handle_check",
        ),
        # Redundant with `workspace_handles` on purpose: a local guarantee that survives
        # a future writer forgetting the shared table.
        UniqueConstraint("workspace_id", "handle", name="user_groups_handle_uniq"),
        Index("user_groups_workspace", "workspace_id"),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    handle: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    #: SET NULL rather than CASCADE: an admin leaving must not delete the groups they set up.
    created_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class UserGroupMember(Base):
    """Who is in a group, and whether they have muted it.

    `muted` is an *additional* opt-out, not a replacement for channel mute: `notify.decide`
    still short-circuits on `notify_level == 'none'` before any mention test runs.
    """

    __tablename__ = "user_group_members"
    __table_args__ = (
        # The pair, so re-adding somebody is `ON CONFLICT DO NOTHING` rather than a read
        # followed by a write that two admins could both pass.
        PrimaryKeyConstraint("group_id", "user_id", name="user_group_members_pkey"),
        # The PK's leading column already answers "who is in these groups"; this answers
        # "which groups am I in", which every bootstrap asks.
        Index("user_group_members_user", "user_id"),
    )

    group_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("user_groups.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    muted: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class WorkspaceHandle(Base):
    """Every mentionable name in a workspace, in one place, decided by one index.

    Group handles and display names share the namespace a mention is resolved against, so
    the two must not be able to collide. A pair of application checks cannot guarantee
    that, and not because of a race: `users_display_name_uniq` is partial on
    `deactivated_at IS NULL`, so a group-create check has to ignore deactivated people —
    otherwise a departed account holds a name forever, the exact thing the partial index
    exists to prevent. Deactivate somebody, create a group with their handle, reactivate
    them, and both checks have passed while the collision exists.

    So the name is *allocated* rather than checked: winning this primary key is what makes
    a name yours. That is the argument `plugins/manifest.py` and `0014_saved_items` both
    make — an index decides, not a read followed by a write — applied to the one case
    where the escape hatch looked unavailable because two tables were involved.

    Rows exist only for **active** users, reproducing the partial index's semantics on
    purpose: deactivating releases the handle, reactivating re-claims it and fails with the
    conflict `admin.reactivate` already raises — now covering groups for nothing.
    """

    __tablename__ = "workspace_handles"
    __table_args__ = (
        PrimaryKeyConstraint("workspace_id", "handle_lower", name="workspace_handles_pkey"),
        # Owned by exactly one thing: nothing means unresolvable, two means ambiguous.
        CheckConstraint(
            "num_nonnulls(user_id, group_id) = 1",
            name="workspace_handles_owner_check",
        ),
        # A rename that claims the new name and forgets to release the old one would
        # leave one person answering to two handles, and mis-ping silently.
        Index(
            "workspace_handles_user",
            "user_id",
            unique=True,
            postgresql_where=text("user_id IS NOT NULL"),
        ),
        Index(
            "workspace_handles_group",
            "group_id",
            unique=True,
            postgresql_where=text("group_id IS NOT NULL"),
        ),
    )

    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    #: Always written as SQL `lower(...)`, never Python's — see `lib/mentions.simple_lower`.
    handle_lower: Mapped[str] = mapped_column(Text, nullable=False)
    user_id: Mapped[str | None] = mapped_column(UUIDStr, ForeignKey("users.id", ondelete="CASCADE"))
    group_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("user_groups.id", ondelete="CASCADE")
    )


class AgentRun(Base):
    """One attempt by an agent to answer a mention.

    A run left no trace before this beyond overwriting `plugins.last_error`, so the
    question people actually ask — "I mentioned the agent and nothing happened, why?" —
    had no answer anywhere. The previous failure was gone the moment a second one
    happened, and a run that quietly said nothing was indistinguishable from one that
    never started.

    Four outcomes, because the code already has four: it posted something, it finished
    cleanly and said nothing (silence is a legitimate answer here), it failed, or it came
    back asking for a decision. Collapsing the last two into "failed" would lose the one
    an operator can act on.
    """

    __tablename__ = "agent_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'succeeded', 'failed', 'interrupted', 'cancelled', "
            "'refused', 'expired', 'waiting')",
            name="agent_runs_status_check",
        ),
        CheckConstraint("transport IN ('http', 'socket')", name="agent_runs_transport_check"),
        # The console reads one app's runs, newest first, which is the only query here.
        Index("agent_runs_plugin_recent", "plugin_id", text("started_at DESC")),
        Index("agent_runs_workspace_recent", "workspace_id", text("started_at DESC")),
        # A chain's runs, oldest first — what admission counts and what a Stop cascades over.
        Index("agent_runs_chain", "chain_id", "started_at"),
        # A conversation's runs and an agent's, paged back by id (UUIDv7: the order they
        # began) — the run history a member reads (migration 0049).
        Index("agent_runs_channel_history", "channel_id", "id"),
        Index("agent_runs_plugin_history", "plugin_id", "id"),
        # The expiry sweep's whole working set: decisions still waiting on a person.
        Index(
            "agent_runs_waiting",
            "expires_at",
            postgresql_where=text("status = 'interrupted' AND answered_at IS NULL"),
        ),
        # Runs in flight, which a `/metrics` scrape counts by agent (migration 0052). A
        # handful of rows at any moment, so the scrape never reads the month of history.
        Index("agent_runs_running", "plugin_id", postgresql_where=text("status = 'running'")),
        # Behind the self-reference, for the nightly delete: every run it removes makes
        # Postgres look for runs naming it as their parent, and without this each look is
        # a scan of the table — 8,000 of 40,000 runs took 56 s and now take 0.3 s
        # (migration 0053).
        Index(
            "agent_runs_parent",
            "parent_run_id",
            postgresql_where=text("parent_run_id IS NOT NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    plugin_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("plugins.id", ondelete="CASCADE"), nullable=False
    )
    channel_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    thread_root_id: Mapped[str | None] = mapped_column(UUIDStr)
    #: SET NULL rather than CASCADE: deleting the message that started a run must not
    #: delete the record that it ran.
    trigger_message_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="SET NULL")
    )
    trigger_user_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    transport: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'running'"))
    error: Mapped[str | None] = mapped_column(Text)
    post_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    started_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    finished_at: Mapped[Any | None] = mapped_column(Timestamp)
    #: The live card's final state — plan steps, tool calls, activity — kept so a
    #: reload renders the same card the stream drew. Null for runs from before cards.
    card: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    #: When somebody pressed Stop. The worker reads the redis key, not this column;
    #: this is the durable record of who-asked-when for the log.
    cancel_requested_at: Mapped[Any | None] = mapped_column(Timestamp)

    # ── lineage (migration 0026, ADR 0013) ───────────────────────────────────────
    #: The person's message that rooted this chain. Every run is in exactly one chain;
    #: a run a person started is its own root. UUIDv7, so a chain's runs sort.
    chain_id: Mapped[str] = mapped_column(UUIDStr, nullable=False)
    #: The run whose reply caused this one, or NULL at the root. Self-referential, no
    #: cycle with anything, so no `use_alter`.
    parent_run_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("agent_runs.id", ondelete="SET NULL")
    )
    #: Hops from the person: 0 at the root. The policy's `agent_chain_max_depth` bounds it.
    depth: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    #: Whose authority a hop runs on — the person at the root, never the agent between.
    #: Only `users` ↔ `plugins` form a cycle, so this FK needs no `use_alter`.
    initiated_by_user_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )

    # ── a decision the agent is waiting on ──────────────────────────────────────
    #: The raw `interrupts[]` from RUN_FINISHED, so a resume can name what it answers.
    interrupt: Mapped[dict[str, Any] | list[Any] | None] = mapped_column(JSONB)
    #: What the agent knew when it stopped: STATE_SNAPSHOT with STATE_DELTAs applied.
    #: Sent back as `state` when the run resumes.
    state: Mapped[Any | None] = mapped_column(JSONB)
    #: The bot's "Needs a decision" message carrying the buttons, settled when answered.
    decision_message_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="SET NULL")
    )
    answered_at: Mapped[Any | None] = mapped_column(Timestamp)
    #: When a waiting decision stops waiting and the run becomes `expired`.
    expires_at: Mapped[Any | None] = mapped_column(Timestamp)
    #: Token usage the agent reported for this run, as AG-UI 1.0 shapes it: one entry
    #: per provider and model. NULL when it reported none.
    usage: Mapped[Any | None] = mapped_column(JSONB)
    #: What the run was shown — messages and their window, files, whether instructions,
    #: memory and a task went with them, the tools offered, the protocol spoken. Counts
    #: and names, never content (migration 0049).
    seen: Mapped[Any | None] = mapped_column(JSONB)
    #: What the agent streamed: `{total, kept}`, the newest 200 AG-UI events cut down
    #: (`plugins/run_trail.py`). For an admin explaining a run; emptied after seven days
    #: while the run is kept for its thirty (migration 0052).
    events: Mapped[Any | None] = mapped_column(JSONB)
    #: False for a run a followed channel started (ADR 0026, migration 0055): not addressed
    #: to the agent, so it shows no card in the room, and if it said nothing it is left out
    #: of every list but the admin's run log.
    addressed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class AgentState(Base):
    """What an agent knew at the end of its last run in a conversation.

    AG-UI shared state, kept past the run so the next one in the same place starts from
    it rather than cold. Replaced whole each time the agent shares a snapshot. See
    migration 0027. Whose it is (migration 0050): the conversation's for the workspace's
    agent (`person_id` NULL), one person's for an agent somebody owns — its owner's, and
    each borrower's own — so a loan lends the agent and not what it knows.
    """

    __tablename__ = "agent_state"
    __table_args__ = (
        # One memory per agent, conversation and person; a NULL person is one value, so
        # the conversation's memory is a single row.
        Index(
            "agent_state_key",
            "plugin_id",
            "thread_key",
            "person_id",
            unique=True,
            postgresql_nulls_not_distinct=True,
        ),
        # The retention sweep's order.
        Index("agent_state_stale", "updated_at"),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    plugin_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("plugins.id", ondelete="CASCADE"), nullable=False
    )
    #: The AG-UI `threadId`: a thread root's id, or the channel's when not in a thread.
    thread_key: Mapped[str] = mapped_column(UUIDStr, nullable=False)
    #: The conversation's channel — what a deleted channel takes its memories with.
    channel_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    #: Whose memory: NULL for the conversation's, a person for theirs.
    person_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE")
    )
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    state: Mapped[Any] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class WorkItem(Base):
    """One assignment, living in a private channel spun from a conversation. ADR 0014.

    Not a channel kind: everything a channel does keeps working, and this row is what
    tells the client to draw the tabs. `channel_id` is unique — one assignment per room.
    """

    __tablename__ = "work_items"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'done')", name="work_items_status_check"),
        Index("work_items_workspace", "workspace_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    channel_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    #: Where it was started from. SET NULL: deleting the message must not delete the work.
    root_message_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="SET NULL")
    )
    root_channel_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'open'"))
    created_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    done_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    done_at: Mapped[Any | None] = mapped_column(Timestamp)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class WorkArtifact(Base):
    """Something made in a work channel: a diff, a page, a document. Text, capped, data.

    Versioned by title and kind (migration 0061): publishing one again makes its next
    version, which `supersedes_id` links back, and the review thread carries forward.
    """

    __tablename__ = "work_artifacts"
    __table_args__ = (
        CheckConstraint("kind IN ('diff', 'html', 'markdown')", name="work_artifacts_kind_check"),
        CheckConstraint("version > 0", name="work_artifacts_version_positive"),
        Index("work_artifacts_by_work", "work_id", "created_at"),
        # Behind `run_id`, for the same nightly delete: each run removed looks for the
        # artifacts it published (migration 0053).
        Index("work_artifacts_run", "run_id", postgresql_where=text("run_id IS NOT NULL")),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    work_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("work_items.id", ondelete="CASCADE"), nullable=False
    )
    #: The run that published it, when an agent did. SET NULL: runs are swept after 30 days.
    run_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("agent_runs.id", ondelete="SET NULL")
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    #: A person or a bot: both are users rows (ADR 0005).
    author_user_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    #: 1 for the first of its title and kind in the work, then one more each time it is
    #: published again (M2 · A10).
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    supersedes_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("work_artifacts.id", ondelete="SET NULL")
    )
    #: The message whose thread is where it is discussed, shared by all its versions.
    review_root_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="SET NULL")
    )


class WorkReview(Base):
    """One person's verdict on one version of an artifact (M2 · A10): approved, or changes
    requested with a note. A new verdict from the same person replaces their last."""

    __tablename__ = "work_reviews"
    __table_args__ = (
        CheckConstraint("verdict IN ('approved', 'changes')", name="work_reviews_verdict_check"),
        UniqueConstraint("artifact_id", "user_id", name="work_reviews_once"),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    artifact_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("work_artifacts.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    verdict: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    updated_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class ActivityEvent(Base):
    """Something that happened to you, stored so later kinds have a home.

    Mentions and reactions are still *read* by joining messages — mute, leave and
    delete have to stay true at query time. This table is the write-side copy of
    those plus the generic row for reminders and recap. Workspace + user from
    day one so multi-tenancy does not have to retrofit a feed.
    """

    __tablename__ = "activity_events"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('mention', 'reaction', 'reminder', 'recap')",
            name="activity_events_kind_check",
        ),
        Index(
            "activity_events_feed",
            "workspace_id",
            "user_id",
            text("created_at DESC"),
            text("id DESC"),
        ),
        Index(
            "activity_events_once",
            "user_id",
            "kind",
            "message_id",
            "actor_id",
            text("COALESCE(emoji, '')"),
            unique=True,
        ),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    channel_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="CASCADE")
    )
    message_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="CASCADE")
    )
    emoji: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class SavedItem(Base):
    """A message somebody put aside for themselves. Slack's Later.

    Keyed on the pair rather than a surrogate id, so saving twice is settled by
    `ON CONFLICT DO NOTHING` rather than by a read that two taps could both pass.
    """

    __tablename__ = "saved_items"
    __table_args__ = (
        PrimaryKeyConstraint("user_id", "message_id", name="saved_items_pkey"),
        CheckConstraint(
            "state IN ('in_progress', 'archived', 'done')", name="saved_items_state_check"
        ),
        # The reminder cron's whole working set: due rows not yet fired.
        Index(
            "saved_items_due",
            "remind_at",
            postgresql_where=text("remind_at IS NOT NULL AND reminded_at IS NULL"),
        ),
        Index("saved_items_user_recent", "user_id", text("created_at DESC")),
    )

    user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    message_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    #: Slack's Later states. A save starts in progress; done and archived are the
    #: two ways a thing leaves the front of the list without leaving the record.
    state: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'in_progress'"))
    #: When to resurface it, if asked. Fired at most once; `reminded_at` is the ratchet.
    remind_at: Mapped[Any | None] = mapped_column(Timestamp)
    note: Mapped[str | None] = mapped_column(Text)
    reminded_at: Mapped[Any | None] = mapped_column(Timestamp)


class ScheduledMessage(Base):
    """A message written now and sent later. Slack's "Schedule message".

    The row carries the whole message rather than pointing at a draft: a draft lives in
    the author's browser, and a message that exists only in one browser cannot be sent by
    a worker. `client_msg_id` rides along so the eventual send goes through the same
    idempotency the live path uses — a sweep that retries after a partial failure cannot
    post the same message twice.
    """

    __tablename__ = "scheduled_messages"
    __table_args__ = (
        CheckConstraint(
            "repeat IS NULL OR repeat IN ('daily', 'weekdays', 'weekly')",
            name="scheduled_messages_repeat_known",
        ),
        # The sweep's whole working set: due, unsent, uncancelled.
        Index(
            "scheduled_messages_due",
            "send_at",
            postgresql_where=text("sent_at IS NULL AND canceled_at IS NULL"),
        ),
        Index(
            "scheduled_messages_by_author",
            "author_id",
            "send_at",
            postgresql_where=text("sent_at IS NULL AND canceled_at IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    channel_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    author_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    thread_root_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="CASCADE")
    )
    client_msg_id: Mapped[str] = mapped_column(Text, nullable=False)
    send_at: Mapped[Any] = mapped_column(Timestamp, nullable=False)
    #: 'daily', 'weekdays', 'weekly', or NULL for a message that goes once.
    repeat: Mapped[str | None] = mapped_column(Text)
    #: The author's zone, because "every weekday at nine" is a wall clock and not a UTC
    #: offset. Re-read at each occurrence so the reminder does not drift an hour twice a
    #: year, silently, when the clocks change.
    timezone: Mapped[str] = mapped_column(Text, nullable=False, server_default="UTC")
    #: When the last occurrence went out. A recurring row never sets `sent_at` — that is
    #: what removes a row from the sweep's index, and a recurrence is never finished.
    last_sent_at: Mapped[Any | None] = mapped_column(Timestamp)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    #: Set once it has gone out. With `canceled_at`, the two ways a row stops being due.
    sent_at: Mapped[Any | None] = mapped_column(Timestamp)
    #: The message it became. Read by nothing yet, and kept on purpose: it is the one link
    #: from a schedule to what it sent, and cannot be rebuilt once lost (review of
    #: 2026-10-05, phase 8 — "delete or read"; this is neither, said aloud).
    sent_message_id: Mapped[str | None] = mapped_column(Text)
    canceled_at: Mapped[Any | None] = mapped_column(Timestamp)
    #: Kept rather than retried forever: an author who comes back to a message that did
    #: not send deserves to know why.
    last_error: Mapped[str | None] = mapped_column(Text)


class ThreadSummary(Base):
    __tablename__ = "thread_summaries"
    __table_args__ = (
        UniqueConstraint("thread_root_id", name="thread_summaries_root_uniq"),
        Index("thread_summaries_workspace_recent", "workspace_id", text("updated_at DESC")),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    channel_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    thread_root_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    created_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    provider: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'heuristic-v1'")
    )
    overview: Mapped[str] = mapped_column(Text, nullable=False)
    decisions: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    action_items: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    open_questions: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    participant_ids: Mapped[list[str]] = mapped_column(
        ARRAY(UUIDStr), nullable=False, server_default=text("'{}'")
    )
    message_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    updated_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class MessageTranslation(Base):
    __tablename__ = "message_translations"
    __table_args__ = (
        UniqueConstraint("message_id", "target_language", name="message_translations_target_uniq"),
        Index("message_translations_message", "message_id"),
        Index("message_translations_workspace_recent", "workspace_id", text("updated_at DESC")),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    message_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    requested_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    source_body: Mapped[str] = mapped_column(Text, nullable=False)
    source_language: Mapped[str | None] = mapped_column(Text)
    target_language: Mapped[str] = mapped_column(Text, nullable=False)
    translated_text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    updated_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class AgentTask(Base):
    __tablename__ = "agent_tasks"
    __table_args__ = (
        CheckConstraint(
            "status IN ('todo', 'in_progress', 'blocked', 'done', 'cancelled')",
            name="agent_tasks_status_check",
        ),
        CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'critical')",
            name="agent_tasks_priority_check",
        ),
        Index(
            "agent_tasks_assignee_recent",
            "assignee_user_id",
            text("updated_at DESC"),
            postgresql_where=text("assignee_user_id IS NOT NULL"),
        ),
        Index("agent_tasks_workspace_recent", "workspace_id", text("updated_at DESC")),
        Index(
            "agent_tasks_dispatch",
            "dispatch_message_id",
            postgresql_where=text("dispatch_message_id IS NOT NULL"),
        ),
        Index(
            "agent_tasks_thread_recent",
            "thread_root_id",
            text("updated_at DESC"),
            postgresql_where=text("thread_root_id IS NOT NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    channel_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    thread_root_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="CASCADE")
    )
    created_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    assignee_user_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    summary_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("thread_summaries.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    instructions: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'todo'"))
    priority: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'medium'"))
    due_at: Mapped[Any | None] = mapped_column(Timestamp)
    completed_at: Mapped[Any | None] = mapped_column(Timestamp)
    outcome: Mapped[str | None] = mapped_column(Text)
    #: The hand-off that gave this task to an agent: a message from the person who
    #: assigned it, mentioning the agent, which roots the chain the agent works it in.
    #: How a finished run finds its task (migration 0048).
    dispatch_message_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="SET NULL")
    )
    external_ref: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    updated_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"
    __table_args__ = (Index("push_subs_user", "user_id"),)

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    endpoint: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    p256dh: Mapped[str] = mapped_column(Text, nullable=False)
    auth: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class Call(Base):
    """A LiveKit room that belongs to one conversation — a huddle or a meetup.
    See services/calls.py and migration 0045."""

    __tablename__ = "calls"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'ended')", name="calls_status_check"),
        CheckConstraint("kind IN ('huddle', 'meetup')", name="calls_kind_check"),
        Index("calls_workspace_recent", "workspace_id", text("created_at DESC")),
        Index("calls_channel", "channel_id", postgresql_where=text("channel_id IS NOT NULL")),
        # One live call of each kind per conversation: starting one that is live joins it.
        Index(
            "calls_one_live",
            "channel_id",
            "kind",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    channel_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="SET NULL")
    )
    created_by: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'active'"))
    kind: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'meetup'"))
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    ended_at: Mapped[Any | None] = mapped_column(Timestamp)


class CallParticipant(Base):
    """Somebody connected to a call right now. Deleted when they leave, and with the call."""

    __tablename__ = "call_participants"

    call_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("calls.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    sid: Mapped[str] = mapped_column(Text, nullable=False)
    joined_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class Webhook(Base):
    __tablename__ = "webhooks"

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    channel_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    created_by: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    last_used_at: Mapped[Any | None] = mapped_column(Timestamp)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class Theme(Base):
    """Added by 003. A named set of token overrides on the built-in palette."""

    __tablename__ = "themes"
    __table_args__ = (
        CheckConstraint("mode IN ('light', 'dark')", name="themes_mode_check"),
        UniqueConstraint("workspace_id", "slug", name="themes_slug_uniq"),
        Index("themes_workspace", "workspace_id", "mode"),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    slug: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    mode: Mapped[str] = mapped_column(Text, nullable=False)
    tokens: Mapped[dict[str, str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    is_preset: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class Plugin(Base):
    """An installed app. One row whether it runs in-process or over HTTP."""

    __tablename__ = "plugins"
    __table_args__ = (
        CheckConstraint(
            "runtime IN ('external', 'container', 'socket')",
            name="plugins_runtime_check",
        ),
        CheckConstraint(
            "status IN ('enabled', 'disabled', 'needs_review', 'failed')",
            name="plugins_status_check",
        ),
        CheckConstraint(
            "runtime <> 'external' OR request_url IS NOT NULL OR agui_url IS NOT NULL",
            name="plugins_external_needs_url",
        ),
        CheckConstraint(
            "tool_access IN ('none', 'read', 'write')",
            name="plugins_tool_access_check",
        ),
        CheckConstraint(
            "write_approval IN ('ask', 'auto_in_dm', 'auto_everywhere')",
            name="plugins_write_approval_check",
        ),
        CheckConstraint(
            "runtime <> 'container' OR source_repo IS NOT NULL",
            name="plugins_container_needs_repo",
        ),
        CheckConstraint(
            "budget_runs_per_day IS NULL OR budget_runs_per_day > 0",
            name="plugins_budget_runs_positive",
        ),
        CheckConstraint(
            "budget_seconds_per_day IS NULL OR budget_seconds_per_day > 0",
            name="plugins_budget_seconds_positive",
        ),
        CheckConstraint(
            "budget_tokens_per_day IS NULL OR budget_tokens_per_day > 0",
            name="plugins_budget_tokens_positive",
        ),
        UniqueConstraint("workspace_id", "slug", name="plugins_slug_uniq"),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    #: Whose agent this is, or NULL for the workspace's own.
    #:
    #: The difference decides who may command it. An agent with no owner is everybody's —
    #: the workspace assistant, installed by an admin, answering anyone who mentions it.
    #: An agent with an owner answers that person, and whoever they have said may use it.
    #: Set to NULL rather than cascading on delete: an owner leaving turns their agent
    #: into an unowned one an admin can see and remove, not a row that silently vanishes.
    #: use_alter for the same reason `installed_by` below has it: this is the second
    #: edge of the users/plugins cycle, and without it SQLAlchemy cannot sort the two
    #: tables at all — it drops every foreign key between them and says so in a warning.
    owner_user_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL", use_alter=True)
    )
    slug: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    runtime: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'enabled'"))
    #: In every public channel, the ones founded after it was installed included. Only
    #: the seeder sets it — Janus, the agent a workspace gets — because this is what
    #: "reachable everywhere" means for an agent that is a real member: a mention needs
    #: membership, so `services/channels.create_channel` adds every flagged bot to a new
    #: public channel. Off for anything an admin installs by hand: an app is invited
    #: room by room, and membership is also how far its `messages:write` reaches.
    in_every_public_channel: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    #: Addressed by its DM: a message there needs no `@name`. Set only by the seeder —
    #: the agent Blob presents as *the* assistant — never for an app installed by hand,
    #: which would otherwise get a run for every line typed at it with no opt-in from
    #: its author. A person's own agent needs no flag: `owner_user_id` being the one
    #: person in the room is that case. See `jobs/agui_admission.personal_agent_for`.
    answers_dm_without_mention: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    #: What this workspace tells the agent it was given — carried with every run as
    #: `forwardedProps.instructions`, which Janus reads as an ephemeral system prompt.
    #: Per workspace rather than in the agent's own configuration because one container
    #: serves every workspace on the instance. Set by an admin through
    #: `POST /api/admin/plugins/{id}/instructions`, which refuses an agent somebody owns:
    #: a person's agent is not the workspace's to instruct. NULL means nothing to say,
    #: and then no key is sent at all.
    instructions: Mapped[str | None] = mapped_column(Text)
    #: The AG-UI version the agent last declared in `RUN_STARTED.protocolVersion`, or
    #: NULL if it never has. Blob sends 1.0's input fields only to an agent that said it
    #: speaks 1.0 — an older parser refuses fields it does not know (migration 0046).
    agui_version: Mapped[str | None] = mapped_column(Text)
    #: Whether the run card keeps a tail of this agent's reasoning for the channel to
    #: read. Off unless an admin turns it on.
    shows_reasoning: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    #: What the agent may do with Blob's tools (ADR 0022): `none`, `read` — run as the
    #: person who asked, inside the room — or `write`, where every post waits for that
    #: person's approval. Migration 0047.
    tool_access: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'none'"))
    #: Which of its posts wait for the person it works for: `ask` (every one),
    #: `auto_in_dm` (not when asked in its own DM with them), `auto_everywhere` (none).
    #: Only meaningful with `tool_access = 'write'`. Migration 0054.
    write_approval: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'ask'"))
    version: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'0.0.0'"))
    request_url: Mapped[str | None] = mapped_column(Text)
    #: An AG-UI endpoint Blob calls when this app's bot is mentioned.
    agui_url: Mapped[str | None] = mapped_column(Text)
    events: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )
    last_error: Mapped[str | None] = mapped_column(Text)
    #: The newest ten errors, `{at, error}`, newest first — history that switching the app
    #: back on does not clear, where `last_error` is its present state (migration 0052,
    #: `plugins/recent_errors.py`).
    recent_errors: Mapped[Any] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    #: Where a container agent came from, and what the runner calls its deployment.
    source_repo: Mapped[str | None] = mapped_column(Text)
    source_ref: Mapped[str | None] = mapped_column(Text)
    deployment_id: Mapped[str | None] = mapped_column(Text)
    deployment_status: Mapped[str | None] = mapped_column(Text)
    installed_by: Mapped[str | None] = mapped_column(
        UUIDStr,
        # users and plugins reference each other — a bot belongs to a plugin, a plugin
        # was installed by someone. Both sides are nullable so the cycle is fine at
        # runtime; use_alter tells SQLAlchemy how to order the DDL anyway.
        ForeignKey("users.id", ondelete="SET NULL", use_alter=True),
    )
    #: Admin-set caps on what this agent may spend in a trailing day, measured in what
    #: Blob can actually observe: runs begun and wall-clock seconds occupied. NULL means
    #: unlimited. Set by an admin, never by the manifest — an app must not budget itself.
    budget_runs_per_day: Mapped[int | None] = mapped_column(Integer)
    budget_seconds_per_day: Mapped[int | None] = mapped_column(Integer)
    #: Tokens the agent reported over a trailing day (migration 0060, M2 · A9) — its own
    #: count, on its runs' last events, so an agent that reports none is never stopped by
    #: it; the run and minute caps above are what Blob measures itself.
    budget_tokens_per_day: Mapped[int | None] = mapped_column(BigInteger)
    #: Scopes the latest update asked for that no person has approved yet. Non-empty
    #: exactly while status is `needs_review` over permissions: the consent screen shows
    #: this diff rather than asking an admin to approve blind, approving clears it, and
    #: declining removes these grants while the app keeps running on what it had.
    pending_scopes: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    updated_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class PluginCommand(Base):
    """A slash command an app provides.

    The unique index is the conflict resolution: two apps cannot both hold `/deploy` in
    one workspace, and the install that loses the race is told which name it lost.
    """

    __tablename__ = "plugin_commands"
    __table_args__ = (
        UniqueConstraint("workspace_id", "name", name="plugin_commands_name_uniq"),
        Index("plugin_commands_plugin_idx", "plugin_id"),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    plugin_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("plugins.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    usage: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class PluginSecret(Base):
    __tablename__ = "plugin_secrets"

    plugin_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("plugins.id", ondelete="CASCADE"), primary_key=True
    )
    signing_secret: Mapped[str] = mapped_column(Text, nullable=False)
    #: Shown on the app's card beside Rotate (`registry.credential_times`).
    rotated_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class PluginGrant(Base):
    __tablename__ = "plugin_grants"
    __table_args__ = (PrimaryKeyConstraint("plugin_id", "scope", name="plugin_grants_pkey"),)

    plugin_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("plugins.id", ondelete="CASCADE"), nullable=False
    )
    scope: Mapped[str] = mapped_column(Text, nullable=False)
    #: Who approved this scope, and when: the record of a grant, kept beside it. The audit
    #: log says the same until its retention sweeps it; this lasts as long as the grant.
    #: Read by nothing yet, on purpose (review of 2026-10-05, phase 8).
    granted_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    granted_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class AgentDelegation(Base):
    """Somebody the owner has let command their agent.

    An owned agent answers its owner and nobody else, which is the point of owning one —
    a personal assistant that takes instructions from the room is not personal. This is
    how that rule bends without breaking: the owner names a person, optionally in one
    channel only, and it can be taken back.

    Rows are kept and revoked rather than deleted, so "who could command this, and when"
    stays answerable. The partial unique index is on the live ones only, which is what
    lets the same pair be granted again after a revoke.
    """

    __tablename__ = "agent_delegations"
    __table_args__ = (
        Index(
            "agent_delegations_live",
            "plugin_id",
            "grantee_user_id",
            "channel_id",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
        Index("agent_delegations_grantee", "grantee_user_id"),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    plugin_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("plugins.id", ondelete="CASCADE"), nullable=False
    )
    grantee_user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    #: One channel, or NULL for anywhere the agent already is.
    channel_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="CASCADE")
    )
    #: Who lent it: its owner at the time (`/allow` is the owner's alone). An agent can
    #: change hands, so this keeps whose loan it was for as long as the loan lasts. Read by
    #: nothing yet, on purpose (review of 2026-10-05, phase 8).
    granted_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    revoked_at: Mapped[Any | None] = mapped_column(Timestamp)


class AgentFollow(Base):
    """A channel an agent follows: it hears people's messages there without a mention.

    Set by an admin, per agent and channel (ADR 0026). Each message a person posts in the
    channel is handed to the agent marked as not addressed to it — read tools only, a
    cooldown and a daily cap — so it can stay quiet unless it has something to add.
    Following is not membership: the bot must already be in the channel, and leaving it
    is not unfollowing it.
    """

    __tablename__ = "agent_follows"
    __table_args__ = (
        Index("agent_follows_channel", "channel_id"),
        CheckConstraint(
            "hears IN ('everything', 'files', 'unanswered')", name="agent_follows_hears_check"
        ),
        CheckConstraint(
            "(hears = 'unanswered') = (quiet_minutes IS NOT NULL)"
            " AND (quiet_minutes IS NULL OR quiet_minutes BETWEEN 15 AND 1440)",
            name="agent_follows_quiet_check",
        ),
    )

    plugin_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("plugins.id", ondelete="CASCADE"), primary_key=True
    )
    channel_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    #: The admin who switched it on, kept for the audit trail's sake.
    created_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    #: What it hears there (migration 0073): `everything` a person posts, only messages
    #: with a `files`, or only a question nobody has answered within `quiet_minutes`
    #: (`unanswered`), which a cron hands it rather than the message's posting.
    hears: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'everything'"))
    quiet_minutes: Mapped[int | None] = mapped_column(Integer)


class AgentNote(Base):
    """Something an agent chose to remember, in words people can read (M2 · A8).

    Beside the AG-UI state blob (`agent_state`), which is the agent's own and opaque, a note
    is a sentence it decided to keep — and so something a person can read, correct and
    remove. Keyed as that blob is (ADR 0024): the conversation's for the workspace's agent
    (`person_id` NULL), one person's for an agent somebody owns.
    """

    __tablename__ = "agent_notes"
    __table_args__ = (
        Index("agent_notes_scope", "plugin_id", "channel_id", "person_id", text("created_at DESC")),
        Index("agent_notes_person", "person_id", postgresql_where=text("person_id IS NOT NULL")),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    plugin_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("plugins.id", ondelete="CASCADE"), nullable=False
    )
    channel_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    person_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE")
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    updated_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class ModelCall(Base):
    """One call Blob made to its own model (M2 · A9) — a catch-up or a thread summary.

    Agents report their own usage on their runs (`agent_runs.usage`); this is the other
    half of what a workspace spends, the part that is Blob's: who asked, which feature,
    which model, and the provider's token counts. Nothing of what was sent or answered.
    """

    __tablename__ = "model_calls"
    __table_args__ = (
        CheckConstraint("feature IN ('catchup', 'summary')", name="model_calls_feature_check"),
        CheckConstraint(
            "input_tokens >= 0 AND output_tokens >= 0", name="model_calls_tokens_check"
        ),
        Index("model_calls_recent", "workspace_id", text("created_at DESC")),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    feature: Mapped[str] = mapped_column(Text, nullable=False)
    user_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    model: Mapped[str] = mapped_column(Text, nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class Decision(Base):
    """Something a conversation settled, recorded so it outlives the scroll.

    Rooted in the message it was settled in — the source a reader can go back to — and in
    that message's channel, under that channel's membership: a private channel's decisions
    are as private as its messages. A person records one, from a message, a summary or
    `/decision`; an agent may only propose one, and it is recorded in the name of the person
    who approved it (`proposed_by` keeps which agent asked). Revoked rather than deleted: a
    decision that no longer stands is still part of how the team got where it is.
    """

    __tablename__ = "decisions"
    __table_args__ = (
        UniqueConstraint("workspace_id", "client_id", name="decisions_client_uniq"),
        # A message is the source of at most one standing decision, and the message list
        # asks this index for every row it draws.
        Index(
            "decisions_message_live",
            "message_id",
            unique=True,
            postgresql_where=text("revoked_at IS NULL AND message_id IS NOT NULL"),
        ),
        Index("decisions_channel", "channel_id", text("created_at DESC")),
        Index("decisions_workspace", "workspace_id", text("created_at DESC")),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    channel_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    message_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="SET NULL")
    )
    #: The thread it was settled in, when it was settled in one.
    thread_root_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("messages.id", ondelete="SET NULL")
    )
    #: What was decided, in one line.
    title: Mapped[str] = mapped_column(Text, nullable=False)
    #: Why, if anybody said.
    rationale: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    decided_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    #: The agent that proposed it, when one did; a person approved it either way.
    proposed_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("plugins.id", ondelete="SET NULL")
    )
    #: The client's id for the write, so a retry records nothing twice.
    client_id: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    updated_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    revoked_at: Mapped[Any | None] = mapped_column(Timestamp)
    revoked_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )


class McpServer(Base):
    """A server an admin connected, whose tools chosen agents may use (ADR 0027).

    Blob is the MCP client: it lists the server's tools when an admin connects or
    refreshes it, offers them to the agents granted the server, and makes every call
    itself with the credential in `mcp_server_secrets`. `era` and `protocol_version` are
    what the server last answered with, so a call need not probe again.
    """

    __tablename__ = "mcp_servers"
    __table_args__ = (
        UniqueConstraint("workspace_id", "slug", name="mcp_servers_slug_uniq"),
        Index("mcp_servers_name_uniq", "workspace_id", func.lower(text("name")), unique=True),
        CheckConstraint("era IN ('modern', 'legacy')", name="mcp_servers_era_check"),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    #: What people call it. Unique in the workspace, whatever the case.
    name: Mapped[str] = mapped_column(Text, nullable=False)
    #: The prefix of its tools' names as agents see them (`github__create_issue`). Made
    #: from the name once, and never changed: lowercase letters, digits and hyphens.
    slug: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    era: Mapped[str | None] = mapped_column(Text)
    protocol_version: Mapped[str | None] = mapped_column(Text)
    #: What the server says it is (`serverInfo`). Shown, never trusted.
    server_name: Mapped[str | None] = mapped_column(Text)
    server_version: Mapped[str | None] = mapped_column(Text)
    #: When its tools were last listed.
    checked_at: Mapped[Any | None] = mapped_column(Timestamp)
    last_error: Mapped[str | None] = mapped_column(Text)
    last_error_at: Mapped[Any | None] = mapped_column(Timestamp)
    created_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    updated_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class McpServerSecret(Base):
    """The header a server is called with, apart from the server's row as an app's signing
    secret is (`plugin_secrets`): read where a request is made, and never returned."""

    __tablename__ = "mcp_server_secrets"

    server_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("mcp_servers.id", ondelete="CASCADE"), primary_key=True
    )
    header_name: Mapped[str] = mapped_column(Text, nullable=False)
    header_value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class McpServerTool(Base):
    """One tool a server listed, as Blob checked it, and whether agents may call it.

    `policy` is the admin's: `off`, or how a call waits for the person who asked — every
    time, only outside the agent's DM with them, or never. It starts at `auto_everywhere`
    for a tool the server says only reads (`read_only`) and at `ask` for anything else.
    """

    __tablename__ = "mcp_server_tools"
    __table_args__ = (
        PrimaryKeyConstraint("server_id", "name", name="mcp_server_tools_pkey"),
        CheckConstraint(
            "policy IN ('off', 'ask', 'auto_in_dm', 'auto_everywhere')",
            name="mcp_server_tools_policy_check",
        ),
    )

    server_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("mcp_servers.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    #: The server's own order, kept so an agent is offered the same list every run.
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    input_schema: Mapped[Any] = mapped_column(JSONB, nullable=False)
    read_only: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    policy: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'ask'"))


class AgentMcpServer(Base):
    """An agent an admin let use a server's tools (ADR 0027)."""

    __tablename__ = "agent_mcp_servers"
    __table_args__ = (Index("agent_mcp_servers_server", "server_id"),)

    plugin_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("plugins.id", ondelete="CASCADE"), primary_key=True
    )
    server_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("mcp_servers.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    created_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class BotToken(Base):
    __tablename__ = "bot_tokens"
    __table_args__ = (Index("bot_tokens_plugin", "plugin_id"),)

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    plugin_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("plugins.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    last_used_at: Mapped[Any | None] = mapped_column(Timestamp)
    revoked_at: Mapped[Any | None] = mapped_column(Timestamp)


class PluginDelivery(Base):
    """The outbox. Written in the transaction that caused the event, drained by the worker."""

    __tablename__ = "plugin_deliveries"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'delivered', 'failed', 'dead')",
            name="plugin_deliveries_status_check",
        ),
        Index(
            "plugin_deliveries_due",
            "next_attempt_at",
            postgresql_where=text("status = 'pending'"),
        ),
        Index("plugin_deliveries_plugin", "plugin_id", text("id DESC")),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    plugin_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("plugins.id", ondelete="CASCADE"), nullable=False
    )
    event: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pending'"))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    next_attempt_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    last_status_code: Mapped[int | None] = mapped_column(Integer)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    delivered_at: Mapped[Any | None] = mapped_column(Timestamp)
    #: The conversation it came from, so the log shows the payload only to an admin who
    #: can see that conversation (M3 · C3, migration 0072). Null for one from none.
    channel_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("channels.id", ondelete="SET NULL")
    )


class FeedbackTicket(Base):
    """Added by 0007. A bug report, feature request or note, with its diagnostics."""

    __tablename__ = "feedback_tickets"
    __table_args__ = (
        CheckConstraint("kind IN ('bug', 'feedback', 'feature')", name="feedback_kind_valid"),
        CheckConstraint("status IN ('open', 'closed')", name="feedback_status_valid"),
        Index("feedback_tickets_recent", "workspace_id", text("created_at DESC")),
        Index(
            "feedback_tickets_open",
            "workspace_id",
            text("created_at DESC"),
            postgresql_where=text("status = 'open'"),
        ),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    reporter_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'open'"))
    environment: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    console_log: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    snapshot_key: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    resolved_at: Mapped[Any | None] = mapped_column(Timestamp)
    resolved_by: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="SET NULL")
    )


class McpToken(Base):
    """A person's own assistant, holding their permissions from outside the browser.

    Not a bot: the token resolves to a `users` row, so every tool call runs the same
    channel check a browser tab runs and there is no second answer to "what can it see?".
    """

    __tablename__ = "mcp_tokens"
    __table_args__ = (
        CheckConstraint(
            "scopes <@ ARRAY['read', 'write']::text[] AND 'read' = ANY(scopes)",
            name="mcp_tokens_scopes_check",
        ),
        Index(
            "mcp_tokens_owner",
            "user_id",
            text("created_at DESC"),
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    scopes: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{read}'::text[]")
    )
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    last_used_at: Mapped[Any | None] = mapped_column(Timestamp)
    revoked_at: Mapped[Any | None] = mapped_column(Timestamp)
    #: When it stops resolving (migration 0051): chosen at minting, 30 to 365 days out.
    expires_at: Mapped[Any | None] = mapped_column(Timestamp)
    #: The OAuth grant that minted it (migration 0059), for an assistant that connected
    #: with a sign-in rather than a pasted token. Such a token lives an hour.
    grant_id: Mapped[str | None] = mapped_column(
        UUIDStr, ForeignKey("oauth_grants.id", ondelete="CASCADE")
    )


class OAuthClient(Base):
    """An assistant that may ask a person to connect it (ADR 0029): one that registered
    itself (`registered`, RFC 7591, kept for backwards compatibility) or one known by the
    metadata document its `client_id` URL serves (`metadata`, the 2026 default)."""

    __tablename__ = "oauth_clients"
    __table_args__ = (
        CheckConstraint("kind IN ('registered', 'metadata')", name="oauth_clients_kind_check"),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    #: As the client presents it: a random string Blob issued, or the metadata URL.
    client_id: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    #: What the client calls itself. Its own word: the consent screen says whose domain
    #: vouches for it, which is only ever the metadata URL's host.
    client_name: Mapped[str] = mapped_column(Text, nullable=False)
    client_uri: Mapped[str | None] = mapped_column(Text)
    redirect_uris: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    #: When a metadata document was last fetched, for its cache.
    fetched_at: Mapped[Any | None] = mapped_column(Timestamp)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


class OAuthGrant(Base):
    """A person's yes to one assistant: what it may do as them, until they take it back."""

    __tablename__ = "oauth_grants"
    __table_args__ = (
        CheckConstraint(
            "scopes <@ ARRAY['read', 'write']::text[] AND 'read' = ANY(scopes)",
            name="oauth_grants_scopes_check",
        ),
        Index("oauth_grants_person", "user_id", postgresql_where=text("revoked_at IS NULL")),
    )

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    client_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("oauth_clients.id", ondelete="CASCADE"), nullable=False
    )
    scopes: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())
    last_used_at: Mapped[Any | None] = mapped_column(Timestamp)
    revoked_at: Mapped[Any | None] = mapped_column(Timestamp)


class OAuthRefreshToken(Base):
    """One link of a grant's refresh chain. Used once: presenting a used one again is
    somebody replaying a stolen token, and ends the whole grant (OAuth 2.1 §4.3.1)."""

    __tablename__ = "oauth_refresh_tokens"
    __table_args__ = (Index("oauth_refresh_tokens_grant", "grant_id"),)

    id: Mapped[str] = mapped_column(UUIDStr, primary_key=True)
    grant_id: Mapped[str] = mapped_column(
        UUIDStr, ForeignKey("oauth_grants.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    expires_at: Mapped[Any] = mapped_column(Timestamp, nullable=False)
    used_at: Mapped[Any | None] = mapped_column(Timestamp)
    created_at: Mapped[Any] = mapped_column(Timestamp, nullable=False, server_default=_now())


__all__ = [
    "AccountEvent",
    "AgentFollow",
    "AgentMcpServer",
    "AgentNote",
    "AgentTask",
    "Attachment",
    "AuditEvent",
    "Base",
    "BotToken",
    "Call",
    "CallParticipant",
    "Channel",
    "ChannelMember",
    "CustomEmoji",
    "Decision",
    "Draft",
    "Export",
    "FeedbackTicket",
    "Invite",
    "McpServer",
    "McpServerSecret",
    "McpServerTool",
    "Message",
    "ModelCall",
    "NotificationMail",
    "OAuthClient",
    "OAuthGrant",
    "OAuthRefreshToken",
    "Passkey",
    "PasskeyOwner",
    "PasswordReset",
    "Plugin",
    "PluginDelivery",
    "PluginGrant",
    "PluginSecret",
    "PushSubscription",
    "Reaction",
    "ReadState",
    "Session",
    "SsoIdentity",
    "SsoProvider",
    "SsoProviderSecret",
    "String",
    "Theme",
    "ThreadSubscription",
    "ThreadSummary",
    "User",
    "Webhook",
    "WorkReview",
    "Workspace",
    "WorkspaceSettings",
]
