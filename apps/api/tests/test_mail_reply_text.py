"""What a reply by email says (ADR 0044): the new words, as different mail programs send them.

Every mail here is synthetic — the shapes are the programs', the words and addresses are
made up. No database.
"""

# ruff: noqa: RUF001 — Serbian Cyrillic is the point of one test.

from __future__ import annotations

from email.message import EmailMessage

from blob_api.lib.mail_reply_text import MARKER, MAX_FILES, html_to_text, new_text, parse

REPLY_TO = "chat@blob.example.com"
ORIGINAL = f"""{MARKER}

Hi Ana,

While you were away, in Acme:

Bo Busy, in a direct message at 14:02
Can you check the deploy?
https://blob.example.com/m/0193
"""


def _quoted(text: str) -> str:
    return "\n".join(f"> {line}" if line else ">" for line in text.split("\n"))


def _mail(plain: str | None = None, html: str | None = None, **headers: str) -> bytes:
    message = EmailMessage()
    message["From"] = headers.pop("From", "Ana Away <ana@example.com>")
    message["To"] = REPLY_TO
    message["Subject"] = "Re: Bo Busy sent you a message"
    message["Message-ID"] = headers.pop("Message_ID", "<reply-1@mail.example.com>")
    for name, value in headers.items():
        message[name.replace("_", "-")] = value
    if plain is not None:
        message.set_content(plain)
        if html is not None:
            message.add_alternative(html, subtype="html")
    elif html is not None:
        message.set_content(html, subtype="html")
    return message.as_bytes()


def test_gmail_plain() -> None:
    body = (
        "Yes, on it — give me ten minutes.\n\n"
        "On Mon, 15 Dec 2026 at 14:17, Blob <chat@blob.example.com> wrote:\n\n" + _quoted(ORIGINAL)
    )
    parsed = parse(_mail(body), reply_to=REPLY_TO)
    assert parsed.text == "Yes, on it — give me ten minutes."
    assert parsed.sender == "ana@example.com"
    assert parsed.message_id == "<reply-1@mail.example.com>"
    assert not parsed.automatic


def test_gmail_html_only() -> None:
    html = (
        '<div dir="ltr">Yes, on it.<div><br></div><div>Second line.</div></div><br>'
        '<div class="gmail_quote"><div class="gmail_attr">On Mon, Blob wrote:</div>'
        "<blockquote>" + ORIGINAL.replace("\n", "<br>") + "</blockquote></div>"
    )
    assert parse(_mail(html=html), reply_to=REPLY_TO).text == "Yes, on it.\n\nSecond line."


def test_apple_mail_quotes_below_an_attribution_with_a_date() -> None:
    body = (
        "Done.\n\nSent from my iPhone\n\n"
        "> On 15. 12. 2026, at 14:17, Blob <chat@blob.example.com> wrote:\n>\n" + _quoted(ORIGINAL)
    )
    assert parse(_mail(body), reply_to=REPLY_TO).text == "Done.\n\nSent from my iPhone"


def test_outlook_header_block_cut() -> None:
    body = (
        "Looks good to me.\r\n\r\n"
        "________________________________\r\n"
        "From: Blob <chat@blob.example.com>\r\n"
        "Sent: Monday, December 15, 2026 2:17 PM\r\n"
        "To: Ana Away <ana@example.com>\r\n"
        "Subject: Bo Busy sent you a message\r\n\r\n" + ORIGINAL
    )
    assert parse(_mail(body), reply_to=REPLY_TO).text == (
        "Looks good to me.\n\n________________________________"
    )


def test_serbian_attribution_dropped() -> None:
    body = (
        "Важи, видимо се сутра.\n\n"
        "Blob <chat@blob.example.com> је написао/ла 15.12.2026. у 14:17:\n" + _quoted(ORIGINAL)
    )
    assert parse(_mail(body), reply_to=REPLY_TO).text == "Важи, видимо се сутра."


def test_thunderbird_latin_serbian() -> None:
    body = "Može.\n\nDana 15.12.2026. u 14:17, Ana napisala:\n" + _quoted(ORIGINAL)
    assert parse(_mail(body), reply_to=REPLY_TO).text == "Može."


def test_marker_cut_is_case_insensitive() -> None:
    body = "Short answer.\n\n-- REPLY ABOVE THIS LINE TO ANSWER IN BLOB --\nHi Ana,\n"
    assert new_text(body, reply_to=REPLY_TO) == "Short answer."


def test_signature_dash_dash_space_cut() -> None:
    body = "Thanks!\n\n-- \nAna Away\nHead of Things\n\n" + _quoted(ORIGINAL)
    assert new_text(body, reply_to=REPLY_TO) == "Thanks!"


def test_original_message_rule_cut() -> None:
    body = "Agreed.\n\n-----Original Message-----\nFrom: Blob\n" + ORIGINAL
    assert new_text(body, reply_to=REPLY_TO) == "Agreed."


def test_inline_quoting_keeps_the_words_between_quotes() -> None:
    body = "> Can you check the deploy?\nChecked, it is fine.\n\n> https://blob.example.com\n"
    assert new_text(body, reply_to=REPLY_TO) == "> Can you check the deploy?\nChecked, it is fine."


def test_three_blank_lines_collapse_to_two() -> None:
    assert new_text("One.\n\n\n\n\nTwo.", reply_to=REPLY_TO) == "One.\n\nTwo."


def test_only_a_quote_is_empty() -> None:
    assert new_text("\n\n" + _quoted(ORIGINAL), reply_to=REPLY_TO) == ""


def test_inline_parts_ignored_attachments_kept_at_most_ten() -> None:
    message = EmailMessage()
    message["From"] = "ana@example.com"
    message["Message-ID"] = "<files@mail.example.com>"
    message.set_content("Here are the files.")
    message.add_related(b"\x89PNG logo", maintype="image", subtype="png", cid="<logo>")
    for index in range(MAX_FILES + 2):
        message.add_attachment(
            f"row {index}".encode(), maintype="text", subtype="csv", filename=f"f{index}.csv"
        )
    parsed = parse(message.as_bytes(), reply_to=REPLY_TO)
    assert parsed.text == "Here are the files."
    assert [f.name for f in parsed.files] == [f"f{i}.csv" for i in range(MAX_FILES)]
    assert parsed.files[0].data == b"row 0"
    assert parsed.files[0].mime == "text/csv"


def test_automatic() -> None:
    def auto(**headers: str) -> bool:
        return parse(_mail("I am out of the office.", **headers), reply_to=REPLY_TO).automatic

    assert auto(Auto_Submitted="auto-replied")
    assert auto(Precedence="bulk")
    assert auto(Precedence="auto_reply")
    assert auto(X_Autoreply="yes")
    assert auto(X_Autorespond="yes")
    assert auto(Return_Path="<>")
    assert not auto(Auto_Submitted="no")
    assert not auto(Return_Path="<ana@example.com>")
    assert not auto()


def test_two_senders_is_no_sender() -> None:
    raw = _mail("Hi", From="ana@example.com, bo@example.com")
    assert parse(raw, reply_to=REPLY_TO).sender == ""


def test_no_message_id() -> None:
    message = EmailMessage()
    message["From"] = "ana@example.com"
    message.set_content("Hi")
    assert parse(message.as_bytes(), reply_to=REPLY_TO).message_id is None


def test_html_to_text_drops_style_and_keeps_lines() -> None:
    html = "<html><head><style>p{}</style></head><body><p>One</p><p>Two &amp; three</p></body>"
    assert html_to_text(html) == "One\n\nTwo & three"
