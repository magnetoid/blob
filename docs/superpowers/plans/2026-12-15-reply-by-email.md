# Reply by email — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A reply to Blob's away email is posted in Blob as a message from the person it was sent to, in the conversation or thread it was about.

**Architecture:** The away email carries a signed token in its own `Message-ID`; mail programs copy it into `In-Reply-To`. A minute cron in the worker reads an IMAP mailbox, fetches only mails carrying a token, and hands their bytes to `services/mail_replies.receive`, which re-checks access and posts through `messages.send` + `announce` in one transaction, keyed on the inbound `Message-ID`.

**Tech Stack:** Python 3.12, stdlib `imaplib` (in a thread) and `email`, FastAPI, raw SQL via `text()`, arq cron, Redis; React for one Health row.

**Spec:** `docs/superpowers/specs/2026-12-15-reply-by-email-design.md` — read it first; section numbers below (§n) are its.

## Global Constraints

- Off unless `IMAP_HOST`, `IMAP_USER`, `IMAP_PASS` are all set; off, every existing behaviour and test is unchanged.
- No `select(` / `session.add(` in services or routers; no `text(` in routers; every SQL `text()` with bound parameters.
- Token key: `HMAC(SESSION_SECRET, b"blob:mail-reply")`, MAC truncated to 16 bytes; seven-day expiry.
- Accounts with two-step on (`passkey_owners.two_step` for the account's email) get no token, and a reply from one is refused.
- `client_msg_id = "mail:" + sha256(inbound Message-ID).hexdigest()`; with no Message-ID, sha256 of the raw bytes.
- Never fetch, flag or delete a mail without a `blob-reply.` token in `In-Reply-To`/`References`.
- No mail text, subject or address stored. Ledger rows older than 30 days deleted.
- Persist, then broadcast: `send` + `announce` + ledger row in one `transaction()`.
- Migration number: run `uv run alembic heads` first; take the next free number after it (expected `0079`).
- New error wording in plain English, the house voice (short, no blame).
- Commits end with `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`.

## Review Focus

- A reply from a mail program that puts the token only in `References` (not `In-Reply-To`) — must still post. Test in Task 4.
- A reply arriving twice (mailbox re-read after a crash between posting and flagging) — one message. Test in Task 4.
- The person left a private channel between the email and the reply — refused, nothing posted, refusal mail says nothing about the channel's content. Test in Task 4.
- An out-of-office auto-reply to the away email — dropped, never answered. Test in Task 4.
- A personal mail in the shared mailbox (no token) — untouched: not fetched, not flagged. Test in Task 5.

---

### Task 1: Settings and the reply token

**Files:**
- Modify: `apps/api/src/blob_api/config.py` (settings beside `SMTP_*`; add `IMAP_USER`, `IMAP_PASS`, `IMAP_HOST`, `MAIL_REPLY_TO` to the blank-is-None validator; a `reply_by_email_enabled` property)
- Create: `apps/api/src/blob_api/services/mail_replies.py` (token half only in this task)
- Test: `apps/api/tests/test_mail_reply_token.py` (no database)

**Interfaces:**
- Produces: settings `IMAP_HOST: str|None=None`, `IMAP_PORT: int=993`, `IMAP_SECURE: bool=True`, `IMAP_USER/IMAP_PASS: str|None=None`, `IMAP_FOLDER: str="INBOX"`, `IMAP_DELETE_HANDLED: bool=False`, `MAIL_REPLY_TO: str|None=None`; `settings.reply_by_email_enabled -> bool`; `settings.reply_to_address -> str` (MAIL_REPLY_TO or the address in MAIL_FROM).
- Produces in `mail_replies`: `@dataclass(frozen=True) Target(user_id: str, channel_id: str, thread_root_id: str|None, expires_at: datetime)`; `reply_token(user_id, channel_id, thread_root_id, *, now: datetime) -> str`; `read_reply_token(token: str) -> Target | None` (None for any forgery/malformation; expiry *not* checked here); `token_in(headers: Message) -> str | None` (In-Reply-To first, else last `References` entry matching `<blob-reply.{token}@…>`); `TOKEN_TTL = timedelta(days=7)`; `message_id_for(token: str) -> str` returning `<blob-reply.{token}@{sender domain}>`.

- [ ] **Step 1: Write failing tests** — `test_round_trip` (fields come back, `thread_root_id` None for top-level); `test_tampered_payload_or_mac_is_none`; `test_unsubscribe_token_is_not_a_reply_token` (`read_reply_token(away_mail.unsubscribe_token(uid)) is None`); `test_expiry_is_seven_days`; `test_token_is_message_id_safe` (matches `^[A-Za-z0-9_.-]+$`, len < 110); `test_token_in_prefers_in_reply_to_then_last_reference`; `test_enabled_needs_all_three` (monkeypatch settings).
- [ ] **Step 2:** `cd apps/api && uv run pytest tests/test_mail_reply_token.py -q -p no:cacheprovider` → fails on import.
- [ ] **Step 3: Implement** per spec §2: `struct.pack(">B16s16s16sI", 1, uuid.bytes…, int(expiry))`, zeros for no thread; `hmac.compare_digest`.
- [ ] **Step 4:** same command → PASS; `uv run mypy src && uv run ruff check src tests`.
- [ ] **Step 5: Commit** `feat(api): reply-by-email settings and its signed token`.

### Task 2: What becomes the message body

**Files:**
- Create: `apps/api/src/blob_api/lib/mail_reply_text.py`
- Create: `apps/api/tests/fixtures/mail/*.eml` (synthetic: gmail_plain, gmail_html_only, apple, outlook, thunderbird_sr, signature_top_post, auto_reply)
- Test: `apps/api/tests/test_mail_reply_text.py` (no database)

**Interfaces:**
- Produces: `MARKER = "-- Reply above this line to answer in Blob --"`; `@dataclass Parsed(text: str, files: list[MailFile], automatic: bool, message_id: str|None, sender: str)`; `@dataclass MailFile(name: str, mime: str|None, data: bytes)` (shape of `agent_files.Handed`); `parse(raw: bytes, *, reply_to: str) -> Parsed`; `new_text(body: str, *, reply_to: str) -> str`; `html_to_text(html: str) -> str`; `is_automatic(msg: EmailMessage) -> bool`.

- [ ] **Step 1: Write failing tests** — one per fixture asserting `parse(...).text` equals exactly the typed reply; `test_marker_cut_is_case_insensitive`; `test_signature_dash_dash_space_cut`; `test_outlook_header_block_cut`; `test_serbian_attribution_dropped` ("…Ana napisao/la:"); `test_inline_parts_ignored_attachments_kept_at_most_ten`; `test_automatic` for `Auto-Submitted: auto-replied`, `Precedence: bulk`, `X-Autoreply`, empty `Return-Path: <>`, and `Auto-Submitted: no` → not automatic; `test_three_blank_lines_collapse_to_two`.
- [ ] **Step 2:** run → fails.
- [ ] **Step 3: Implement** per spec §6 with `email.parser.BytesParser(policy=policy.default)` and `html.parser.HTMLParser`; cut order exactly as §6.
- [ ] **Step 4:** run → PASS; mypy, ruff.
- [ ] **Step 5: Commit** `feat(api): reduce an email reply to the words above the quote`.

### Task 3: The ledger

**Files:**
- Create: `apps/api/src/blob_api/db/migrations/versions/0079_mail_replies.py` (number per `alembic heads`; style of `0067`)
- Modify: `apps/api/src/blob_api/db/models.py` (class `MailReply` beside `NotificationMail`)
- Modify: `apps/api/tests/conftest.py` (`mail_replies` into `TRUNCATE`)

**Interfaces:**
- Produces: table `mail_replies` exactly as spec §8, outcomes `posted, refused, refused_sender, dropped_auto, dropped, failed`, unique `mail_id_hash`, index `mail_replies_received` on `received_at`, index on `(workspace_id, received_at)`.

- [ ] **Step 1:** write migration + model.
- [ ] **Step 2:** verified in CI (`alembic check` quiet, `alembic upgrade head` in conftest); locally `uv run mypy src`.
- [ ] **Step 3: Commit** `feat(api): mail_replies — what became of each reply by email`.

### Task 4: Receiving one reply

**Files:**
- Modify: `apps/api/src/blob_api/services/mail_replies.py`
- Test: `apps/api/tests/test_mail_replies.py` (database)

**Interfaces:**
- Consumes: Task 1 token, Task 2 `parse`, Task 3 table; `channel_service.assert_channel_access`, `message_service.assert_may_post/send/announce`, `agent_files.store`, `passkeys.two_step_required`, `lib.mail.send_mail`.
- Produces: `Outcome = Literal[...]` (six values + `"ignored"`, `"duplicate"`); `async receive(raw: bytes, *, now: datetime|None=None) -> Outcome`; `async already_handled(mail_id: str|None) -> bool`; `async give_up(raw_or_id..., user_id) -> None` records `failed` and notices; `async notice(to: str, in_reply_to: str|None, text: str) -> None` (rate 5/person/hour, Redis `mail:replies:notice:{uid}`); `async counts(session, workspace_id, since) -> tuple[int, int]` (posted, refused incl. refused_sender); `async prune(session, now)` (30 days).

- [ ] **Step 1: Write failing tests**, each building a reply mail with `email.message.EmailMessage` whose `In-Reply-To` is `message_id_for(reply_token(...))`:
  - `test_dm_reply_posts_once_as_the_person` — `receive` twice → `"posted"` then `"duplicate"`; one message, author Ana, body exact, in the DM, socket/notify fired (`announce` called).
  - `test_token_only_in_references_posts`.
  - `test_thread_reply_lands_in_thread` (`thread_root_id` set, `also_in_channel` false).
  - `test_forged_token_is_ignored_and_unrecorded`.
  - `test_wrong_from_is_refused_and_notice_goes_to_account` (notice `to` == account email).
  - `test_expired_is_refused`; `test_two_step_account_is_refused`.
  - `test_left_private_channel_refused_nothing_posted`; `test_archived_channel_refused`; `test_guest_outside_channel_refused`; `test_admins_only_top_level_refused`; `test_thread_root_deleted_refused`.
  - `test_auto_reply_dropped_without_notice`; `test_deactivated_dropped`.
  - `test_empty_body_refused`; `test_too_long_refused` (> `MESSAGE_MAX_LENGTH`).
  - `test_thirty_first_reply_in_an_hour_refused`.
  - `test_agent_mention_starts_a_run` (reuse the fake-agent fixture from `tests/test_agent_chains.py`/`test_agui*.py`; assert one `agui_run` enqueued).
  - `test_files_attached_and_refused_file_noticed` (MinIO-dependent: skip like other attachment tests); `test_no_files_stored_when_refused`.
  - `test_ledger_has_no_text` (row has only the §8 columns filled; `reason` is the refusal code).
- [ ] **Step 2:** CI only (no local Postgres). Locally: `uv run mypy src tests/test_mail_replies.py`, ruff.
- [ ] **Step 3: Implement** the §4 table in order (access before files). Refusal → ledger row + `notice`; `refused`/`failed` reason codes: `expired, two_step, rate, not_member, archived, posting_restricted, mention_restricted, root_deleted, empty, too_long`. Map `AppError` codes from `assert_channel_access`/`assert_may_post` to these.
- [ ] **Step 4: Commit** `feat(api): a reply by email becomes the person's message`.

### Task 5: Reading the mailbox

**Files:**
- Create: `apps/api/src/blob_api/lib/imap.py`
- Create: `apps/api/src/blob_api/jobs/mail_replies.py`
- Modify: `apps/api/src/blob_api/jobs/worker.py` (`cron(read_mail_replies, second=25)`, registered only when `settings.reply_by_email_enabled`)
- Test: `apps/api/tests/test_mail_replies_job.py` (fake `imaplib` client; Redis)

**Interfaces:**
- Produces in `lib/imap.py`: `class Mailbox` (context manager over `imaplib.IMAP4_SSL`/`IMAP4`+`starttls`, timeout 20 s) with `uidvalidity: int`, `search_since(uid: int, since: date) -> list[int]`, `headers(uids) -> dict[int, tuple[EmailMessage, int]]` (header fields + size, `BODY.PEEK`), `fetch(uid) -> bytes` (`BODY.PEEK[]`), `mark_handled(uid, *, delete: bool)`. `open_mailbox() -> Mailbox` raises `MailboxError` on connect/login/select failure. Sync; job wraps each call in `asyncio.to_thread`.
- Produces in job: `async read_mail_replies(now=None) -> int`; Redis keys `mail:replies:paused` (15 min), `mail:replies:mark:{uidvalidity}`, `mail:replies:tries:{uidvalidity}:{uid}` (expires 1 day), `mail:replies:last` (JSON `{at, ok, error}`); `async last_check() -> Check | None`.

- [ ] **Step 1: Write failing tests** — `test_mail_without_token_is_never_fetched_or_flagged`; `test_handled_mail_is_seen_not_deleted_by_default`; `test_delete_handled_deletes_and_expunges`; `test_mark_advances_and_is_kept_per_uidvalidity`; `test_scans_at_most_fifty`; `test_already_in_ledger_is_flagged_without_fetch`; `test_over_25mb_refused_from_headers`; `test_raising_mail_retried_then_given_up_after_three` (mark held, then `failed` + notice, mark moves); `test_login_failure_pauses_fifteen_minutes_and_records_error`; `test_starttls_required_when_not_secure`; `test_off_does_nothing`.
- [ ] **Step 2:** run (Redis needed: CI; fake client tests that need no Redis can run locally) → fail.
- [ ] **Step 3: Implement** per spec §3; prune ledger once per tick.
- [ ] **Step 4:** mypy, ruff; commit `feat(worker): read replies to Blob's email once a minute`.

### Task 6: One replyable email per conversation

**Files:**
- Modify: `apps/api/src/blob_api/lib/mail.py` (`send_mail(..., message_id: str|None=None, reply_to: str|None=None, in_reply_to: str|None=None)`)
- Modify: `apps/api/src/blob_api/services/away_mail.py` (`waiting` also returns `channel_kind` already, add nothing else; new `group(items) -> list[Conversation]`; `compose_conversation(person, conversation, token) -> Email`; digest gets `replyable` flag for the "Open Blob to answer these." line; `Person` gains `two_step: bool` from `due`'s query via `LEFT JOIN passkey_owners po ON po.email = u.email`)
- Modify: `apps/api/src/blob_api/jobs/away_mail.py`
- Test: extend `apps/api/tests/test_away_mail.py`

**Interfaces:**
- Consumes: Task 1 `reply_token`, `message_id_for`, `settings.reply_to_address`, `MARKER` from Task 2.
- Produces: `@dataclass Conversation(channel_id, thread_root_id|None, reply_root_id|None, items)` — `reply_root_id` is the thread root, or for channel mentions the newest listed mention's id, None for DMs; `REPLYABLE_PER_TICK = 5`.

- [ ] **Step 1: Write failing tests** — `test_off_still_one_digest` (existing tests untouched and green); `test_on_one_email_per_conversation_with_token_and_reply_to`; `test_channel_mention_token_targets_newest_mention`; `test_more_than_five_conversations_rest_in_one_digest`; `test_two_step_account_gets_digest_without_token`; `test_failed_second_send_pauses_and_keeps_queue`.
- [ ] **Step 2:** CI; locally mypy/ruff.
- [ ] **Step 3: Implement** per spec §1.
- [ ] **Step 4: Commit** `feat(api): an away email per conversation, which can be answered`.

### Task 7: Health

**Files:**
- Modify: `apps/api/src/blob_api/schemas/admin.py` (`ReplyByEmailHealth(enabled: bool, at: datetime|None, ok: bool|None, error: str|None, posted: int=0, refused: int=0)`; `HealthOut.reply_by_email: ReplyByEmailHealth | None = None`)
- Modify: `apps/api/src/blob_api/routers/admin.py` (`_reply_by_email_health(workspace_id)`; counts over 24 h via `mail_replies.counts`)
- Modify: `packages/shared` types + `pnpm openapi`
- Modify: the Health section in `apps/web/src/features/admin/sections/` (find with `grep -rl "backup" apps/web/src/features`) — one row
- Test: `apps/api/tests/test_admin_health*.py` (or the file that tests `/api/admin/health`), and the section's `.test.tsx`

- [ ] **Step 1: Write failing tests** — API: off → `{"enabled": false}`; on with a recorded check and two ledger rows → counts. Web: renders "Off", "Checked … · 4 posted, 1 refused today", and the error line.
- [ ] **Step 2–3:** implement; `pnpm --filter web exec vitest run <file>`, typecheck.
- [ ] **Step 4: Commit** `feat: Health says whether replies by email are being read`.

### Task 8: Records and configuration

**Files:** `.torsor/architecture/decisions/0044-a-reply-to-blobs-email-is-a-message-from-the-person-it-was-sent-to.md` (format of 0036; links 0036, 0032, 0033; records the two-step decision and the relay `Message-ID` limit); `CLAUDE.md` (paragraph after "Away emails"; "forty-three ADRs" → "forty-four"); `README.md` (feature line + the relay limit); `.env.example`, `docker-compose.prod.yml` (both services) with the §9 settings.

- [ ] **Step 1:** write; `torsor guard --strict --severity error` on the changed `.py` files.
- [ ] **Step 2: Commit** `docs: ADR 0044, reply by email`.

### Final: the gate and the pull request

- [ ] `pnpm check` (or, if the worktree's toolchain cannot be installed for disk, each half's typecheck/lint/unit run that needs no database, stated in the PR); `cd apps/api && uv run alembic check` needs Postgres → CI; `torsor guard --strict --severity error $(git ls-files '*.py')`.
- [ ] Push `feat/reply-by-email`, open a PR to `main`, never merge; read CI and fix until green.
