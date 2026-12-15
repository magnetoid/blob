"""What a reply by email says (ADR 0044): the new words, without the quote or the signature.

Every mail program quotes differently, so this does not try to understand quoting in
general. Blob's own email opens with a marker line, and nearly every program puts the
quoted original below the reply, so cutting at the marker does most of the work in any
language; the rest are the few shapes a quote takes when the marker was lost or the
program wrote its own header above it. Pure functions — no database, no network.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from email import policy
from email.message import EmailMessage, Message
from email.parser import BytesParser
from html.parser import HTMLParser
from typing import Any

#: The line Blob's email opens with. A reply above it is the reply.
MARKER = "-- Reply above this line to answer in Blob --"

#: How many files one reply may bring. More is not a reply, it is a transfer.
MAX_FILES = 10

_MARKER_LINE = re.compile(r"reply above this line", re.IGNORECASE)
_ORIGINAL = re.compile(r"^\s*-{2,}\s*(original message|forwarded message)\s*-{2,}\s*$", re.I)
_OUTLOOK_FROM = re.compile(r"^\s*\*?(from|od|von|de)\s*:\*?\s", re.IGNORECASE)
_OUTLOOK_NEXT = re.compile(
    r"^\s*\*?(sent|date|poslato|datum|gesendet|envoyé|enviado)\s*:", re.IGNORECASE
)
_WROTE = re.compile(
    r"\b(wrote|napisao|napisala|napisao/la|написао|написала|schrieb|a écrit|escribió|"
    r"scrisse|escreveu)\b",
    re.IGNORECASE,
)
_DATE_LIKE = re.compile(r"\d{1,4}[./-]\d{1,2}[./-]\d{1,4}|\d{1,2}:\d{2}")


@dataclass(slots=True)
class MailFile:
    """A file a reply brought, in the shape `agent_files.store` takes."""

    name: str
    mime: str | None
    data: bytes


@dataclass(slots=True)
class Parsed:
    text: str
    sender: str
    message_id: str | None
    automatic: bool
    files: list[MailFile] = field(default_factory=list)


def parse(raw: bytes, *, reply_to: str) -> Parsed:
    """Read a reply: who sent it, whether a machine did, its new words and its files."""
    message = BytesParser(policy=policy.default).parsebytes(raw)
    from_header = message.get("From")
    addresses: tuple[Any, ...] = tuple(getattr(from_header, "addresses", ()) or ())
    sender = str(addresses[0].addr_spec) if len(addresses) == 1 else ""
    message_id = str(message.get("Message-ID") or "").strip() or None
    return Parsed(
        text=new_text(_body_of(message), reply_to=reply_to),
        sender=sender,
        message_id=message_id,
        automatic=is_automatic(message),
        files=_files_of(message),
    )


def is_automatic(message: Message) -> bool:
    """Whether a machine wrote this — an out-of-office, a bounce, a list. Never answered:
    answering one is how two machines mail each other for ever."""
    submitted = str(message.get("Auto-Submitted") or "").strip().lower()
    if submitted and submitted != "no":
        return True
    precedence = str(message.get("Precedence") or "").strip().lower()
    if precedence in ("bulk", "junk", "list", "auto_reply"):
        return True
    if message.get("X-Autoreply") is not None or message.get("X-Autorespond") is not None:
        return True
    return_path = message.get("Return-Path")
    return return_path is not None and str(return_path).strip() in ("<>", "")


def new_text(body: str, *, reply_to: str) -> str:
    """The words above the quote, trimmed."""
    lines = body.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    lines = lines[: _cut_at(lines)]
    text = "\n".join(lines)
    text = _drop_attribution(text, reply_to)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()


def _cut_at(lines: list[str]) -> int:
    """Where the reply ends: the first marker, signature, original-message rule or Outlook
    header block — then back past a `>`-quoted run that reaches that point, since the
    marker itself is often inside the quote."""
    end = len(lines)
    for index, line in enumerate(lines):
        if (
            _MARKER_LINE.search(line)
            or line == "-- "
            or line.strip() == "--"
            or _ORIGINAL.match(line)
            or (
                _OUTLOOK_FROM.match(line)
                and any(_OUTLOOK_NEXT.match(after) for after in lines[index + 1 : index + 4])
            )
        ):
            end = index
            break
    cut = end
    while cut > 0 and (lines[cut - 1].startswith(">") or not lines[cut - 1].strip()):
        cut -= 1
    return cut if any(line.startswith(">") for line in lines[cut:end]) else end


def _drop_attribution(text: str, reply_to: str) -> str:
    """The "On Monday, Blob wrote:" line a program writes above its quote, now at the end."""
    paragraphs = text.rstrip().split("\n\n")
    last = paragraphs[-1].strip()
    if (
        len(paragraphs) > 0
        and last.endswith(":")
        and (
            (reply_to and reply_to.lower() in last.lower())
            or _WROTE.search(last)
            or _DATE_LIKE.search(last)
        )
    ):
        paragraphs = paragraphs[:-1]
    return "\n\n".join(paragraphs)


def _body_of(message: EmailMessage) -> str:
    plain = message.get_body(preferencelist=("plain",))
    if plain is not None:
        return str(plain.get_content())
    html = message.get_body(preferencelist=("html",))
    if html is not None:
        return html_to_text(str(html.get_content()))
    return ""


def _files_of(message: EmailMessage) -> list[MailFile]:
    files: list[MailFile] = []
    for part in message.iter_attachments():
        if part.get_content_disposition() != "attachment":
            continue  # inline: a signature's logo, not something the person sent
        data = part.get_payload(decode=True)
        if not isinstance(data, bytes):
            continue
        files.append(
            MailFile(
                name=part.get_filename() or "attachment",
                mime=part.get_content_type(),
                data=data,
            )
        )
        if len(files) == MAX_FILES:
            break
    return files


_BLOCKS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "table"}


class _Text(HTMLParser):
    """HTML to text, dropping what is quoted: `<blockquote>`, Gmail's and Apple's quote
    containers, and anything that is never shown."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self._skip: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        classes = " ".join(value or "" for name, value in attrs if name == "class")
        quoted = tag == "blockquote" or "gmail_quote" in classes or "moz-cite-prefix" in classes
        if self._skip or quoted or tag in ("style", "script", "head", "title"):
            if tag not in ("br", "img", "hr", "meta", "link", "input"):
                self._skip.append(tag)
            return
        if tag in _BLOCKS:
            self.out.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if self._skip:
            if self._skip[-1] == tag:
                self._skip.pop()
            return
        if tag in _BLOCKS:
            self.out.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.out.append(re.sub(r"[ \t\r\n]+", " ", data))


def html_to_text(html: str) -> str:
    reader = _Text()
    reader.feed(html)
    reader.close()
    lines = [line.strip() for line in "".join(reader.out).split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


__all__ = [
    "MARKER",
    "MAX_FILES",
    "MailFile",
    "Parsed",
    "html_to_text",
    "is_automatic",
    "new_text",
    "parse",
]
