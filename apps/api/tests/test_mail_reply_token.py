"""The reply token (ADR 0044): what lets a reply to an away email post, and nothing else.

No database: the token is pure, and so is finding it in a reply's headers.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

import pytest

from blob_api.config import settings
from blob_api.lib.ids import new_id
from blob_api.services import away_mail, mail_replies

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def test_round_trip() -> None:
    user, channel, root = new_id(), new_id(), new_id()
    target = mail_replies.read_reply_token(mail_replies.reply_token(user, channel, root, now=NOW))
    assert target is not None
    assert (target.user_id, target.channel_id, target.thread_root_id) == (user, channel, root)
    assert target.expires_at == NOW + timedelta(days=7)

    top = mail_replies.read_reply_token(mail_replies.reply_token(user, channel, None, now=NOW))
    assert top is not None and top.thread_root_id is None


def test_tampered_payload_or_mac_is_none() -> None:
    token = mail_replies.reply_token(new_id(), new_id(), None, now=NOW)
    body, mac = token.split(".")
    flipped = "A" if body[5] != "A" else "B"
    assert mail_replies.read_reply_token(body[:5] + flipped + body[6:] + "." + mac) is None
    assert mail_replies.read_reply_token(body + "." + mac[:-2] + "AA") is None
    for junk in ("", ".", "x.y", "not a token", token + "."):
        assert mail_replies.read_reply_token(junk) is None


def test_unsubscribe_token_is_not_a_reply_token() -> None:
    assert mail_replies.read_reply_token(away_mail.unsubscribe_token(new_id())) is None


def test_expiry_is_seven_days() -> None:
    assert timedelta(days=7) == mail_replies.TOKEN_TTL
    target = mail_replies.read_reply_token(
        mail_replies.reply_token(new_id(), new_id(), None, now=NOW)
    )
    assert target is not None
    assert not target.expired(NOW + timedelta(days=6, hours=23))
    assert target.expired(NOW + timedelta(days=7, seconds=1))


def test_token_is_message_id_safe() -> None:
    token = mail_replies.reply_token(new_id(), new_id(), new_id(), now=NOW)
    assert re.fullmatch(r"[A-Za-z0-9_.-]+", token)
    assert len(token) < 110
    message_id = mail_replies.message_id_for(token)
    assert message_id.startswith(f"<blob-reply.{token}@") and message_id.endswith(">")


def _reply(in_reply_to: str | None = None, references: str | None = None) -> EmailMessage:
    message = EmailMessage()
    if in_reply_to is not None:
        message["In-Reply-To"] = in_reply_to
    if references is not None:
        message["References"] = references
    return message


def test_token_in_prefers_in_reply_to_then_last_reference() -> None:
    first = mail_replies.reply_token(new_id(), new_id(), None, now=NOW)
    second = mail_replies.reply_token(new_id(), new_id(), None, now=NOW)
    a, b = mail_replies.message_id_for(first), mail_replies.message_id_for(second)

    assert mail_replies.token_in(_reply(a, f"{b}")) == first
    assert mail_replies.token_in(_reply(None, f"<x@y> {a} <z@w> {b}")) == second
    assert mail_replies.token_in(_reply("<someone@else>", f"{a} <z@w>")) == first
    assert mail_replies.token_in(_reply("<someone@else>", "<z@w>")) is None
    assert mail_replies.token_in(_reply()) is None


def test_enabled_needs_all_three(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "IMAP_HOST", "imap.example.com")
    monkeypatch.setattr(settings, "IMAP_USER", "blob@example.com")
    monkeypatch.setattr(settings, "IMAP_PASS", None)
    assert not settings.reply_by_email_enabled
    monkeypatch.setattr(settings, "IMAP_PASS", "secret")
    assert settings.reply_by_email_enabled


def test_reply_to_defaults_to_the_sender(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "MAIL_FROM", "Blob <chat@blob.example.com>")
    monkeypatch.setattr(settings, "MAIL_REPLY_TO", None)
    assert settings.reply_to_address == "chat@blob.example.com"
    monkeypatch.setattr(settings, "MAIL_REPLY_TO", "replies@blob.example.com")
    assert settings.reply_to_address == "replies@blob.example.com"
