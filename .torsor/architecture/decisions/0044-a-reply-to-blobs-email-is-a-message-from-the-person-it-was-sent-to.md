---
type: decision
status: accepted
tags: [adr, notifications, mail, privacy, security]
links:
  [
    0036-blob-emails-you-only-about-what-waited-for-you,
    0032-a-passkey-is-the-persons-and-a-password-can-need-one,
    0033-single-sign-on-is-the-servers-and-the-subject-decides,
    0034-a-guest-is-in-the-channels-they-were-invited-to,
  ]
rules: []
---

# ADR 0044: A reply to Blob's email is a message from the person it was sent to

## Context

The away email (ADR 0036) was one-way: to answer it, a person had to open Blob. Slack lets
you reply to any notification email and the reply lands in the conversation; somebody away
from Blob is in their inbox, and answering there keeps a conversation moving. The owner
asked for it on 2026-12-15, by reading a mailbox over IMAP.

Three ways for a reply to reach Blob were weighed. **The worker reads a mailbox over IMAP
on a minute cron** needs only a mailbox and its password: no DNS, no mail-server
configuration, any provider. **The mail server hands each reply to Blob** (a Postfix pipe
or LMTP) is instant and stores no password, but needs hand-edited Postfix beside Plesk on
the reference host, a subdomain and an MX record per instance, and a mail server of their
own for anybody else. **A hosted inbound service** sends message text through a third party
and costs money. The first was chosen; the code is shaped so the second can be added.

## Decision

**When `IMAP_*` is configured, an away email names its conversation in a signed token in
its own `Message-ID`; a reply carrying that token, from the account's own address, is
posted as that person's message in that conversation — after every rule a message from
the app meets is checked again.**

- **One email per conversation.** With replies on, what waited is grouped by where an
  answer would go — a thread, a DM, or a channel's top level — and each group gets its own
  email, up to five a window; the rest stay in one digest that says to open Blob. Off, the
  single digest of ADR 0036 is unchanged. This amends 0036's "one email per window".
- **Where an answer lands.** In the thread for a thread; as the next message for a DM; for
  a mention at a channel's top level, as a reply in the thread of the newest mention.
- **The token** is HMAC-SHA256 under a key derived from `SESSION_SECRET` for this purpose
  alone (never the unsubscribe token's), naming one person, one channel, one thread or
  none, and an expiry seven days out. Nothing is stored per token: what revokes it is
  state, checked on arrival.
- **Who may post.** The `From` address must be the account's own. Forging `From` alone does
  nothing — without a valid token the mail is not even fetched — and the token only exists
  in mail sent to that address, whose holder could already reset the password. Except for
  an account with **two-step sign-in** (ADR 0032): for them the mailbox alone opens nothing
  today, so they get no token and a reply naming them is refused. Single-sign-on accounts
  (ADR 0033) are not excluded: SSO is the server's choice, not a protection the person
  asked for.
- **Checked again on arrival**: an active human account, still a member, the channel not
  archived, the thread root not deleted, the posting and `@channel` rules. A private
  channel left since answers only "You are no longer in that conversation." A guest meets
  the same access check as in the app.
- **Posted once.** The inbound mail's own `Message-ID` (hashed) keys a `mail_replies`
  ledger and is the message's `client_msg_id`; posting, announcing and the ledger row are
  one transaction. A mailbox read twice posts once.
- **The words above the quote.** Blob's email opens with a marker line; the reply is cut
  there, or at a signature, an "Original Message" rule, an Outlook header block or a
  trailing quote, and an attribution line is dropped. Files go through a person's upload
  rules; an `@agent` in a reply starts a run as it would from the composer.
- **The mailbox may be a person's too.** Only headers are read for every new mail; a mail
  without a token is never fetched, flagged, moved or answered. Blob's replies are marked
  read once settled, or deleted when `IMAP_DELETE_HANDLED` says so — by `UID EXPUNGE` of
  that one mail, never a folder-wide EXPUNGE, which would also remove a person's mail
  flagged deleted beside it.
- **Failure stays local.** No `IMAP_*`, no feature. A mailbox that cannot be read — at
  login or mid-command, a timeout or a dropped connection — pauses the job for a quarter
  of an hour and shows on Health, and never counts against a reply. A reply that raises is retried
  for three minutes, then given up and its person told. An automatic reply is dropped and
  never answered; a refused one gets a short mail back, to the account's address, at most
  five an hour.

## Consequences

- An away email is one per conversation when replies are on, so somebody mentioned in
  four places gets four emails; the cap of five keeps a busy window bounded.
- The outgoing relay must keep the `Message-ID` Blob writes. Postfix and most submission
  services do; Amazon SES replaces it, and replies then carry no token and are ignored.
- A forwarded notification whose recipient forges the owner's `From` could post as the
  owner for a week, in that one conversation. Requiring the receiving server's
  `Authentication-Results` to say `dmarc=pass` would close it and is not built.
- Not built: direct delivery from the mail server, IMAP IDLE, a plus-addressed Reply-To
  for mail programs that drop `In-Reply-To`, a mark in the client that a message came by
  email.
