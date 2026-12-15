"""Reading the reply mailbox (ADR 0044): only Blob's replies are touched, once each.

The mailbox here is a fake standing in for `lib/imap.Mailbox`; `receive` is the real one
where a test needs a post, and a stand-in where it needs a failure.
"""

from __future__ import annotations

import imaplib
from datetime import UTC, date, datetime
from email import policy
from email.message import EmailMessage, Message
from email.parser import BytesParser
from typing import Any

import pytest

from blob_api.config import settings
from blob_api.jobs import mail_replies as job
from blob_api.lib import imap, mail
from blob_api.lib.ids import new_id
from blob_api.lib.redis import redis
from blob_api.services import mail_replies

NOW = datetime.now(UTC)


class FakeMailbox:
    def __init__(self, mails: dict[int, bytes], uidvalidity: int = 7) -> None:
        self.mails = mails
        self.uidvalidity = uidvalidity
        self.fetched: list[int] = []
        self.handled: list[tuple[int, bool]] = []
        self.searched: list[int] = []

    def search_since(self, first_uid: int, since: date) -> list[int]:
        self.searched.append(first_uid)
        return [uid for uid in sorted(self.mails) if uid >= first_uid]

    def headers(self, uids: list[int]) -> dict[int, tuple[Message, int]]:
        return {
            uid: (
                BytesParser(policy=policy.default).parsebytes(self.mails[uid], headersonly=True),
                len(self.mails[uid]),
            )
            for uid in uids
        }

    def fetch(self, uid: int) -> bytes:
        self.fetched.append(uid)
        return self.mails[uid]

    def mark_handled(self, uid: int, *, delete: bool) -> None:
        self.handled.append((uid, delete))

    def close(self) -> None:
        pass


def personal(n: int) -> bytes:
    message = EmailMessage()
    message["From"] = "friend@example.org"
    message["Message-ID"] = f"<personal{n}@example.org>"
    message["In-Reply-To"] = "<something@example.org>"
    message.set_content("A personal mail in the shared mailbox.")
    return message.as_bytes()


def blob_reply(n: int, size: int = 0) -> bytes:
    token = mail_replies.reply_token(new_id(), new_id(), None, now=NOW)
    message = EmailMessage()
    message["From"] = "ana@example.com"
    message["Message-ID"] = f"<reply{n}@example.com>"
    message["In-Reply-To"] = mail_replies.message_id_for(token)
    message.set_content("Yes." + "x" * size)
    return message.as_bytes()


@pytest.fixture
def on(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setattr(settings, "IMAP_HOST", "imap.example.com")
    monkeypatch.setattr(settings, "IMAP_USER", "blob@example.com")
    monkeypatch.setattr(settings, "IMAP_PASS", "secret")
    state: dict[str, Any] = {"received": [], "outcome": "posted", "mailbox": None, "given_up": []}

    async def receive(raw: bytes, *, now: datetime | None = None) -> str:
        state["received"].append(raw)
        if isinstance(state["outcome"], Exception):
            raise state["outcome"]
        return str(state["outcome"])

    async def give_up(raw: bytes, *, reason: str = "failed") -> None:
        state["given_up"].append(reason)

    async def nothing_handled(*_a: Any, **_k: Any) -> bool:
        return False

    async def no_mail(*_a: Any, **_k: Any) -> bool:
        return True

    monkeypatch.setattr(mail_replies, "receive", receive)
    monkeypatch.setattr(mail_replies, "give_up", give_up)
    monkeypatch.setattr(mail_replies, "already_handled", nothing_handled)
    monkeypatch.setattr(mail, "send_mail", no_mail)
    monkeypatch.setattr(imap, "open_mailbox", lambda: state["mailbox"])
    return state


async def test_off_does_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "IMAP_HOST", None)

    def boom() -> None:
        raise AssertionError("opened a mailbox while off")

    monkeypatch.setattr(imap, "open_mailbox", boom)
    assert await job.read_mail_replies() == 0
    assert await job.last_check() is None


