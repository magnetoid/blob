"""A reply to an away email becomes the person's message (ADR 0044).

`receive` is handed the bytes of one mail, the way the mailbox job hands them over, and
these pin what it posts, where, how often, and everything it refuses: an old email, a
forged sender, a person with two-step on, somebody no longer in the room, a machine. Every
mail is built here; no address or word in them is real.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import text

from blob_api.db.engine import SessionFactory
from blob_api.lib import mail
from blob_api.lib.mail_reply_text import MARKER
from blob_api.services import mail_replies

from .helpers import Client, invite_and_sign_up, send_message, sign_up
from .test_agui import _resolve_the_example_host  # noqa: F401 — autouse in its own module
from .test_feedback import needs_storage
from .test_guests import invite_guest, make_channel
from .test_task_dispatch import desk_fixture  # noqa: F401 — the fake agent and its room

NOW = datetime.now(UTC)


@pytest_asyncio.fixture
async def room(client: Client, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Ana (who replies by email) and Bo, a DM between them, #general with both in it, and
    a mail server that records what Blob says back."""
    bo = await sign_up(client, "Bo Busy")
    ana = await invite_and_sign_up(bo, "Ana Away")
    general = (await bo.get("/api/channels")).body["channels"][0]["id"]
    await bo.post(f"/api/channels/{general}/members", {"userIds": [ana.user_id]})
    dm = (await bo.post("/api/dms", {"userIds": [ana.user_id]})).body["channel"]["id"]

    sent: list[dict[str, Any]] = []

    async def record(to: str, subject: str, body: str, **kwargs: Any) -> bool:
        sent.append({"to": to, "subject": subject, "body": body, **kwargs})
        return True

    monkeypatch.setattr(mail, "send_mail", record)
    return {"ana": ana, "bo": bo, "general": general, "dm": dm, "sent": sent}


def reply(
    user_id: str,
    channel_id: str,
    words: str = "On it.",
    *,
    root: str | None = None,
    sender: str = "ana.away@example.com",
    mail_id: str = "<r1@mail.example.com>",
    issued: datetime = NOW,
    where: str = "In-Reply-To",
    **headers: str,
) -> bytes:
    token = mail_replies.reply_token(user_id, channel_id, root, now=issued)
    message = EmailMessage()
    message["From"] = f"Ana Away <{sender}>"
    message["To"] = "chat@example.com"
    message["Subject"] = "Re: Bo Busy sent you a message"
    message["Message-ID"] = mail_id
    message[where] = mail_replies.message_id_for(token)
    for name, value in headers.items():
        message[name.replace("_", "-")] = value
    message.set_content(f"{words}\n\nOn Monday, Blob wrote:\n> {MARKER}\n> Hi Ana,\n")
    return message.as_bytes()


async def bodies(channel_id: str) -> list[tuple[str, str, str | None]]:
    async with SessionFactory() as session:
        rows = (
            await session.execute(
                text(
                    "SELECT author_id, body, thread_root_id FROM messages"
                    " WHERE channel_id = :id ORDER BY id"
                ),
                {"id": channel_id},
            )
        ).fetchall()
    return [
        (str(r.author_id), r.body, str(r.thread_root_id) if r.thread_root_id else None)
        for r in rows
    ]


async def ledger() -> list[Any]:
    async with SessionFactory() as session:
        return list(
            (
                await session.execute(text("SELECT * FROM mail_replies ORDER BY received_at"))
            ).fetchall()
        )


