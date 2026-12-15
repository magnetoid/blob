# Reply by email — design

2026-12-15. Status: approved by the owner, 2026-12-15.

## Intent

Blob mails a person about what was addressed to them while they had no Blob open (ADR
0036). Today that mail is one-way: to answer, they must open Blob. The owner asked for
"IMAP integration for two-way replying": the person replies to the email in their mail
program, and the reply arrives in Blob as a message from them, in the same conversation
or thread.

Why: somebody away from Blob is in their inbox. Answering there is the Slack habit
("you can reply to a Slack message from any email notification"), and it keeps a
conversation moving without making the person sign in on a phone.

## Goals

- A reply to an away email becomes an ordinary message from that person, in the right
  conversation, once, within about a minute.
- It may post only what the person could post in Blob at the moment the reply arrives.
- With nothing configured the feature does not exist and nothing else changes. A dead
  mailbox degrades this alone.
- It runs on the owner's mail server as it is today: no new mailbox, no DNS change.

## Non-goals

- Starting a conversation by email, or mailing a channel. Only replies to Blob's own mail.
- Replying to invitations or password resets.
- A mark in the client that a message came by email. It is an ordinary message.
- Direct delivery from the mail server (approach B below) and hosted inbound services.
- HTML away emails, and a workspace switch that keeps message text out of email (both
  already "not built" in ADR 0036).
- Checking the mail server's `Authentication-Results` verdict (see "Who may post").

## Anti-goals

- A forged From address posting as somebody else.
- A private channel's existence or content reaching somebody no longer in it.
- A mail loop: Blob answering an auto-reply that answers Blob.
- Blob altering or deleting mail in the mailbox that is not a reply to its own mail. On
  one production instance the mailbox is also read by a person.
- More mail than the owner's server can afford to send; its IP reputation was damaged in
  2026-10.

## Constraints found

- `lib/mail.py` already writes its own `Message-ID` on every message. Mail programs copy
  it into `In-Reply-To` and `References` on a reply.
- An away email today is one digest per person: up to eight messages from any number of
  conversations (`services/away_mail.compose`). A reply to that has no single target.
- The worker already posts as a person from a cron: `jobs/scheduled.py` →
  `services/scheduled.deliver` re-checks the author is active, `assert_channel_access(
  require_member=True, require_writable=True)`, `assert_may_post`, then `messages.send`
  and `messages.announce` in one `transaction()`. Reply by email takes the same path.
- `services/agent_files.store(workspace_id=, uploader_id=, files=)` already checks and
  stores server-held bytes under a person's upload rules and returns refusals as
  sentences. It is not agent-specific.
- `messages.client_msg_id` is `Text`, unique on `(channel_id, author_id, client_msg_id)`.
- The unsubscribe token derives its own key from `SESSION_SECRET`
  (`services/away_mail._key`). A new token kind needs its own derivation.
- tetra (Plesk-era Postfix): no new mailboxes can be created (licence, noted 2026-10-09,
  not re-verified). Both instances already log in to an existing mailbox to send:
  `noreply@imbamarketing.com` and `admin@hadleyconsulting.global`, through
  `tetra.imbamarketing.com:587`.
- This Mac has no Docker and little disk; API tests that need Postgres run in CI.

## Approaches

**A. The worker reads an IMAP mailbox on a cron — chosen by the owner, 2026-12-15.**
Once a minute the worker logs in to a mailbox, picks out replies to Blob's mail, posts
them. Needs a mailbox and its password, nothing else: no DNS, no mail-server
configuration. Works with any provider, which matters for an open-source project whose
users are on Gmail, Fastmail or their own server. Costs up to a minute of delay and a
stored mailbox password.

**B. The mail server hands each reply to Blob as it arrives** (Postfix pipe or LMTP to an
HTTP route). Instant, no stored mailbox password. On tetra it needs hand-edited Postfix
configuration beside Plesk, which rewrites its own, plus a subdomain and an MX record per
instance; a mistake there touches every domain on the server. Other deployments would
need to run their own mail server. This is what Zulip and Discourse recommend for large
installations. Not built; A is shaped so B can be added later (see "Shape").

