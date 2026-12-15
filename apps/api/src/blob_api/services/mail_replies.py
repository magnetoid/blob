"""Reply by email (ADR 0044): a reply to an away email becomes the person's message.

The away email names its conversation in its own `Message-ID` — `<blob-reply.{token}@…>` —
and every mail program copies that into the reply's `In-Reply-To` and `References`. The
token is a capability: one person may post in one conversation for a week. It is signed
under a key derived for this purpose alone, and it is nothing more than permission to
*ask*: every rule a message from the app meets is checked again when the reply arrives.

This module knows nothing of IMAP. `jobs/mail_replies.py` reads the mailbox and hands each
reply's bytes to `receive`; a server that delivered mail straight to Blob would call the
same function.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import struct
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email import policy
from email.message import Message
from email.parser import BytesParser
from typing import Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db.engine import session_scope, transaction
from ..lib import mail, rate_limit
from ..lib.errors import AppError
from ..lib.ids import new_id
from ..lib.mail import sender_domain
from ..lib.mail_reply_text import parse
from ..schemas.requests import MESSAGE_MAX_LENGTH
from . import agent_files
from . import channels as channel_service
from . import messages as message_service
from .passkeys import two_step_required

log = logging.getLogger("blob.mail_replies")

#: How long a reply token can be answered. A week covers the weekend and a short trip;
#: past it the email is old news and the person is asked to open Blob.
TOKEN_TTL = timedelta(days=7)

_VERSION = 1
_PAYLOAD = struct.Struct(">B16s16s16sI")
_MAC_BYTES = 16
_NO_THREAD = bytes(16)
_IN_HEADER = re.compile(r"<blob-reply\.([A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)@[^>\s]+>")


@dataclass(frozen=True, slots=True)
class Target:
    """Whom a token lets post, where, and until when."""

    user_id: str
    channel_id: str
    thread_root_id: str | None
    expires_at: datetime

    def expired(self, now: datetime) -> bool:
        return now > self.expires_at


def _key() -> bytes:
    # Its own derivation, like the unsubscribe token's: neither can ever verify as the
    # other, whatever shape the two payloads happen to take.
    return hmac.new(settings.SESSION_SECRET.encode(), b"blob:mail-reply", hashlib.sha256).digest()


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _mac(payload: bytes) -> bytes:
    return hmac.new(_key(), payload, hashlib.sha256).digest()[:_MAC_BYTES]


def reply_token(user_id: str, channel_id: str, thread_root_id: str | None, *, now: datetime) -> str:
    """A token for one person to answer in one conversation (or one thread) for a week."""
    expires = int((now + TOKEN_TTL).timestamp())
    payload = _PAYLOAD.pack(
        _VERSION,
        uuid.UUID(user_id).bytes,
        uuid.UUID(channel_id).bytes,
        uuid.UUID(thread_root_id).bytes if thread_root_id else _NO_THREAD,
        expires,
    )
    return f"{_b64(payload)}.{_b64(_mac(payload))}"


def read_reply_token(token: str) -> Target | None:
    """What a token permits, or None for anything forged or malformed — one answer for
    every failure. Expiry is not checked here: an expired reply is told so, a forged one
    is not answered at all."""
    try:
        body, signature = token.split(".")
        payload = _unb64(body)
        if not hmac.compare_digest(_unb64(signature), _mac(payload)):
            return None
        version, user, channel, root, expires = _PAYLOAD.unpack(payload)
    except (ValueError, struct.error):
        return None
    if version != _VERSION:
        return None
    return Target(
        user_id=str(uuid.UUID(bytes=user)),
        channel_id=str(uuid.UUID(bytes=channel)),
        thread_root_id=None if root == _NO_THREAD else str(uuid.UUID(bytes=root)),
        expires_at=datetime.fromtimestamp(expires, UTC),
    )


def message_id_for(token: str) -> str:
    """The away email's own `Message-ID`, which carries its token back in the reply."""
    return f"<blob-reply.{token}@{sender_domain()}>"


def token_in(headers: Message) -> str | None:
    """The token a reply answers: `In-Reply-To` first, which names the one mail it answers;
    else the last of `References` that is ours, which is the nearest ancestor."""
    for found in _IN_HEADER.findall(str(headers.get("In-Reply-To") or "")):
        return str(found)
    references = _IN_HEADER.findall(str(headers.get("References") or ""))
    return str(references[-1]) if references else None