class TestPosting:
    async def test_dm_reply_posts_once_as_the_person(self, room: dict[str, Any]) -> None:
        raw = reply(room["ana"].user_id, room["dm"], "Yes, I'll look tonight.")

        assert await mail_replies.receive(raw) == "posted"
        assert await mail_replies.receive(raw) == "duplicate"

        assert await bodies(room["dm"]) == [(room["ana"].user_id, "Yes, I'll look tonight.", None)]
        rows = await ledger()
        assert [r.outcome for r in rows] == ["posted"]
        assert room["sent"] == []

    async def test_token_only_in_references_posts(self, room: dict[str, Any]) -> None:
        raw = reply(room["ana"].user_id, room["dm"], "Via references.", where="References")
        assert await mail_replies.receive(raw) == "posted"
        assert (await bodies(room["dm"]))[-1][1] == "Via references."

    async def test_thread_reply_lands_in_thread(self, room: dict[str, Any]) -> None:
        root = (await send_message(room["bo"], room["general"], "@Ana Away thoughts?")).body
        root_id = root["message"]["id"]
        raw = reply(room["ana"].user_id, room["general"], "Looks right.", root=root_id)

        assert await mail_replies.receive(raw) == "posted"

        assert (await bodies(room["general"]))[-1] == (room["ana"].user_id, "Looks right.", root_id)

    async def test_two_mails_are_two_messages(self, room: dict[str, Any]) -> None:
        await mail_replies.receive(reply(room["ana"].user_id, room["dm"], "One.", mail_id="<a@x>"))
        await mail_replies.receive(reply(room["ana"].user_id, room["dm"], "Two.", mail_id="<b@x>"))
        assert [b for _, b, _ in await bodies(room["dm"])] == ["One.", "Two."]


