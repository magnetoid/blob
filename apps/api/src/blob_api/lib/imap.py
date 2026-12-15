"""The one module that speaks IMAP (ADR 0044): read the mailbox replies to Blob's email
arrive in.

Python's own `imaplib`, synchronous, run in a thread by the caller: a minute cron needs
no IDLE, and the standard library needs no new dependency. Everything here only *reads*
unless told otherwise — headers and bodies are fetched with `BODY.PEEK`, which leaves a
mail unread — so a person who shares the mailbox sees their own mail exactly as before.
Only `mark_handled` changes anything, and the caller calls it only for Blob's own replies.
"""

from __future__ import annotations

import imaplib
import re
import ssl
from datetime import date
from email import policy
from email.message import Message
from email.parser import BytesParser
from types import TracebackType

from ..config import settings

#: How long one command may take before the mailbox counts as unreachable.
TIMEOUT_SEC = 20.0

_UIDVALIDITY = re.compile(rb"UIDVALIDITY (\d+)")
_SIZE = re.compile(rb"RFC822\.SIZE (\d+)")
_UID = re.compile(rb"UID (\d+)")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class MailboxError(Exception):
    """The mailbox could not be reached, refused the login, or has no such folder."""


def _imap_date(day: date) -> str:
    return f"{day.day:02d}-{_MONTHS[day.month - 1]}-{day.year}"


class Mailbox:
    """A logged-in, selected mailbox. Use `open_mailbox()` and a `with` block."""

    def __init__(self, client: imaplib.IMAP4, uidvalidity: int) -> None:
        self._client = client
        self.uidvalidity = uidvalidity

    def __enter__(self) -> Mailbox:
        return self

    def __exit__(
        self,
        _type: type[BaseException] | None,
        _value: BaseException | None,
        _trace: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        _quietly_logout(self._client)

    def search_since(self, first_uid: int, since: date) -> list[int]:
        """UIDs at or after `first_uid` that arrived on or after `since`, oldest first."""
        status, data = self._client.uid("SEARCH", f"UID {first_uid}:* SINCE {_imap_date(since)}")
        if status != "OK":
            raise MailboxError("search refused")
        found = sorted({int(n) for n in (data[0] or b"").split()})
        # `n:*` always includes the highest UID even when it is below n.
        return [uid for uid in found if uid >= first_uid]

    def headers(self, uids: list[int]) -> dict[int, tuple[Message, int]]:
        """The headers that say whether a mail answers Blob, and its size, without
        marking anything read."""
        if not uids:
            return {}
        status, data = self._client.uid(
            "FETCH",
            ",".join(str(uid) for uid in uids),
            "(UID RFC822.SIZE BODY.PEEK[HEADER.FIELDS (MESSAGE-ID IN-REPLY-TO REFERENCES)])",
        )
        if status != "OK":
            raise MailboxError("fetch refused")
        found: dict[int, tuple[Message, int]] = {}
        for item in data:
            if not isinstance(item, tuple):
                continue
            meta, raw = item
            uid, size = _UID.search(meta), _SIZE.search(meta)
            if uid is None:
                continue
            parsed = BytesParser(policy=policy.default).parsebytes(raw, headersonly=True)
            found[int(uid.group(1))] = (parsed, int(size.group(1)) if size else 0)
        return found

    def fetch(self, uid: int) -> bytes:
        """One whole mail, still unread."""
        status, data = self._client.uid("FETCH", str(uid), "(BODY.PEEK[])")
        if status != "OK":
            raise MailboxError("fetch refused")
        for item in data:
            if isinstance(item, tuple):
                return bytes(item[1])
        raise MailboxError(f"no mail at uid {uid}")

    def mark_handled(self, uid: int, *, delete: bool) -> None:
        """Seen; and deleted too, when the operator asked for that."""
        flags = r"(\Seen \Deleted)" if delete else r"(\Seen)"
        status, _ = self._client.uid("STORE", str(uid), "+FLAGS", flags)
        if status != "OK":
            raise MailboxError("store refused")
        if delete:
            self._client.expunge()


def _connect() -> imaplib.IMAP4:
    host = settings.IMAP_HOST or ""
    context = ssl.create_default_context()
    if settings.IMAP_SECURE:
        return imaplib.IMAP4_SSL(host, settings.IMAP_PORT, ssl_context=context, timeout=TIMEOUT_SEC)
    client = imaplib.IMAP4(host, settings.IMAP_PORT, timeout=TIMEOUT_SEC)
    if "STARTTLS" not in client.capabilities:
        client.shutdown()
        raise MailboxError("the server does not offer STARTTLS; refusing to log in in clear")
    client.starttls(ssl_context=context)
    return client


def open_mailbox() -> Mailbox:
    """Connect, log in, select the folder. Raises `MailboxError`, never anything else."""
    try:
        client = _connect()
    except MailboxError:
        raise
    except (OSError, imaplib.IMAP4.error) as error:
        raise MailboxError(f"could not connect: {error}") from error
    try:
        client.login(settings.IMAP_USER or "", settings.IMAP_PASS or "")
        status, _ = client.select(f'"{settings.IMAP_FOLDER}"')
        if status != "OK":
            raise MailboxError(f"no folder {settings.IMAP_FOLDER}")
        _, data = client.response("UIDVALIDITY")
        match = _UIDVALIDITY.search(b" ".join(d for d in data if isinstance(d, bytes)))
        uidvalidity = int(data[0]) if data and data[0] and data[0].isdigit() else 0
        if match:
            uidvalidity = int(match.group(1))
        return Mailbox(client, uidvalidity)
    except MailboxError:
        _quietly_logout(client)
        raise
    except (OSError, imaplib.IMAP4.error) as error:
        _quietly_logout(client)
        # imaplib's own words ("LOGIN failed") and never the password, which it does not
        # put in an exception.
        raise MailboxError(str(error) or type(error).__name__) from error


def _quietly_logout(client: imaplib.IMAP4) -> None:
    try:
        client.logout()
    except Exception:  # noqa: S110
        pass


__all__ = ["TIMEOUT_SEC", "Mailbox", "MailboxError", "open_mailbox"]