async def test_mail_without_token_is_never_fetched_or_flagged(on: dict[str, Any]) -> None:
    box = FakeMailbox({1: personal(1), 2: blob_reply(2), 3: personal(3)})
    on["mailbox"] = box

    assert await job.read_mail_replies() == 1

    assert box.fetched == [2]
    assert box.handled == [(2, False)]
    assert len(on["received"]) == 1


async def test_handled_mail_is_seen_not_deleted_by_default_and_deleted_when_asked(
    on: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    on["mailbox"] = FakeMailbox({1: blob_reply(1)})
    await job.read_mail_replies()
    assert on["mailbox"].handled == [(1, False)]

    monkeypatch.setattr(settings, "IMAP_DELETE_HANDLED", True)
    on["mailbox"] = FakeMailbox({1: blob_reply(1)}, uidvalidity=8)
    await job.read_mail_replies()
    assert on["mailbox"].handled == [(1, True)]


async def test_mark_advances_and_is_kept_per_uidvalidity(on: dict[str, Any]) -> None:
    box = FakeMailbox({4: personal(4), 9: blob_reply(9)})
    on["mailbox"] = box
    await job.read_mail_replies()
    assert await redis.get("mail:replies:mark:7") in ("10", b"10")

    await job.read_mail_replies()
    assert box.searched == [1, 10]
    assert box.fetched == [9]

    other = FakeMailbox({4: personal(4), 9: blob_reply(9)}, uidvalidity=99)
    on["mailbox"] = other
    await job.read_mail_replies()
    assert other.searched == [1], "a new UIDVALIDITY starts again; the ledger keeps it harmless"


async def test_scans_at_most_fifty(on: dict[str, Any]) -> None:
    box = FakeMailbox({uid: personal(uid) for uid in range(1, 80)})
    on["mailbox"] = box
    await job.read_mail_replies()
    assert await redis.get("mail:replies:mark:7") in ("51", b"51")


async def test_already_in_ledger_is_flagged_without_fetch(
    on: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def handled(*_a: Any, **_k: Any) -> bool:
        return True

    monkeypatch.setattr(mail_replies, "already_handled", handled)
    box = FakeMailbox({1: blob_reply(1)})
    on["mailbox"] = box
    assert await job.read_mail_replies() == 0
    assert box.fetched == []
    assert box.handled == [(1, False)]


async def test_over_25mb_refused_from_headers(
    on: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(job, "MAX_BYTES", 1000)
    box = FakeMailbox({1: blob_reply(1, size=2000)})
    on["mailbox"] = box
    await job.read_mail_replies()
    assert box.fetched == []
    assert on["given_up"] == ["too_large"]
    assert box.handled == [(1, False)]


async def test_forged_token_left_untouched(on: dict[str, Any]) -> None:
    on["outcome"] = "ignored"
    box = FakeMailbox({1: blob_reply(1)})
    on["mailbox"] = box
    await job.read_mail_replies()
    assert box.handled == []


async def test_raising_mail_retried_then_given_up_after_three(on: dict[str, Any]) -> None:
    on["outcome"] = RuntimeError("storage is down")
    box = FakeMailbox({1: blob_reply(1), 2: personal(2), 3: blob_reply(3)})
    on["mailbox"] = box

    await job.read_mail_replies()
    await job.read_mail_replies()
    assert box.handled == []
    assert await redis.get("mail:replies:mark:7") in ("1", b"1"), "held before the failing mail"
    assert box.fetched.count(3) == 2, "mails after it are still tried each minute"

    await job.read_mail_replies()
    assert on["given_up"] == ["failed", "failed"]
    assert sorted(uid for uid, _ in box.handled) == [1, 3]
    assert await redis.get("mail:replies:mark:7") in ("4", b"4")


async def test_login_failure_pauses_fifteen_minutes_and_records_error(
    on: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse() -> None:
        raise imap.MailboxError("LOGIN failed")

    monkeypatch.setattr(imap, "open_mailbox", refuse)
    assert await job.read_mail_replies() == 0
    assert 0 < await redis.ttl(job.PAUSE_KEY) <= 900
    check = await job.last_check()
    assert check is not None and not check.ok and check.error == "LOGIN failed"
    assert "secret" not in (check.error or "")

    monkeypatch.setattr(imap, "open_mailbox", lambda: FakeMailbox({}))
    assert await job.read_mail_replies() == 0
    check = await job.last_check()
    assert check is not None and not check.ok, "paused: the mailbox is not asked again yet"


async def test_a_good_tick_is_recorded(on: dict[str, Any]) -> None:
    on["mailbox"] = FakeMailbox({})
    await job.read_mail_replies()
    check = await job.last_check()
    assert check is not None and check.ok and check.error is None


def test_starttls_required_when_not_secure(monkeypatch: pytest.MonkeyPatch) -> None:
    class Plain:
        capabilities = ("IMAP4REV1", "LOGINDISABLED")

        def __init__(self, *_a: Any, **_k: Any) -> None:
            pass

        def shutdown(self) -> None:
            pass

    monkeypatch.setattr(settings, "IMAP_HOST", "imap.example.com")
    monkeypatch.setattr(settings, "IMAP_SECURE", False)
    monkeypatch.setattr(imaplib, "IMAP4", Plain)
    with pytest.raises(imap.MailboxError, match="STARTTLS"):
        imap.open_mailbox()


class FakeClient:
    """`imaplib.IMAP4` as `lib/imap.Mailbox` uses it: UID commands, recorded."""

    def __init__(self, fail: BaseException | None = None) -> None:
        self.commands: list[tuple[str, ...]] = []
        self.fail = fail
        self.expunged = False

    def uid(self, command: str, *args: str) -> tuple[str, list[Any]]:
        self.commands.append((command, *args))
        if self.fail is not None:
            raise self.fail
        return "OK", [None]

    def expunge(self) -> tuple[str, list[Any]]:
        self.expunged = True
        return "OK", [None]


def test_delete_with_uidplus_expunges_only_that_uid() -> None:
    client = FakeClient()
    imap.Mailbox(client, 7, uidplus=True).mark_handled(42, delete=True)  # type: ignore[arg-type]
    assert client.commands == [("STORE", "42", "+FLAGS", r"(\Seen \Deleted)"), ("EXPUNGE", "42")]
    assert not client.expunged, "a folder-wide EXPUNGE would take a person's flagged mail too"


def test_delete_without_uidplus_leaves_the_flag_and_never_expunges() -> None:
    client = FakeClient()
    imap.Mailbox(client, 7, uidplus=False).mark_handled(42, delete=True)  # type: ignore[arg-type]
    assert client.commands == [("STORE", "42", "+FLAGS", r"(\Seen \Deleted)")]
    assert not client.expunged


def test_seen_only_by_default() -> None:
    client = FakeClient()
    imap.Mailbox(client, 7, uidplus=True).mark_handled(42, delete=False)  # type: ignore[arg-type]
    assert client.commands == [("STORE", "42", "+FLAGS", r"(\Seen)")]


@pytest.mark.parametrize(
    "fail",
    [imaplib.IMAP4.abort("socket error: EOF"), TimeoutError("timed out"), OSError("reset")],
)
def test_a_dropped_connection_is_the_mailbox_failing_not_the_mail(fail: BaseException) -> None:
    box = imap.Mailbox(FakeClient(fail), 7)  # type: ignore[arg-type]
    with pytest.raises(imap.MailboxError):
        box.fetch(42)
    with pytest.raises(imap.MailboxError):
        box.search_since(1, date(2026, 12, 1))
    with pytest.raises(imap.MailboxError):
        box.mark_handled(42, delete=False)


async def test_an_outage_mid_fetch_pauses_and_costs_the_reply_nothing(on: dict[str, Any]) -> None:
    class Dropping(FakeMailbox):
        def fetch(self, uid: int) -> bytes:
            raise imap.MailboxError("fetch failed: socket error: EOF")

    box = Dropping({1: blob_reply(1)})
    on["mailbox"] = box

    for _ in range(4):
        await redis.delete(job.PAUSE_KEY)
        await job.read_mail_replies()

    assert await redis.get(job.PAUSE_KEY)
    assert on["given_up"] == [], "an outage must never use up a reply's tries"
    assert box.handled == []
    assert await redis.get("mail:replies:tries:7:1") is None
