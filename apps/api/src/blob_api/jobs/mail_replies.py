"""Reading replies to Blob's email (ADR 0044), once a minute.

The mailbox may be a person's too, so the job looks at every new mail's headers and
*only* at its headers: a mail that does not carry a Blob reply token is never fetched,
flagged, moved or answered. A Blob reply is fetched, handed to `services/mail_replies`,
and marked read (or deleted, if the operator asked) once it is settled.

Where it got to is a UID kept in Redis per UIDVALIDITY. A reply that raises keeps the mark
before it, so the next minute tries it again; after three tries it is given up and its
person told, so one bad mail holds the mailbox for three minutes at most. A mailbox that
cannot be reached pauses the job for a quarter of an hour — one log line per quarter
hour, as with sending — and Health says so.
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.message import Message

from ..config import settings
from ..db.engine import transaction
from ..lib import imap
from ..lib.redis import redis
from ..services import mail_replies

log = logging.getLogger("blob.jobs.mail_replies")

PAUSE_KEY = "mail:replies:paused"
PAUSE_SEC = 15 * 60
LAST_KEY = "mail:replies:last"
#: How many new mails one tick looks at, Blob's or not.
SCAN = 50
#: A reply larger than this is refused from its headers, never fetched.
MAX_BYTES = 25 * 1024 * 1024
#: Tries before a reply that keeps failing is given up.
TRIES = 3
#: How far back a lost mark rescans. The ledger makes a rescan harmless; this keeps it short.
LOOK_BACK = timedelta(days=8)


@dataclass(slots=True)
class Check:
    at: datetime
    ok: bool
    error: str | None = None


def _mark_key(uidvalidity: int) -> str:
    return f"mail:replies:mark:{uidvalidity}"


def _tries_key(uidvalidity: int, uid: int) -> str:
    return f"mail:replies:tries:{uidvalidity}:{uid}"


async def last_check() -> Check | None:
    raw = await redis.get(LAST_KEY)
    if not raw:
        return None
    try:
        data = json.loads(raw)
        return Check(
            at=datetime.fromisoformat(data["at"]), ok=bool(data["ok"]), error=data.get("error")
        )
    except (TypeError, ValueError, KeyError):
        return None


async def _remember(now: datetime, ok: bool, error: str | None = None) -> None:
    await redis.set(LAST_KEY, json.dumps({"at": now.isoformat(), "ok": ok, "error": error}))


async def read_mail_replies(now: datetime | None = None) -> int:
    """One tick. Returns how many replies were posted."""
    if not settings.reply_by_email_enabled:
        return 0
    now = now or datetime.now(UTC)
    if await redis.get(PAUSE_KEY):
        return 0
    try:
        mailbox = await asyncio.to_thread(imap.open_mailbox)
    except imap.MailboxError as error:
        return await _paused(now, str(error))
    try:
        posted = await _read(mailbox, now)
    except imap.MailboxError as error:
        return await _paused(now, str(error))
    finally:
        await asyncio.to_thread(mailbox.close)
    async with transaction() as (session, _after):
        await mail_replies.prune(session, now)
    await _remember(now, True)
    return posted


async def _paused(now: datetime, error: str) -> int:
    await redis.set(PAUSE_KEY, "1", ex=PAUSE_SEC)
    await _remember(now, False, error[:300])
    log.warning("reply mailbox unavailable, paused for 15 minutes: %s", error)
    return 0


async def _read(mailbox: imap.Mailbox, now: datetime) -> int:
    mark_key = _mark_key(mailbox.uidvalidity)
    first = int(await redis.get(mark_key) or 1)
    uids = (await asyncio.to_thread(mailbox.search_since, first, (now - LOOK_BACK).date()))[:SCAN]
    if not uids:
        return 0
    heads = await asyncio.to_thread(mailbox.headers, uids)

    posted = 0
    mark = first
    stuck = False
    for uid in uids:
        settled = await _one(mailbox, uid, heads.get(uid))
        if settled == "posted":
            posted += 1
        if settled == "retry":
            stuck = True
        elif not stuck:
            mark = uid + 1
    await redis.set(mark_key, str(mark), ex=int(timedelta(days=30).total_seconds()))
    return posted


async def _one(mailbox: imap.Mailbox, uid: int, head: tuple[Message, int] | None) -> str:
    """Settle one mail: "skipped" (not Blob's), "posted", "settled", or "retry"."""
    if head is None:
        return "skipped"
    headers, size = head
    if mail_replies.token_in(headers) is None:
        return "skipped"
    mail_id = str(headers.get("Message-ID") or "").strip() or None
    delete = settings.IMAP_DELETE_HANDLED
    try:
        if mail_id and await mail_replies.already_handled(mail_id):
            outcome: str = "duplicate"
        elif size > MAX_BYTES:
            await mail_replies.give_up(headers.as_bytes(), reason="too_large")
            outcome = "refused"
        else:
            raw = await asyncio.to_thread(mailbox.fetch, uid)
            outcome = await mail_replies.receive(raw)
    except imap.MailboxError:
        raise
    except Exception:
        log.warning("reply by email at uid %s failed", uid, exc_info=True)
        tries = await redis.incr(_tries_key(mailbox.uidvalidity, uid))
        await redis.expire(_tries_key(mailbox.uidvalidity, uid), 86400)
        if tries < TRIES:
            return "retry"
        await mail_replies.give_up(headers.as_bytes())
        outcome = "failed"
    if outcome == "ignored":
        # A token that does not verify: not Blob's after all, so it is left as it was.
        return "skipped"
    await asyncio.to_thread(mailbox.mark_handled, uid, delete=delete)
    await redis.delete(_tries_key(mailbox.uidvalidity, uid))
    return "posted" if outcome == "posted" else "settled"


__all__ = ["LAST_KEY", "PAUSE_KEY", "Check", "last_check", "read_mail_replies"]