**C. A hosted inbound service** (Mailgun, Postmark, SES) calling a webhook. Least code,
but message text passes through a third party, it costs money, and it contradicts
"the deployment a team runs is the whole product". Rejected.

State of the art, checked 2026-12-15: IMAP polling remains a standard option for
self-hosted software (GitLab's incoming mail, Zulip's fallback, Chatwoot); direct
delivery is preferred at scale; Discourse is reported to have dropped IMAP for POP3
polling plus its own receiver (a forum claim, not its documentation). For the IMAP
client: Python's standard `imaplib`, run in a thread, over `aioimaplib` (one maintainer;
its advantage is IDLE, which a minute cron does not need). No new dependency.

## Decided with the owner

- Approach A.

Proposed to the owner on 2026-12-15 and not objected to; **these are the designer's
calls** and the owner checks them when approving this document:

1. One email per conversation when the feature is on (it stays one digest when off).
2. Where a reply lands (table below).
3. The token lives seven days and names one person and one conversation; the From
   address must be the account's.
4. A refused reply gets a short mail saying why.
5. State is shown on the Health page.

## Design

### 1. The away email, when reply by email is on

"On" means `settings.reply_by_email_enabled`: `IMAP_HOST`, `IMAP_USER` and `IMAP_PASS`
are all set. Off, `compose` and the away-mail job behave exactly as today.

On, the job groups what `away_mail.waiting` returns by **conversation** and sends one
email per conversation:

| What waited | Conversation key | A reply lands |
|---|---|---|
| A message in a thread (any reason) | its `thread_root_id` | in that thread |
| A top-level message in a DM or group DM | the channel | top-level in that DM |
| A top-level mention in a channel | the channel | as a thread reply under the newest listed mention in that channel |

At most **five** replyable emails per person per tick, oldest conversation first.
Anything beyond goes in one ordinary digest as today, with no reply token and the line
"Open Blob to answer these." (designer's call: a cap, because the sending IP's reputation
is fragile; five conversations in one window is already unusual).

A replyable email differs from today's in four ways:

- `Message-ID` is `<blob-reply.{token}@{sender domain}>` (token below).
  `lib/mail.send_mail` gains an optional `message_id=` argument; otherwise unchanged.
- `Reply-To` is `MAIL_REPLY_TO` if set, else the address in `MAIL_FROM`.
- The body opens with the marker line `-- Reply above this line to answer in Blob --`
  and the footer says "Reply to this email to answer in Blob."