# ─── receiving one reply ──────────────────────────────────────────────────────────────

#: What became of a mail. The first six are kept in `mail_replies`; `ignored` (not ours,
#: or forged) and `duplicate` (handled before) leave no trace.
Outcome = Literal[
    "posted",
    "refused",
    "refused_sender",
    "dropped_auto",
    "dropped",
    "failed",
    "ignored",
    "duplicate",
]

#: How long a ledger row is kept: long enough for Health's counts and a question about
#: last week, not a record of who wrote when.
KEEP = timedelta(days=30)

#: What a refused person is told, by reason code. Only what they already knew — they hold
#: an email from that conversation — and nothing about who is in it now.
REFUSALS: dict[str, str] = {
    "expired": "That email is more than a week old. Open Blob to answer.",
    "sender": (
        "A reply to your Blob email came from a different address than yours, so it was "
        "not posted. Replies have to come from the address Blob writes to."
    ),
    "two_step": ("Reply by email is off for accounts with two-step sign-in. Open Blob to answer."),
    "rate": "Too many replies by email this hour. Open Blob to answer.",
    "not_member": "You are no longer in that conversation.",
    "archived": "That channel has been archived, so nothing more can be posted in it.",
    "posting_restricted": "Only admins post there. Reply in a thread in Blob to join in.",
    "mention_restricted": "Only admins can use @channel, @here or @everyone there.",
    "root_deleted": "The message you replied to has been deleted.",
    "empty": "There was no text above the quoted message, so nothing was posted.",
    "too_long": "That reply is too long for one message. Open Blob to send it in parts.",
    "failed": "Your reply could not be posted. Open Blob to send it.",
    "too_large": "That reply is larger than 25 MB, so nothing was posted. Open Blob to send it.",
}


def mail_hash(mail_id: str | None, raw: bytes) -> str:
    """The key a mail is handled once by: its own Message-ID, or its bytes if it has none."""
    source = mail_id.strip().encode() if mail_id else raw
    return hashlib.sha256(source).hexdigest()


def _headers(raw: bytes) -> Message:
    return BytesParser(policy=policy.default).parsebytes(raw, headersonly=True)


async def already_handled(mail_id: str | None, raw: bytes = b"") -> bool:
    async with session_scope() as session:
        row = (
            await session.execute(
                text("SELECT 1 FROM mail_replies WHERE mail_id_hash = :hash"),
                {"hash": mail_hash(mail_id, raw)},
            )
        ).fetchone()
    return row is not None


@dataclass(slots=True)
class _Person:
    user_id: str
    workspace_id: str
    email: str
    channel_name: str | None
    member: bool
    archived: bool
    root_ok: bool


async def _person(session: AsyncSession, target: Target) -> _Person | None:
    """The token's person, if still an active human, and where they stand in its room."""
    row = (
        await session.execute(
            text(
                """
                SELECT u.id, u.workspace_id, u.email, c.name AS channel_name,
                       c.id IS NOT NULL AS channel_exists,
                       cm.user_id IS NOT NULL AS member,
                       c.archived_at IS NOT NULL AS archived,
                       (cast(:root_id AS uuid) IS NULL
                        OR (r.id IS NOT NULL AND r.deleted_at IS NULL)) AS root_ok
                  FROM users u
                  LEFT JOIN channels c
                         ON c.id = :channel_id AND c.workspace_id = u.workspace_id
                  LEFT JOIN channel_members cm
                         ON cm.channel_id = c.id AND cm.user_id = u.id
                  LEFT JOIN messages r
                         ON r.id = cast(:root_id AS uuid) AND r.channel_id = c.id
                 WHERE u.id = :user_id
                   AND u.deactivated_at IS NULL
                   AND u.bot_plugin_id IS NULL
                """
            ),
            {
                "user_id": target.user_id,
                "channel_id": target.channel_id,
                "root_id": target.thread_root_id,
            },
        )
    ).fetchone()
    if row is None:
        return None
    return _Person(
        user_id=str(row.id),
        workspace_id=str(row.workspace_id),
        email=str(row.email),
        channel_name=row.channel_name,
        member=bool(row.channel_exists and row.member),
        archived=bool(row.archived),
        root_ok=bool(row.root_ok),
    )