class TestLikeAnyMessage:
    async def test_agent_mention_starts_a_run(
        self, desk: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def record(*_a: Any, **_k: Any) -> bool:
            return True

        monkeypatch.setattr(mail, "send_mail", record)
        raw = reply(
            desk["member"].user_id,
            desk["general"],
            "@Helper summarise this",
            sender="member@example.com",
        )

        assert await mail_replies.receive(raw) == "posted"

        posted = (await bodies(desk["general"]))[-1]
        assert posted[1] == "@Helper summarise this"
        assert any(job[0] == "agui_run" for job in desk["enqueued"])

    @needs_storage
    async def test_files_attached_and_refused_file_noticed(self, room: dict[str, Any]) -> None:
        message = EmailMessage()
        message["From"] = "ana.away@example.com"
        message["Message-ID"] = "<files@x>"
        token = mail_replies.reply_token(room["ana"].user_id, room["dm"], None, now=NOW)
        message["In-Reply-To"] = mail_replies.message_id_for(token)
        message.set_content("Both files.")
        message.add_attachment(b"a,b\n1,2\n", maintype="text", subtype="csv", filename="ok.csv")
        message.add_attachment(
            b"MZ\x90\x00", maintype="application", subtype="octet-stream", filename="bad.exe"
        )

        assert await mail_replies.receive(message.as_bytes()) == "posted"

        async with SessionFactory() as session:
            files = (
                await session.execute(
                    text(
                        "SELECT a.filename FROM attachments a"
                        " JOIN messages m ON m.id = a.message_id"
                        " WHERE m.channel_id = :id"
                    ),
                    {"id": room["dm"]},
                )
            ).fetchall()
        assert [f.filename for f in files] == ["ok.csv"]
        assert "bad.exe" in room["sent"][0]["body"]
        assert room["sent"][0]["body"].startswith("Your reply was posted, but:")

    async def test_no_files_stored_when_refused(self, room: dict[str, Any]) -> None:
        secret = await make_channel(room["bo"], "secret", "private", [])
        message = EmailMessage()
        message["From"] = "ana.away@example.com"
        message["Message-ID"] = "<nofiles@x>"
        token = mail_replies.reply_token(room["ana"].user_id, secret, None, now=NOW)
        message["In-Reply-To"] = mail_replies.message_id_for(token)
        message.set_content("Sneaking a file in.")
        message.add_attachment(b"a,b\n", maintype="text", subtype="csv", filename="x.csv")

        assert await mail_replies.receive(message.as_bytes()) == "refused"

        async with SessionFactory() as session:
            count = (await session.execute(text("SELECT count(*) FROM attachments"))).scalar_one()
        assert count == 0


class TestRefusals:
    async def test_forged_token_is_ignored_and_unrecorded(self, room: dict[str, Any]) -> None:
        raw = reply(room["ana"].user_id, room["dm"]).replace(b"blob-reply.", b"blob-reply.X")
        assert await mail_replies.receive(raw) == "ignored"
        assert await ledger() == []
        assert await bodies(room["dm"]) == []

    async def test_wrong_from_is_refused_and_notice_goes_to_account(
        self, room: dict[str, Any]
    ) -> None:
        raw = reply(room["ana"].user_id, room["dm"], "Forged.", sender="mallory@example.net")

        assert await mail_replies.receive(raw) == "refused_sender"

        assert await bodies(room["dm"]) == []
        assert [s["to"] for s in room["sent"]] == ["ana.away@example.com"]
        assert room["sent"][0]["headers"]["Auto-Submitted"] == "auto-replied"
        assert room["sent"][0]["headers"]["In-Reply-To"] == "<r1@mail.example.com>"

    async def test_expired_is_refused(self, room: dict[str, Any]) -> None:
        raw = reply(room["ana"].user_id, room["dm"], issued=NOW - timedelta(days=8))
        assert await mail_replies.receive(raw) == "refused"
        assert "more than a week old" in room["sent"][0]["body"]

    async def test_two_step_account_is_refused(self, room: dict[str, Any]) -> None:
        async with SessionFactory() as session, session.begin():
            await session.execute(
                text(
                    "INSERT INTO passkey_owners (email, user_handle, two_step)"
                    " VALUES ('ana.away@example.com', '\\x01', true)"
                )
            )
        assert await mail_replies.receive(reply(room["ana"].user_id, room["dm"])) == "refused"
        assert await bodies(room["dm"]) == []
        assert "two-step" in room["sent"][0]["body"]

    async def test_left_private_channel_refused_nothing_posted(self, room: dict[str, Any]) -> None:
        secret = await make_channel(room["bo"], "secret", "private", [room["ana"].user_id])
        assert (await room["ana"].post(f"/api/channels/{secret}/leave", {})).status == 200

        assert await mail_replies.receive(reply(room["ana"].user_id, secret)) == "refused"

        assert await bodies(secret) == []
        notice = room["sent"][0]["body"]
        assert "no longer in that conversation" in notice
        assert "secret" not in notice

    async def test_archived_channel_refused(self, room: dict[str, Any]) -> None:
        project = await make_channel(room["bo"], "project", "public", [room["ana"].user_id])
        assert (await room["bo"].post(f"/api/channels/{project}/archive")).status == 200
        assert await mail_replies.receive(reply(room["ana"].user_id, project)) == "refused"
        assert "archived" in room["sent"][0]["body"]

    async def test_guest_outside_channel_refused(self, room: dict[str, Any]) -> None:
        project = await make_channel(room["bo"], "project")
        guest = await invite_guest(room["bo"], [project], email="gita@example.com")
        raw = reply(guest.user_id, room["general"], sender="gita@example.com")
        assert await mail_replies.receive(raw) == "refused"
        assert await bodies(room["general"]) == []

    async def test_admins_only_top_level_refused_thread_allowed(self, room: dict[str, Any]) -> None:
        general = room["general"]
        root = (await send_message(room["bo"], general, "Announcement")).body["message"]["id"]
        assert (
            await room["bo"].patch(f"/api/channels/{general}", {"posting": "admins"})
        ).status == 200

        top = reply(room["ana"].user_id, general, "Top", mail_id="<top@x>")
        assert await mail_replies.receive(top) == "refused"
        threaded = reply(room["ana"].user_id, general, "In thread", root=root, mail_id="<t@x>")
        assert await mail_replies.receive(threaded) == "posted"

    async def test_thread_root_deleted_refused(self, room: dict[str, Any]) -> None:
        root = (await send_message(room["ana"], room["general"], "Mine")).body["message"]["id"]
        assert (await room["ana"].delete(f"/api/messages/{root}")).status == 200
        raw = reply(room["ana"].user_id, room["general"], root=root)
        assert await mail_replies.receive(raw) == "refused"
        assert "deleted" in room["sent"][0]["body"]

    async def test_auto_reply_dropped_without_notice(self, room: dict[str, Any]) -> None:
        raw = reply(room["ana"].user_id, room["dm"], "Out of office", Auto_Submitted="auto-replied")
        assert await mail_replies.receive(raw) == "dropped_auto"
        assert room["sent"] == []
        assert await bodies(room["dm"]) == []

    async def test_deactivated_dropped(self, room: dict[str, Any]) -> None:
        deactivated = await room["bo"].post(
            f"/api/admin/users/{room['ana'].user_id}/deactivate", {}
        )
        assert deactivated.status == 200, deactivated.body
        assert await mail_replies.receive(reply(room["ana"].user_id, room["dm"])) == "dropped"
        assert room["sent"] == []

    async def test_empty_body_refused(self, room: dict[str, Any]) -> None:
        assert await mail_replies.receive(reply(room["ana"].user_id, room["dm"], "")) == "refused"
        assert "no text" in room["sent"][0]["body"]

    async def test_too_long_refused(self, room: dict[str, Any]) -> None:
        raw = reply(room["ana"].user_id, room["dm"], "word " * 3000)
        assert await mail_replies.receive(raw) == "refused"
        assert "too long" in room["sent"][0]["body"]

    async def test_thirty_first_reply_in_an_hour_refused(self, room: dict[str, Any]) -> None:
        for n in range(30):
            raw = reply(room["ana"].user_id, room["dm"], f"n{n}", mail_id=f"<n{n}@x>")
            assert await mail_replies.receive(raw) == "posted"
        last = reply(room["ana"].user_id, room["dm"], "one too many", mail_id="<last@x>")
        assert await mail_replies.receive(last) == "refused"

    async def test_ledger_has_no_text(self, room: dict[str, Any]) -> None:
        await mail_replies.receive(reply(room["ana"].user_id, room["dm"], "Private words."))
        await mail_replies.receive(
            reply(room["ana"].user_id, room["dm"], "x", sender="m@example.net", mail_id="<f@x>")
        )
        rows = await ledger()
        assert {r.outcome for r in rows} == {"posted", "refused_sender"}
        for row in rows:
            assert "Private" not in " ".join(str(v) for v in row)
            assert "example" not in " ".join(str(v) for v in row)
            assert len(row.mail_id_hash) == 64


class TestGivingUp:
    async def test_give_up_records_failed_and_tells_the_person(self, room: dict[str, Any]) -> None:
        await mail_replies.give_up(reply(room["ana"].user_id, room["dm"]))
        assert [r.outcome for r in await ledger()] == ["failed"]
        assert "could not be posted" in room["sent"][0]["body"]
        assert await mail_replies.already_handled("<r1@mail.example.com>")


class TestHealth:
    async def test_off_says_off(self, room: dict[str, Any]) -> None:
        health = (await room["bo"].get("/api/admin/health")).body
        assert health["replyByEmail"]["enabled"] is False

    async def test_on_shows_the_last_look_and_the_day(
        self, room: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from blob_api.config import settings
        from blob_api.jobs import mail_replies as job
        from blob_api.lib.redis import redis

        monkeypatch.setattr(settings, "IMAP_HOST", "imap.example.com")
        monkeypatch.setattr(settings, "IMAP_USER", "chat@example.com")
        monkeypatch.setattr(settings, "IMAP_PASS", "secret")
        await redis.set(
            job.LAST_KEY,
            '{"at": "2026-12-15T10:00:00+00:00", "ok": false, "error": "LOGIN failed"}',
        )
        await mail_replies.receive(reply(room["ana"].user_id, room["dm"], "Yes", mail_id="<1@x>"))
        await mail_replies.receive(
            reply(room["ana"].user_id, room["dm"], "No", sender="m@example.net", mail_id="<2@x>")
        )

        block = (await room["bo"].get("/api/admin/health")).body["replyByEmail"]

        assert block == {
            "enabled": True,
            "at": "2026-12-15T10:00:00+00:00",
            "ok": False,
            "error": "LOGIN failed",
            "posted": 1,
            "refused": 1,
        }