- The subject names the one conversation (`_subject_for` for one item; "N messages in
  #name" / "N messages from Ana" for several).

`Auto-Submitted: auto-generated`, the unsubscribe headers and link stay.

If sending the second or later email for a person fails, the job pauses as today and
that person's queue is **not** cleared; the next run may repeat an email already sent.
Accepted: a duplicate notification is better than a lost one, and it is what a failed
send does today.

### 2. The token

A capability for one person to post in one conversation for seven days.

- Payload, packed binary: version byte `1`, user id (16 bytes), channel id (16),
  thread root id (16, or zeros for "top-level"), expiry as unsigned 32-bit Unix seconds.
- MAC: HMAC-SHA256 under `HMAC(SESSION_SECRET, b"blob:mail-reply")`, truncated to 16
  bytes. Its own derivation: an unsubscribe token can never verify as a reply token.
- Encoded `base64url(payload).base64url(mac)`, no padding: about 95 characters, all legal
  in a Message-ID.
- `read_reply_token` returns the parsed target or `None`, one answer for every failure;
  expiry is reported separately so an expired reply can be told so.
- Lives in a new `services/mail_replies.py`, not in `away_mail.py`.

Nothing is stored per token. Revocation is by state: every check below runs when the
reply arrives.

### 3. Reading the mailbox

`lib/imap.py` — the only module that speaks IMAP, synchronous `imaplib` behind
`asyncio.to_thread`, 20-second socket timeout. Its surface is three calls: list
candidates, fetch one message's bytes, mark one handled. Everything after "here are the
raw bytes of one mail" lives in `services/mail_replies.py` and knows nothing about IMAP;
approach B would later call the same function from a route.

One tick (`jobs/mail_replies.py`, cron every minute at second 25, skipped unless on):

1. If Redis key `mail:replies:paused` is set, return. (Set for 15 minutes when the
   mailbox refuses or cannot be reached, so a dead mailbox is one log line per quarter
   hour, as with sending.)
2. Connect (`IMAP_SECURE=true`: TLS on connect, default port 993; `false`: STARTTLS on
   143, refused if the server does not offer it — never a password in clear), log in,
   select `IMAP_FOLDER` (default `INBOX`).
3. `UID SEARCH UID {n}:* SINCE {8 days ago}`, where `n` is one past the highest UID
   already looked at, kept in Redis per `UIDVALIDITY`. Lost, it defaults to 1: the date
   bound caps the rescan, and the ledger (below) makes a rescan harmless.
4. For each UID, at most 50 scanned per tick (every UID counts, Blob's or not):
   `BODY.PEEK[HEADER.FIELDS (Message-ID In-Reply-To References)]` and `RFC822.SIZE`. `PEEK` does not mark mail read. **A mail with no `blob-reply.`
   token in those headers is not Blob's and is never fetched, flagged, moved or
   answered.**
5. For a mail that carries a token: if its `Message-ID` is already in the ledger, flag
   it handled without fetching it again; if larger than 25 MB, treat as refused ("too
   large") from its headers alone; otherwise fetch it with `BODY.PEEK[]`, hand the bytes
   to `mail_replies.receive`, and once that returns without raising, set `\Seen` — and
   `\Deleted` plus `EXPUNGE` when `IMAP_DELETE_HANDLED=true` (default false).
6. Advance the UID mark; record the tick's outcome in Redis (`mail:replies:last`: time,
   ok, error text) for Health.

An unexpected exception on one mail is logged, leaves the mail unflagged and does not
stop the rest of the tick. The mark stops before the first such mail, so the next tick
tries it again, and a Redis counter per UID counts the attempts. After **three** the mail
is given up: ledger outcome `failed`, flagged handled, the mark moves on, and the person
is told "Your reply could not be posted. Open Blob to send it." So one bad mail holds
the mark for at most three minutes and can never stall the mailbox; mails after it in
the same tick are still handled, and the ledger check in step 5 keeps the re-scan from
fetching them twice.

### 4. Receiving one reply (`mail_replies.receive(raw: bytes)`)

In order; the first failure decides the outcome.

| # | Check | On failure |
|---|---|---|
| 1 | A token in `In-Reply-To`, else the last matching entry of `References`; MAC verifies | `ignored` — not ours, or forged. No ledger row, no mail. |
| 2 | The mail's own `Message-ID` is not already in the ledger | return: handled before |
| 3 | Not automatic: no `Auto-Submitted` other than `no`, no `Precedence: bulk/junk/list/auto_reply`, no `X-Autoreply`/`X-Autorespond`, envelope sender not empty | `dropped_auto`. Never answered. |
| 4 | Token not expired | refused: "That email is more than a week old. Open Blob to answer." |
| 5 | The person exists, is not deactivated, is not a bot | `dropped`. No mail: there is nobody to tell. |
| 6 | The address in `From` equals the account's email, case-insensitively | `refused_sender`. The notice goes to the **account's** address, never to the From address. |
| 7 | At most 30 replies per person per hour (Redis counter) | refused: "Too many replies by email this hour." |
| 8 | `assert_channel_access(require_member=True, require_writable=True)`; if the target is a thread, its root still exists and is not deleted; `assert_may_post` | refused, in the words below |
| 9 | Body extracted (below) is non-empty, or at least one file was accepted. Files are stored here, only after step 8 passed, so nothing is stored for somebody who may not post. | refused: "There was no text above the quoted message." |
| 10 | `messages.send` + `messages.announce` + the ledger row, in one `transaction()` | unexpected errors propagate: the mail stays for the next tick |

Refusal wording for step 8 says only what the person already knew — they held an email
from that conversation: "You are no longer in that conversation.", "That channel has
been archived.", "Only admins can post in #name.", "The message you replied to has been
deleted." A guest is covered by the same access check as in the app.

The message is sent with `client_msg_id = "mail:" + sha256(Message-ID).hexdigest()`,
`thread_root_id` from the token, `also_in_channel=False`, and the body as extracted.
Mentions are parsed by `send` as for any message, so `@Janus` in a reply starts a run
exactly as it would from the composer, on the replying person's authority. A mail with
no `Message-ID` of its own uses the SHA-256 of its raw bytes.

Because step 2, the ledger insert and `send`'s own uniqueness all key on the mail's
`Message-ID`, a mailbox read twice, a tick that died between posting and flagging, or
two workers reading at once post once.

### 5. Who may post — the forged From question

Forging `From` alone achieves nothing: without a valid token the mail is not even
fetched. The token exists only in the email Blob sent to the account's own address, so
posting needs (a) a copy of that email and (b) a From line naming its owner. Somebody
who can read the mailbox can already reset the Blob password through it, so the token
grants less than the address already does: one conversation, seven days, posting only,
and every access rule re-checked on arrival.

**Decided by the owner, 2026-12-15 — accounts with two-step sign-in get no reply
token.** The argument above fails for somebody who turned on two-step (ADR 0032): for
them a password reset does not sign in, so their mailbox alone opens nothing, and reply
by email would let whoever reads that mailbox post as them. Their away email stays
today's digest, with no token, no marker and no Reply-To; and a reply whose token names
an account that has turned two-step on since is refused ("Reply by email is off for
accounts with two-step sign-in."). Single-sign-on accounts (ADR 0033) are in the same
position and are **not** excluded: SSO is the server's choice, not a protection the
person asked for. ADR 0044 records both halves.

The remaining case is a forwarded notification whose recipient forges the owner's From.
Not closed in this version. The fix is to require the receiving server's
`Authentication-Results` to say `dmarc=pass`, which depends on the server stamping that
header under a known name; whether tetra does is unverified. Listed under "Not built".

### 6. What becomes the message

- Prefer the `text/plain` part; with only `text/html`, reduce it to text with the
  standard library's parser (block elements to newlines, `<blockquote>` and Gmail's
  `gmail_quote` container dropped).
- Cut at the first of: a line containing the marker; a line that is `-- ` (signature);
  `-----Original Message-----`; an Outlook header block (`From:` followed within three
  lines by `Sent:` or `Date:`); a run of `>`-quoted lines that reaches the end.
- Then drop one trailing attribution paragraph: the last paragraph if it ends with `:`
  and contains the Reply-To address, a date-like number, or "wrote"/"napisao"/"написа"/
  "schrieb"/"a écrit"/"escribió".
- Trim; collapse runs of three or more blank lines to two; cap at the message length
  limit the send route enforces (longer → refused: "That reply is too long for one
  message.").
- Pure functions in `lib/mail_reply_text.py`, hand-written: the Python ports of GitHub's
  reply parser are unmaintained, and the marker line Blob writes itself does most of the
  work in any language.

Files: MIME parts whose disposition is `attachment`, at most ten, go through
`agent_files.store` with the person as uploader — the same blocked extensions, sniffing,
workspace size limit and thumbnails as an upload. Inline parts are ignored (signature
logos). The message posts with whatever passed; each file that did not is one line in a
notice mail ("Your reply was posted, but: …").

### 7. Mail back to the person

One function, `mail_replies.notice`, plain text, `In-Reply-To` their mail,
`Auto-Submitted: auto-replied`, ordinary `Message-ID` (no token: a reply to a notice is
ignored), always to the account's address. At most one per inbound mail (the ledger
row) and five per person per hour; beyond that the refusal is recorded and not mailed.
If the notice cannot be sent, the outcome stands and nothing retries.

### 8. The ledger

Migration `0079_mail_replies` (ask `alembic heads` first; the themes branch may take the
number):

`mail_replies`: `id` uuid pk; `mail_id_hash` text unique (SHA-256 hex of the inbound
`Message-ID`); `user_id` uuid null, FK `users` `ON DELETE SET NULL`; `workspace_id` uuid
null, FK `workspaces` `ON DELETE CASCADE`; `outcome` text, checked: `posted`, `refused`,
`refused_sender`, `dropped_auto`, `dropped`, `failed`; `reason` text null; `message_id` uuid null,
FK `messages` `ON DELETE SET NULL`; `received_at` timestamptz default `now()`, indexed.

No mail text, subject or address is stored. Rows older than 30 days are deleted by the
same tick. Model in `db/models.py`; every query `text()` in `services/mail_replies.py`.

### 9. Configuration

| Setting | Default | |
|---|---|---|
| `IMAP_HOST` | unset | unset = feature off |
| `IMAP_PORT` | 993 | |
| `IMAP_SECURE` | true | false = STARTTLS |
| `IMAP_USER`, `IMAP_PASS` | unset | blank counts as unset (the existing validator) |
| `IMAP_FOLDER` | `INBOX` | |
| `IMAP_DELETE_HANDLED` | false | delete Blob's handled replies instead of marking them read |
| `MAIL_REPLY_TO` | address in `MAIL_FROM` | |

Added to `config.py`, `.env.example` and both services in `docker-compose.prod.yml`.

A limit the README and `.env.example` state: the outgoing mail service must keep the
`Message-ID` Blob writes. Postfix and most SMTP submission services do; Amazon SES and a
few others replace it, and replies then carry no token and are ignored. Blob cannot
detect this from its side, so Health's "0 posted" on a server where people do reply is
the symptom the README names.

On tetra, per instance, with no DNS change and no new mailbox: `IMAP_HOST=
tetra.imbamarketing.com` (the name whose certificate verifies for SMTP; to be confirmed
for port 993 from inside the container before turning it on), `IMAP_USER`/`IMAP_PASS`
the mailbox the instance already sends from. For Hadley that mailbox is also a person's:
leave `IMAP_DELETE_HANDLED` false, and expect handled replies to show as read mail
there. A dedicated mailbox is cleaner whenever the Plesk licence allows one.

### 10. Where an admin sees it

`GET /api/admin/health` gains `replyByEmail`: `enabled`, `at` (last mailbox check),
`ok`, `error`, `posted` and `refused` (counts over 24 hours, from the ledger, this
workspace only). The Health page (`features/admin/sections`) shows one row: "Reply by
email — off", "checked a minute ago, 4 posted today, 1 refused", or "mailbox
unreachable since 14:02: authentication failed". The shared types and
`packages/shared/openapi.json` follow. No other client change: the email's own footer is
where people learn they can reply.

### 11. Records

ADR 0044 "A reply to Blob's email is a message from the person it was sent to", amending
0036's "one email per window" to "one per conversation when replies are on". A paragraph
in `CLAUDE.md` after "Away emails", the README's feature list, and a line in "What's
new" at release.

## Tests

- Pure, run locally: token round-trip, tamper, expiry, cross-kind (an unsubscribe token
  is not a reply token); body extraction against fixture mails (Gmail, Apple Mail,
  Outlook, Thunderbird; plain and HTML-only; English and Serbian attribution lines; top
  posting with signature); header checks for automatic mail.
- `lib/imap.py` against a fake `imaplib.IMAP4_SSL`: a mail without a token is never
  fetched or flagged; the UID mark; pause on login failure.
- With the database (CI): `receive` for each row of the table in §4; posted once when
  received twice; a private channel left since → refused and nothing posted; a guest; an
  archived channel; an admins-only channel at top level and in a thread; an agent mention
  starts a run; files accepted and refused; the away job's grouping, the five-email cap
  and the unchanged digest when off; Health's block.
- The mail fixtures are synthetic: no real address or message text.

## Left to the builder

- Exact wording of the emails and Health row, in the house voice.
- Internal names and the split of functions inside the three new modules.
- Whether the grouping lives in `away_mail.py` or the job.
- The marker line's exact text, provided the cut finds it case-insensitively.

## Not built, on purpose

- Requiring `dmarc=pass` from the receiving server (§5).
- A plus-addressed Reply-To as a second carrier for the token, for mail programs that
  drop `In-Reply-To` (rare; the person gets no answer and no message in that case, since
  such a mail is indistinguishable from any other in the mailbox).
- IMAP IDLE, direct delivery, a "via email" mark in the client, reactions by email.