async def _record(
    *,
    key: str,
    outcome: str,
    user_id: str | None = None,
    workspace_id: str | None = None,
    reason: str | None = None,
    session: AsyncSession | None = None,
    message_id: str | None = None,
) -> None:
    sql = text(
        """
        INSERT INTO mail_replies
               (id, mail_id_hash, user_id, workspace_id, outcome, reason, message_id)
        VALUES (:id, :hash, :user_id, :workspace_id, :outcome, :reason, :message_id)
        ON CONFLICT (mail_id_hash) DO NOTHING
        """
    )
    params = {
        "id": new_id(),
        "hash": key,
        "user_id": user_id,
        "workspace_id": workspace_id,
        "outcome": outcome,
        "reason": reason,
        "message_id": message_id,
    }
    if session is not None:
        await session.execute(sql, params)
        return
    async with transaction() as (own, _after):
        await own.execute(sql, params)


async def notice(user_id: str, to: str, in_reply_to: str | None, body: str) -> None:
    """Tell the person what became of their reply. Always to the account's own address,
    never to whatever the reply said it was from; at most five an hour; never retried."""
    try:
        await rate_limit.consume("mail_reply_notice", user_id)
    except AppError:
        return
    headers = {
        # RFC 3834: this answers a person's mail; nothing should answer it in turn.
        "Auto-Submitted": "auto-replied",
        "X-Auto-Response-Suppress": "All",
    }
    if in_reply_to:
        headers["In-Reply-To"] = in_reply_to
        headers["References"] = in_reply_to
    await mail.send_mail(to, "Your reply to Blob", body + "\n", headers=headers)


async def _refuse(
    person: _Person, key: str, reason: str, mail_id: str | None, *, outcome: str = "refused"
) -> Outcome:
    await _record(
        key=key,
        outcome=outcome,
        user_id=person.user_id,
        workspace_id=person.workspace_id,
        reason=reason,
    )
    await notice(person.user_id, person.email, mail_id, REFUSALS[reason])
    log.info("reply by email refused (%s)", reason)
    return "refused_sender" if outcome == "refused_sender" else "refused"


async def receive(raw: bytes, *, now: datetime | None = None) -> Outcome:
    """Post one reply, or say why not. Raises only for the unexpected — a database or
    storage failure — so the caller leaves the mail where it is and asks again."""
    now = now or datetime.now(UTC)
    token = token_in(_headers(raw))
    target = read_reply_token(token) if token else None
    if target is None:
        return "ignored"

    parsed = parse(raw, reply_to=settings.reply_to_address)
    key = mail_hash(parsed.message_id, raw)
    if await already_handled(parsed.message_id, raw):
        return "duplicate"
    if parsed.automatic:
        await _record(key=key, outcome="dropped_auto", user_id=None)
        return "dropped_auto"

    async with session_scope() as session:
        person = await _person(session, target)
        two_step = person is not None and await two_step_required(session, person.email)
    if person is None:
        await _record(key=key, outcome="dropped")
        return "dropped"
    if target.expired(now):
        return await _refuse(person, key, "expired", parsed.message_id)
    if not parsed.sender or parsed.sender.lower() != person.email.lower():
        return await _refuse(person, key, "sender", parsed.message_id, outcome="refused_sender")
    if two_step:
        return await _refuse(person, key, "two_step", parsed.message_id)
    try:
        await rate_limit.consume("mail_reply", person.user_id)
    except AppError:
        return await _refuse(person, key, "rate", parsed.message_id)

    if not person.member:
        return await _refuse(person, key, "not_member", parsed.message_id)
    if person.archived:
        return await _refuse(person, key, "archived", parsed.message_id)
    if not person.root_ok:
        return await _refuse(person, key, "root_deleted", parsed.message_id)
    body = parsed.text
    if len(body) > MESSAGE_MAX_LENGTH:
        return await _refuse(person, key, "too_long", parsed.message_id)
    try:
        async with session_scope() as session:
            await _may_post(session, person, target, body)
    except AppError as refusal:
        return await _refuse(person, key, _reason_of(refusal), parsed.message_id)

    # Files only now, after every check that could refuse: nothing is stored for somebody
    # who may not post. A file that fails its checks is a line in the notice, never the
    # reason the words are lost.
    stored = await agent_files.store(
        workspace_id=person.workspace_id, uploader_id=person.user_id, files=parsed.files
    )
    if not body and not stored.attachment_ids:
        return await _refuse(person, key, "empty", parsed.message_id)

    try:
        async with transaction() as (session, after):
            await _may_post(session, person, target, body)
            result = await message_service.send(
                session,
                workspace_id=person.workspace_id,
                channel_id=target.channel_id,
                author_id=person.user_id,
                body=body,
                # The mail's own id: a mailbox read twice finds the message already there.
                client_msg_id=f"mail:{key}",
                thread_root_id=target.thread_root_id,
                attachment_ids=stored.attachment_ids,
            )
            await message_service.announce(
                session,
                after,
                result,
                workspace_id=person.workspace_id,
                channel_id=target.channel_id,
            )
            await _record(
                session=session,
                key=key,
                outcome="posted",
                user_id=person.user_id,
                workspace_id=person.workspace_id,
                message_id=result.message.id,
            )
    except AppError as refusal:
        # Something changed between the check and the send — the person left, say.
        return await _refuse(person, key, _reason_of(refusal), parsed.message_id)

    if stored.notes:
        await notice(
            person.user_id,
            person.email,
            parsed.message_id,
            "Your reply was posted, but:\n\n" + "\n".join(stored.notes).replace("`", ""),
        )
    return "posted"


