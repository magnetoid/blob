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
import re
import struct
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.message import Message

from ..config import settings
from ..lib.mail import sender_domain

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