async def _may_post(session: AsyncSession, person: _Person, target: Target, body: str) -> None:
    """The app's own checks, the same ones the scheduled send runs before posting."""
    await channel_service.assert_channel_access(
        session, person.user_id, target.channel_id, require_member=True, require_writable=True
    )
    await message_service.assert_may_post(
        session,
        author_id=person.user_id,
        workspace_id=person.workspace_id,
        channel_id=target.channel_id,
        body=body,
        thread_root_id=target.thread_root_id,
    )


def _reason_of(refusal: AppError) -> str:
    if refusal.code in ("posting_restricted", "mention_restricted"):
        return refusal.code
    if "archived" in refusal.message:
        return "archived"
    if "thread" in refusal.message:
        return "root_deleted"
    return "not_member"


async def give_up(raw: bytes, *, reason: str = "failed") -> None:
    """Settle a mail without posting it: one that failed three times, or one too large to
    fetch. Recorded, and its person told, so one bad mail cannot hold the mailbox — or
    leave somebody thinking they answered. `raw` may be the headers alone."""
    headers = _headers(raw)
    token = token_in(headers)
    target = read_reply_token(token) if token else None
    mail_id = str(headers.get("Message-ID") or "").strip() or None
    key = mail_hash(mail_id, raw)
    if target is None:
        return
    async with session_scope() as session:
        person = await _person(session, target)
    if person is None:
        await _record(key=key, outcome="failed", reason=reason)
        return
    await _refuse(
        person, key, reason, mail_id, outcome="failed" if reason == "failed" else "refused"
    )


# ─── what an admin sees ───────────────────────────────────────────────────────────────


async def counts(session: AsyncSession, workspace_id: str, since: datetime) -> tuple[int, int]:
    """Posted and refused replies in this workspace since `since`."""
    row = (
        await session.execute(
            text(
                """
                SELECT count(*) FILTER (WHERE outcome = 'posted') AS posted,
                       count(*) FILTER (WHERE outcome IN ('refused', 'refused_sender', 'failed'))
                         AS refused
                  FROM mail_replies
                 WHERE workspace_id = :ws AND received_at >= cast(:since AS timestamptz)
                """
            ),
            {"ws": workspace_id, "since": since},
        )
    ).fetchone()
    return (int(row.posted), int(row.refused)) if row is not None else (0, 0)


async def prune(session: AsyncSession, now: datetime) -> None:
    await session.execute(
        text("DELETE FROM mail_replies WHERE received_at < cast(:cutoff AS timestamptz)"),
        {"cutoff": now - KEEP},
    )
