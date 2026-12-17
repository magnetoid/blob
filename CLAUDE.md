# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

# Blob — working notes for agents

Architectural memory lives in `.torsor/` and is the source of truth. This file is the
digest that loads every session; run the commands below when you need depth.

| Need | Command |
|---|---|
| Full project primer | `torsor primer` |
| Who calls this symbol | `torsor impact <symbol>` |
| Path between two symbols | `torsor connect <a> <b>` |
| Find a file or symbol | `torsor find <query>` |
| Check a change against intent | `torsor guard` |
| The whole gate | `torsor verify` |

Read before changing the equivalent code: the traps list in
`.torsor/active/context.md`. It records the failures this codebase has already sprung —
FastAPI's 422 vs the client's 400, `isoformat()` precision, the partial display-name
index, the asyncpg uuid codec, AG-UI's SCREAMING_SNAKE wire values, and the Coolify and
firewall mistakes that took production down. `.torsor/architecture/decisions/` holds the
forty-four ADRs; the principles below are their summary, not a substitute. 0043 is the
design layer (shadcn's look, below) and 0013–0020,
0022–0030 and 0040 are the agentic surface — chains, work channels, summaries and nudges, the MCP
caller, whose an agent is, that Blob ships no agent of its own (0019), how an agent hands
over a file (0020), that an agent may use Blob's tools (0022, which brings back 0017's
room bound), that a task handed to an agent is a message from the person who handed it
(0023), that what an agent remembers is the conversation's or one person's (0024 — its readable
notes too, since M2), and
what an operator can see of agents — traces, `/metrics`, a run's events, an app's last
ten errors (0025), that an admin may let an agent follow a channel and hear what was
not addressed to it — every message, files, or the questions nobody answered (0026), that an admin may connect an MCP server whose tools chosen
agents use through Blob (0027), that a decision in the log is a person's while an agent
may only propose one (0028), that an assistant may sign in to `/api/mcp` as its person
(0029), that what agents cost is counted from their reports and priced by the
workspace, never measured (0030), and that an agent may come back to a conversation later
as its run waiting until a time, on the same person's say-so (0040) — and are the ones this
digest compresses hardest, so read them before
changing that code. The shortest way in: an agent in a workspace is either the
workspace's (`plugins.owner_user_id` NULL — an admin installed it for everyone, like the
`magnetoid/janus` agent, the one Blob seeds) or one person's (set — theirs, listed only
for them, lent out through `agent_delegations`); an assistant holding an `mcp_token` is
neither, because it is the person (0016, 0018).

`docs/` carries the three integrator guides (`apps.md`, `agent-socket.md`,
`agent-terminal.md`), the backup-and-restore runbook (`backup.md`) and the six-month plan
(`roadmap.md`); those five are current, and the rest (`superpowers/`, the audits) is
planning history. The README's "What isn't built yet" list is the other thing to read
before building on a feature: a column or a disabled button is not evidence the feature
exists — huddles and voice messages were both exactly that, server-side and unshipped,
until M3.

## Commands

The repo is a pnpm workspace that also drives the Python backend: `apps/api/package.json`
is a shim whose scripts shell out to `uv run`. Root scripts are the normal entry point.

| Task | Command |
|---|---|
| First time — install both toolchains | `pnpm install && (cd apps/api && uv sync)` |
| The gate — tsc + eslint + ruff + mypy --strict + vitest + pytest | `pnpm check` |
| Build the client and the shared package | `pnpm build` |
| Dev servers — API on :3000, web on :5173 | `pnpm dev` |
| Job worker (notifications, unfurls, plugin delivery) | `pnpm worker` |
| Migrate — advisory-locked, same path the container entrypoint takes | `pnpm migrate` |
| Seed a demo workspace | `pnpm seed` |
| Regenerate `packages/shared/openapi.json` | `pnpm openapi` |
| Refresh the history "What's new" shows | `pnpm stamp` (before a release commit) |
| First load against its gzip budget (CI runs it) | `pnpm build && node scripts/bundle-budget.mjs` |
| The client against a fresh server, as CI does | `E2E_BASE_URL=… pnpm --filter @blob/e2e e2e` |

`pnpm check` is `typecheck && lint && test` fanned out over the workspace, so the Python
half rides in through `apps/api/package.json`'s shim. Two things it does **not** run:
`alembic check` and `torsor guard`. CI runs both as separate steps, so a green `pnpm check`
is not a green CI.

Backend, from `apps/api/`:

```bash
uv run pytest -q -n 4                              # ~2,150 tests; needs Postgres + Redis
uv run pytest -q                                   # the same, serially — slower, one database
uv run pytest tests/test_messages.py -q            # one file
uv run pytest tests/test_messages.py::test_sending_is_idempotent_for_a_repeated_client_msg_id -q
uv run pytest -q -k "unread or mention"            # by name
uv run mypy src                                    # strict
uv run ruff check src tests                        # ruff format src tests to fix
uv run alembic check                               # drift: models vs live schema, must stay quiet
uv run alembic upgrade head
```

Frontend, from `apps/web/`:

```bash
pnpm exec vitest run                               # ~160 files, happy-dom, no browser needed
pnpm exec vitest run src/lib/outbox.test.ts        # one file
pnpm exec vitest run -t "stores and reloads queued entries"   # by name
pnpm typecheck                                     # tsc --noEmit
pnpm lint                                          # eslint
```

Tests need a real Postgres (`blob_test`) and Redis (db 15) on localhost —
`docker compose up -d` starts Postgres, Redis, MinIO and MailHog. The attachment and
feedback-snapshot tests **skip** without MinIO, which is green while proving nothing, so
bring storage up before trusting a clean run of those. `conftest.py` migrates once per
session and `TRUNCATE`s before every test; the event loop is session-scoped because the
engine and Redis clients are bound to the loop that created them.

**A merge to `main` ships to production.** `.github/workflows/ci.yml` runs four jobs —
`check` (the gate plus `alembic check`; it also builds the client, runs
`scripts/bundle-budget.mjs` and fails if the build rewrote the committed
`apps/web/src/lib/cn-tables.ts`), `image` (build the Dockerfile, write its SBOM and
fail on a fixable critical with pinned Syft/Grype binaries, boot `docker-compose.prod.yml`
plus `e2e/compose.ci.yml`, hit `/healthz` and `/readyz`, then `pnpm --filter @blob/e2e e2e`:
the client as two people against that server, and axe on seventeen pages), `supply-chain`
(pip-audit, pnpm audit, gitleaks) and `intent` (`torsor guard --strict --severity error`
over `git ls-files '*.py'`). The e2e run founds the workspace, so it needs a *fresh*
server and runs once — no retries. On a green push to
`main` a fifth job, `deploy`, POSTs `/api/v1/deploy` carrying **both** application
uuids, so one call ships both instances and Coolify queues them rather than building
them side by side — the server is fixed at one concurrent build, which is the 2026-09-05
rule. A push is live nine or ten minutes later, not one.

The workflow fetches Docker Hub's images through `mirror.gcr.io`, because Docker Hub can
refuse GitHub's shared runners for hours (429, 2026-12-16) and a gate that cannot start
ships nothing; the Dockerfile and `docker-compose.prod.yml` still name Docker Hub.

**Production runs the image CI tested (since 1.16.0).** The `image` job builds once,
bakes the commit in (`BLOB_IMAGE_COMMIT`), boots and drives *that* image, and on main
publishes it as `ghcr.io/magnetoid/blob:<sha>`. `docker-compose.prod.yml` names
`ghcr.io/magnetoid/blob:${BLOB_IMAGE_TAG:-latest}` for app and worker — no `build:` — so
Coolify pulls rather than builds. `deploy` fetches the manifest with no credential first
(a private package fails there, before the servers change), sets `BLOB_IMAGE_TAG` to its
commit on both Coolify apps, asks for the deploy, polls `/readyz` on both origins until
each reports that commit (it prefers `BLOB_IMAGE_COMMIT` over Coolify's `SOURCE_COMMIT`),
and only then moves `latest`. It still steps aside when main has moved on, and has its own
never-cancelled concurrency group. Before 1.16.0 Coolify built the **tip of main** itself,
so a commit pushed mid-build could ship on another run's gates (seen 2026-09-14); the
build is also what twice took the host down. To build from source instead, a fork puts
`build: .` back in place of `image:`.

That gate was fiction until 2026-09-13: its secret had never been set on this
repository, so what actually deployed was two repository webhooks that rebuilt both apps
a minute after every push, **ungated** — a red build shipped as eagerly as a green one,
the exact thing the job exists to prevent. The webhooks (ids `670512272` and
`677681557`) are now disabled, and re-enabling them is the one step that reverts this.
Do not leave both paths on: every push would build twice, and the rule above is one
build at a time.

To ask what is deployed, read `SOURCE_COMMIT` off the running container or
`bootstrap.serverCommit` in the client. **Do not** grep a seven-hex string out of the
served bundle: `pnpm stamp` checks sixty commit subjects into the source, so the first
match is the newest *stamped* commit and not the one running. That probe is how both
instances were reported 38 commits behind on 2026-09-13 while both were serving the tip.

## Architecture

Two tiers, three processes: the FastAPI app (HTTP + WebSocket), the arq worker, and the
React client. In production all of it is one image on one origin — `web.py` mounts the
built client last, so every real route wins first and unknown paths under `/api` and
`/ws` get a 404 rather than index.html.

**The write path.** `routers/` shape and authorize; `services/` hold the logic and the
hand-written SQL; `db/engine.transaction()` yields `(session, after)` and drains
`after`'s callbacks *past* COMMIT. That is persist-then-broadcast made structural rather
than remembered — see `services/messages.py:send` for the canonical ordering. Routers may
import services; nothing imports routers back.

**The read path for live updates.** `realtime/hub.py` fans out by user and by channel to
local sockets and publishes to Redis, where sibling processes re-broadcast to theirs — a
second container needs no code change. The socket only *delivers*: every write is REST,
so an outage costs live updates and never data. `socket.ts` reconnects with backoff and
asks the server what it missed instead of assuming the gap was empty.

**The wire contract.** `packages/shared/` is the client's view of the server — types, zod
schemas, and `protocol.ts`. `protocol.ts` and `realtime/protocol.py` are hand-written
twins because the socket carries a discriminated union that OpenAPI would not describe;
`tests/test_protocol_parity.py` parses the TypeScript and compares, because the drift is
otherwise silent (rename an event and the client just ignores a frame forever).

**Auth.** `SessionMiddleware` in `main.py` is pure ASGI — `BaseHTTPMiddleware` interferes
with streaming and background tasks — and resolves the cookie once per request against an
allowlist (`PUBLIC_ROUTES`, `PUBLIC_PREFIXES`). There are three kinds of caller, not two.
A person carries a session cookie. `/api/v1/` is the app callback API: it bypasses the
cookie check because it authenticates with a bot token, and enforces that itself on every
route via `current_bot`. `/api/mcp` is the third (ADR 0016) — somebody's assistant reaching
in, holding an `mcp_tokens` row that resolves to a *user*, not a bot, because an assistant
acting for a person should have exactly that person's reach and show up in the audit log as
them. It is listed in `PUBLIC_ROUTES` as three exact `(method, path)` pairs and **not** as
a prefix: `PUBLIC_PREFIXES` is a `startswith` test, and `/api/mcp` as a prefix would also
open the routes next door that mint credentials. Since ADR 0029 an assistant may also
*sign in* for that token — Blob is the OAuth authorization server for its own endpoint, so
Claude or ChatGPT given only the address finds the way from the 401's `WWW-Authenticate`.
Its routes (`/.well-known/…`, `/oauth/token|register|revoke`) live outside `/api`, read no
cookie, and are in `ORIGIN_EXEMPT` rather than either allowlist; `/oauth/authorize` is the
client's consent page, and its two calls are ordinary `/api/oauth/…` routes. A grant mints
`mcp_tokens` rows with `grant_id` set and an hour to live, which the token lists leave out.

A person's sign-in is the *address's*, not the row's (ADR 0031): the devices list, the
sign-in record (`account_events`) and "sign out everywhere else" span every workspace the
address is in, because the switcher crosses between them without a password — and the
last also ends the address's OAuth grants, or a refresh token brings an assistant back.
Anything that hands out lasting reach (an MCP token, approving an assistant, a role, a
reset link, an app's token) depends on `require_recent_auth`: 403 `reauth_required` once
`sessions.reauth_at` is older than fifteen minutes, which the client answers globally by
asking and resending (`lib/stepUp.ts`). A workspace switch carries `reauth_at` over; never
mint a session as fresh for anything that did not just check a credential. Passkeys (ADR 0032)
are the address's too (`passkeys`, `passkey_owners`): one signs in alone, confirms, or —
when the person turns on two-step — is asked for after the password, in which case login
answers a `twoStep` challenge instead of a session and a reset does not sign them in.
Every ceremony's challenge is single-use in Redis and bound to what began it; the server,
not `allowCredentials`, checks whose key answered. Single sign-on (ADR 0033) is the server's —
providers are set up by its administrator — and who signed in is (provider, `sub`), never
the email claim alone: a first sign-in links by address only on `email_verified` exactly
`true`, within the allowed domains, with no other subject on that address; new people only
by invitation or a join workspace that names its domains. Every round trip starts with a
same-origin `POST /api/auth/sso/begin` and its state is bound to the browser by a cookie.

A `guest` (ADR 0034) sees the channels they were let into, the people in them, and
nothing else. "Public" means public to members: any query where `kind = 'public'` opens a
channel to somebody who has not joined it must say `AND NOT` `db/visibility.VIEWER_IS_GUEST`,
and any list of people answered to a guest is filtered by `db/visibility.GUEST_SEES`.
A new query of either kind that forgets is a leak; `tests/test_guests.py` is the boundary.

**Errors are a contract.** The codes in `lib/errors.py` are what `apps/web/src/lib/api.ts`
branches on. Don't rename them, and keep FastAPI's 422 remapped to 400 `invalid_input`.

**Schema.** `db/models.py` defines it and drives Alembic; migrations live in
`db/migrations/versions/` with `0001_baseline` running the original TypeScript server's
SQL verbatim, so an existing database is adopted rather than rebuilt. `alembic check`
runs in CI — if the models drift, the next autogenerate proposes dropping the generated
column and the partial indexes.

The chain is sequential, `0001` … `0053` at 1.8.0, so the highest number is the head
(`ls db/migrations/versions | tail -1` is the current answer; this digest lags). That is a
convention the files keep, not one Alembic enforces: `alembic revision` names a migration
by hash, and one arrived that way, chained from `0031` while main had reached `0034`. Two
heads, and `alembic upgrade head` refuses to pick a side — which does not fail one test, it
fails **every** test at setup, because `conftest.py` migrates before it does anything else.
A wall of errors with no assertion in it is this until proven otherwise. Ask
`uv run alembic heads` before writing a `down_revision`, and rename a generated migration
into the sequence while it is still unapplied, because the revision id is what a deployed
database has recorded and renaming it later strands that database.

**Apps and agents.** `plugins/` is the integration layer: a manifest and scope catalogue,
SSRF-guarded registration and every request after it pinned to the address it was checked
at (`plugins/egress.py`), a bot that is a real `users` row (so `author_id` stays a valid FK
and mentions, search and DMs work with no frontend change), HMAC-signed delivery through a
transactional outbox that the worker drains one request at a time per plugin.
`plugins/agui.py` is a pure bytes-in/writes-out function — Blob is the AG-UI *client* and
the agent is the server, which is the direction every agent framework already ships.

The one exception is `runtime: "socket"` (`plugins/gateway.py`, ADR 0012), for an agent
with no address at all — on a laptop, behind NAT. It dials Blob and holds a WebSocket, and
runs go down that pipe. Only the *transport* reverses: the agent still answers runs it did
not start, and the same `Fold` reads the same events. The part that bites is that the
process holding the socket is not the process running the job — mentions are the worker's,
sockets are an API process's — so every run crosses through Redis, which is why the holder
claims a run id with `SET NX` and why `stream_events` subscribes before it publishes.

**What sits on top of the plugin layer.** `plugins/` is the transport; these nine are the
product built on it. Each of the first three departs from a rule an earlier ADR set, so
the ADR is the place to look before changing them.

* **Chains** (`services/agent_chains.py`, ADR 0013). "Only a person's message starts a
  run" was the loop guard, and it was structural rather than a counter. A chain replaces
  it: a person roots one, an agent's reply may extend it by one hop, a person's answer
  resumes a run that stopped to ask. The authority that flows down the chain is the
  rooting person's, which is why an agent only its owner may command cannot be reached
  through somebody else's hop.
* **Work channels** (`services/work.py`, `features/work/`, ADR 0014). An ordinary private
  channel with a `work_items` row attached — no fifth channel kind — so threads, mentions,
  Stop, `/allow`, archiving and search all work unchanged, and the row is only what makes
  the client draw the tabs. Artifacts are **data**: a diff is coloured text, a document is
  markdown through the message renderer, a page runs in a sandboxed frame and only after a
  person asks for it. Blob executes nothing an agent publishes (ADR 0007). Since M2 · A10
  an artifact published again under its title is its next version, each artifact has one
  review thread, and a person's "request changes" mentions the author there — an agent
  author gets an ordinary run on the reviewer's authority (0014's addendum).
* **The agent Blob ships with is Janus** (`services/janus_agent.py`, ADR 0019). Seeded
  into every workspace through the ordinary install path when `JANUS_AGUI_URL` and
  `JANUS_SIGNING_SECRET` are set, so it is a `plugins` row with a bot in `users` and an
  admin revokes it with the same two clicks as anything else. The seeder sets
  `plugins.in_every_public_channel`, which is what puts it into a public channel founded
  *later* (`services/channels.create_channel`), and `plugins.answers_dm_without_mention`,
  which is what lets a DM with it need no `@` — a mention needs membership, and an agent
  absent from a new room is silently deaf in it. Nothing an admin installs by hand gets
  either flag. Neither flag is the *identity*, though — that is `services/seeded.py`
  (slug `janus`, runtime `external`, no owner), and it is what the workspace's
  instructions (`plugins.instructions`, forwarded as `forwardedProps.instructions`), the
  everywhere switch, the home view's resident agent and the auto-join into a channel
  founded now all key on, so a workspace that turns the switch off still has an agent and
  a hand-installed row is refused both controls. `Agents & apps → Janus` is the console
  page for all of that, and its server half reads and changes what Janus *is* through
  `services/janus_console.py` — a client of Janus's own `/health`, `/v1/config` and three
  more, bearing `JANUS_API_SERVER_KEY` at an address composed from `JANUS_AGUI_URL` and
  never from a request; a provider key typed there passes through this process to Janus
  and is gone, with no row, log line or response body carrying it, and `config.yaml` comes
  back to the page with its inline keys redacted — by Janus itself since 0.17.1, and again
  here — so a save still holding the placeholder is refused rather than written. Blob runs no agent of its own any more: `lib/llm.py` is
  deliberately the smallest possible provider layer with two callers — the unread recap
  and thread summaries. Do not grow it into a framework.
* **Summaries and nudges** (`services/agentic.py`, `services/unanswered.py`, ADR 0015).
  `thread_summaries.provider` records *which* engine wrote a row: `heuristic-v1` for the
  keyword scan that runs when no model is configured, `llm:<model>` otherwise. Both
  production instances run with no model, so every path has to be honest in that state.
  Nudges go to the asker alone — see the privacy principle below.
* **Blob's tools, for an agent** (`jobs/agui_tools.py`, ADR 0022). An admin may offer an
  agent the MCP catalogue as AG-UI client-executed tools. Blob runs every call as the
  person the chain is on, inside the room it was asked in — a private channel outside it
  is "no such channel" — and every `post_message` stops the run for that person's
  Approve. The run job loops (stream, run the calls, continue) under one wall clock and
  eight rounds. `ask_agent` ends a round too: the run goes `waiting`, holding no worker,
  and the asked agent's finish enqueues `agent_heard`, which resumes it with the answer as
  the call's result — a resume like an approval's, with a minute cron as the net.
* **Tasks handed to an agent** (`services/task_dispatch.py`, ADR 0023). Assigning a task
  to an agent posts a hand-off from the assigner in the task's thread, mentioning the
  agent alone (`messages.send(mention_user_ids=)`), so its run is an ordinary mention on
  that person's authority. The run's ending settles the task by `dispatch_message_id`,
  which is the run's chain id, and only while the task is still in progress with that
  agent. A scheduled run is a scheduled message that mentions an agent — no row of its
  own.
* **Files from agents, and the file panel** (`services/agent_files.py`,
  `features/messages/FilePreviewPanel.tsx`, ADR 0020). An agent hands over a file inside
  the run it is answering — `CUSTOM` events `blob.file.start`/`chunk`/`end`, base64
  pieces — because the Janus beside Blob holds no credential to upload with. The file
  meets a person's upload rules and rides on the answer; anything refused is a line under
  it, never an absence. Clicking a file opens it in the right-hand column: text from
  `/api/attachments/:id/preview` as inert `text/plain`, a PDF inline, a web page from
  `/api/attachments/:id/page` under its own `sandbox` header — never `srcdoc`, which
  inherits the app's policy and has every inline script refused.
* **Tools from MCP servers** (`plugins/mcp_client.py`, `services/mcp_servers.py`, ADR
  0027). Blob as an MCP *client* — the other direction from `/api/mcp`. An admin connects a
  server; Blob lists its tools, stores them, and offers the granted agents `<slug>__<tool>`
  beside its own tools, making every call itself with the server's credential
  (`mcp_server_secrets`, never returned). Each tool's policy is `write_approval`'s values
  plus `off`; `ask` stops the run like a post and shows the person every argument. The
  client is dual-era: 2026-07-28 (stateless, `Mcp-Method`/`Mcp-Name`, `x-mcp-header`
  mirrored) with the legacy `initialize` fallback, and the era is kept on the row. A
  follow run gets none of them, and the network guard runs before every request.
* **The agent terminal** (`routers/agent_shell.py`, `lib/agentTerminal.ts`). A third
  WebSocket endpoint beside `realtime/ws.py` and `plugins/gateway.py`, pumping bytes
  between a PTY and xterm.js. It authenticates with the ordinary session cookie —
  `SessionMiddleware` resolves those for websocket scopes too — because minting a
  credential for it would mean a long-lived secret that opens a root shell.
  `services/agent_shell.py` decides who may open one; the router decides nothing.

**Calls** (`services/calls.py`, `lib/livekit.py`, `features/calls/`, ADR 0021) are a
LiveKit room that belongs to one conversation, in two kinds — a huddle and a video
meetup — and sit apart from the six above: LiveKit carries the media, not AG-UI, and none
of the plugin/agent machinery applies. Both kinds ship: a meetup opens full screen, a
huddle starts from the conversation header with microphones only and lives in the bar,
and each has its own admin page. Four things to know before touching it. A call **inherits its conversation's access** — `start`, `token` and
`end` all pass `assert_channel_access(require_member=True)`, so a private channel's call
answers 404 to an outsider exactly as the channel does (`tests/test_calls.py` pins it);
`start` alone also asks for `require_writable`, so an archived channel's call can still be
joined and ended but no new one begins there,
and there is one live call *of each kind* per conversation — a partial unique index
settles two people clicking start at once, and starting one that is already live joins it
rather than erroring. Who is in a call is kept only while they are: LiveKit's webhooks say
who joined, who left and when a room closed, signed with the LiveKit key and verified by
the route itself (`POST /api/calls/livekit`, an exact pair in `PUBLIC_ROUTES` next to
`/api/mcp`, public because LiveKit holds no session), and a worker sweep asks LiveKit
directly once a minute for anything a webhook missed. `call_participants` rows go when
someone leaves and when the call ends, so Blob keeps no attendance history. On the client
the connection itself is one `Room`, held outside React in `features/calls/engine.ts`:
more than one surface can show the same call — the bar and full screen today — and each
mounts and unmounts as you move around, so a Room owned by any one of them used to hang up
the call the moment that surface unmounted. `CallView`, `CallDock` and `CallAudio` are
lazy imports from `Workspace.tsx`, for the same reason `livekit-client` and
`@livekit/components-react` must never reach the main chunk: opening a channel that merely
shows a Meetup button should not cost everyone the media SDK before anybody has started or
joined a call.

It is also the only feature with an external dependency that can be absent — with no
`LIVEKIT_*` settings every endpoint answers `livekit_not_configured` in every environment,
and nothing else in the workspace notices, which is the "fail toward the workspace
staying up" rule holding. `docker compose up -d` runs a LiveKit in dev on 7880 with
LiveKit's own placeholder credentials. In production it is **opt-in**: the compose service
still carries `profiles: ["meetups"]` — that flag is the deploy switch, not the feature
name, and it did not change when meetups became one kind of call — so a deployment that
has not set `COMPOSE_PROFILES=meetups` never starts it. That is the same rule again,
learned the hard way on 2026-09-11 — two Blob stacks share one host, the second one's bind
of 7882/udp failed because the first already held it, and a port clash in the media server
stopped `docker compose up` before the app and worker ever started. An unconfigured
dependency must not be able to keep chat down. Signalling goes through Traefik like
anything else, but media is UDP and a reverse proxy only carries TCP, so
`LIVEKIT_UDP_PORT` (7882) is published straight onto the host and has to be open in the
firewall — miss it and a call connects, shows everyone present and carries no sound.
LiveKit advertises the port it was told to bind, which is why that one value appears three
times in the compose file and why a second instance on the same host needs its own.

**Voice messages** (`lib/recorder.ts`, `jobs/transcribe.py`, `lib/stt.py`, ADR 0035) are a
`kind = 'voice'` attachment whose words, once an OpenAI-compatible speech service
(`STT_*`) has them, become the message's **body** — the one column search, push previews,
summaries and an agent's input already read, so none of them learned anything new.
`announce` holds back the run a recording sent alone would start and the transcribe job
starts it once the words exist; with none coming, the DM's agent still runs and its input
names the recording (`plugins/agui._with_attachment_line`), while a follower is not woken.
Both production instances run with no speech service, so `transcriptionEnabled` in the
bootstrap is how the client knows not to promise words.

**Away emails** (`services/away_mail.py`, `jobs/away_mail.py`, ADR 0036) are the only mail
besides invitations and resets, and both production instances do send mail (through tetra
since 2026-10-09). The notify job holds a DM, a mention or a followed-thread reply in
`notification_mail` for whoever has no socket open; a minute cron mails what is still
unread once the person's window (`prefs.emailWhenAway`) has passed. "Unread" for a mention
inside an unfollowed thread is the channel's badge cleared since it arrived, because
reading such a thread records nothing. The unsubscribe token's key is derived for that
purpose alone — never sign a new kind of token with the raw `SESSION_SECRET` beside it.

**Reply by email** (`services/mail_replies.py`, `jobs/mail_replies.py`, `lib/imap.py`,
`lib/mail_reply_text.py`, ADR 0044) is on only with `IMAP_*` set. Then an away email is one
per conversation (five a window, the rest one digest) and its own `Message-ID` carries a
reply token — its own key derivation, one person, one channel, a thread or none, seven
days. The worker reads only headers for every new mail and never fetches, flags or answers
one without a token: on Hadley the mailbox is also a person's. `receive` re-checks
everything the app would (and two-step accounts get no token at all), stores files only
after access passes, and posts through `messages.send` + `announce` with the hashed inbound
`Message-ID` as `client_msg_id` and as the `mail_replies` ledger key, so a mailbox read
twice posts once. Nothing in `lib/imap.py` may change a mail it was not told to.

**Drafts follow their author** (`lib/drafts.ts`, `lib/draftSync.ts`, `routers/drafts.py`,
ADR 0037). The composer is drawn from the store's draft map, so a remote copy must never
replace text being typed: an entry this tab typed and the server has not confirmed is
`unsynced` and wins, and a tab ignores `draft.updated` carrying its own `device`. Only the
live send route clears a draft on the server — never `announce`, which scheduled sends also
run, and a scheduled send must not wipe a sentence typed since.

**Backups are the worker's** (`jobs/backup.py`, `docs/backup.md`): a nightly `pg_dump` of the
server's own major version (the image installs 16 and 17 from the PostgreSQL apt repo — Debian's
own client is too old to dump the server, and a newer client's dump does not restore into it:
17's `pg_restore` sends `SET transaction_timeout`, which 16 refuses) streamed into
`BACKUP_S3_BUCKET`, the outcome kept in Redis for the Health page,
`python -m blob_api.backups latest` to fetch one, and `scripts/restore-drill.sh` as the proof.
The password reaches `pg_dump` through `PGPASSWORD`, never argv.

**A link preview's picture is Blob's copy.** `jobs/unfurl.py` fetches the page's `og:image`
by the same pinned, redirect-checked path as the page, keeps a WebP beside the message, and
the client draws it from `/api/messages/{id}/preview-image`, which answers only to somebody
who may read the message. The page's own address for it is never stored or sent: a
browser fetching it there tells a third party who read the message. `img-src https:`
stays for apps' block images, not for previews.

**Client.** `features/` by domain, `lib/` for the plumbing: a zustand store keeping
messages per channel in ascending id order (UUIDv7 sorts chronologically, so a live
insert is a sorted-position insert and "unread?" is a string comparison — the same trick
the server uses), a typed `api.ts`, a localStorage outbox for offline replay, and a
hand-rolled `router.ts` because there are no nested layouts or loaders to justify more.
A running agent card replaces its run in `agentRuns` up to four times a second, so no
view selects that map whole: lists take ids from `lib/useRuns.ts` and each card
subscribes to its own run (`AgentRunCardById`). Five views redrew on every snapshot
before that.

**The three consoles.** `/settings` is you, `/admin` is this workspace and `/server` is
the machine, and they are the same page with different catalogues: `features/console/`
holds what they share — the shell, the nav, `registry.ts` (which is the nav *as data*, so
a new section is a row plus a component rather than four files that have to agree), the
data/action hooks every section uses and the kit every section is drawn with — shadcn's,
since phase 3 of ADR 0043. The shell is shadcn's Sidebar (`components/ui/sidebar.tsx`,
with the generated component's `sidebar_state` cookie and ⌘B stripped): the nav is a
column on the ground from 768px — Tailwind's `md`, where the chat's frame begins too —
and below that a Sheet that traps focus, closes on Escape and hands focus back,
and the page is `SidebarInset`. A page is cards from `features/console/Card.tsx`, whose
`CardRows`, `CardFields` and `CardTable` are the list, the settings and the table a card
holds, and a hint is tied to its control by `aria-describedby`. The page body is
converted markup (`data-slot="console-body"`). What is left in `data-legacy` islands is
other features' markup: what an agent remembers, its notes and its terminal
(`features/agentic/`) and the chat's own run card (`features/messages/AgentRunCard.tsx`)
inside the cards, and the setup panels — Janus's, the bridge's — between them.
`features/settings/`, `features/admin/` and `features/server/` are then only their own
section lists (the server console reuses the admin section components; it is a catalogue,
not a copy). Three things the registry decides that are easy to undo by accident. The
admin menu is three groups — Workspace, Apps & agents, Data & security — of real pages,
no "Soon" placeholders, grouped by what a page is about and never by who may open it: the
machine's pages (Health, Storage, Accounts, Single sign-on, App policy, Errors and logs)
used to sit in that list behind a "Server" badge, which made one list of twenty-four rows
out of two jobs, and since 2026-10-28 they are `/server`, offered in the account menu to
the instance admin alone. Every row carries an `access` level — `admin`, `owner` or
`instance` — that has to match the server's gate for that page (`require_admin`,
`require_owner`, `require_instance_admin`); the client knows the last from
`isInstanceAdmin` on the current user, and the nav badges a row only when its level is
above the console's own (`baseAccess`), so the server console badges nothing. A page that
mixes gates sits at the lower level and degrades: Health is any admin's and asks for the
server's log only when the viewer is the server's administrator. Old URLs survive:
`/admin/health` and the rest resolve to `/server/…`, and `/admin/huddles` and
`/admin/meetups` are the two tabs of `/admin/calls`.

**The design layer.** The client wears shadcn's preset b0 — Base UI, Lucide, Inter, radius
`0.625rem`, neutral — and is mid-move: ADR 0043 and
`docs/superpowers/specs/2026-10-29-shadcn-whole-app-design.md` carry the seven phases,
of which the first four are built: phase 1 changed how every screen looks and no
component; phase 2 rebuilt the shared primitives in `components/` — dialogs, menus,
popovers, toasts, notes, avatars, empty states, skeletons, icons — on shadcn, Base UI and
Lucide behind the same names and props, and moved the overlays off the first load (ADR
0043's addendum); phase 3 drew the three consoles with shadcn's Sidebar and a kit of its
parts (above); phase 4 put the chat shell on the same Sidebar, dropped the top bar's view
tabs at the user's word (2026-11-19, "Sidebar only" — the sidebar is the one navigation),
and made the shell's menus and ⌘K modules of their own (below).
`styles/index.css` is the one CSS entry, and its layer order is the design:
`@layer theme, base, legacy, components, utilities`. shadcn's variables are unlayered in
`styles/theme.css`; `styles/tokens.css` and `styles/app.css` (and `app/`) are Blob's own,
imported into `@layer legacy` — above Tailwind's preflight, below its utilities, so a
converted component carries utilities and no legacy rule needs an `!important`. The
legacy *colour* names (`--bg`, `--text`, `--surface`, `--hairline`, `--danger` …) are
`var()` bridges onto shadcn's variables until phase 7, which is how an unconverted screen
wears b0; they follow `--background` into dark by themselves, so the dark blocks name only
what shadcn has no word for (presence, unread, the backdrop, elevation). Tailwind runs
with `source(none)` and scans only the `@source` paths that have been converted — a
directory or a single file each, listed in `styles/index.css` and held to the allow-list in
`styles/tokenNames.test.ts`: add a path when its components are rewritten, never before
and never a directory that still holds legacy markup, or every class-like string in it
becomes a utility. A name Tailwind or shadcn also owns is theirs — Blob's colliding tokens
are `--blob-*` (`--blob-text-*`, `--blob-radius-xs..lg`, `--blob-ease-in|out`,
`--blob-font-mono`, the whole `--blob-accent*` family), `tokenNames.test.ts` fails on a
new collision or on a rule under `styles/app/` reading a shadcn variable, and preflight is
handed back to the legacy CSS by the `revert` block that opens `app/base.css` (skipped
inside `[data-slot]`, except in a legacy island, below). Dark is Blob's three states, not
shadcn's `.dark` class: `theme.css` writes the palette under both
`prefers-color-scheme` (unless `data-theme='light'`) and `[data-theme='dark']`, and
`@custom-variant dark` answers to the same two; nothing may key on `.dark`. Blob's own
structure tokens are elevation (`--elev-1..3`), radius (`--blob-radius-xs..lg` and
`--radius-full`, derived from shadcn's `--radius`), motion (`--dur-*`, `--ease-standard`,
`--blob-ease-*`, `--motion-*`), a stacking ladder (`--z-raised` … `--z-toast`) and the frame
(`--frame-*`, `--elev-frame`, `--ground-*`). Two light colours depart from b0, both for
AA: `--muted-foreground` is 0.54 where b0 has 0.556 (b0's own is 4.34:1 on its `--muted`),
and `--destructive` is `oklch(0.54 0.22 27.3)` where b0 has `0.577 0.245 27.325` (b0's is
4.13:1 on the 8% tint of itself that Blob's pills and badges sit on): `theme.test.ts`
measures both. A third departure is structural: `--sidebar-primary` and its foreground
follow `--primary`'s pair in both modes, where b0 has a literal in light and a blue in
dark, because the ground's brand reads them and a theme that sets only `--primary` must
keep its brand there.
Eight rules the file will not tell you on its own:

* **The themeable colour names are a contract with the server.** They are shadcn's colour
  names (`--background`, `--primary`, `--muted-foreground` …) plus Blob's extras,
  presence, unread and the sidebar's secondary text — 37, allowlisted by string in
  `services/themes.py` and grouped for the theme editor by name in its `TOKEN_GROUPS`, not
  by position, so adding one moves nothing.
  A stored theme is keyed by them, so renaming or dropping one needs a data migration
  (0078 rekeyed every stored theme and replaced the twelve presets, which a migration
  holds a frozen copy of — change a preset in a new one, as 0080 does, not in 0078; its
  `downgrade` puts the old names back best-effort, and rolling back an image past it means
  `alembic downgrade 0077` from the new one first, ADR 0043). A themed *value* is
  hex, `rgb()` or `oklch()`, literal numbers and ASCII only: the grammar refuses
  `color-mix()`, `var()` and `calc()`, though app.css may use them. Only colour is
  themeable; `--radius` and everything else in theme.css and tokens.css is structure and
  free. Browser chrome (`theme-color`, the manifest) follows `--background`, never
  `--primary`, and the client replays a palette from `blob.theme.v2`.
* **Elevation carries its own border.** Every `--elev-*` opens with a `0 0 0 1px` ring, so
  an elevated surface sets `box-shadow` and no `border`. Setting both is how four
  different popover treatments drifted apart before.
* **The work sits in a frame (Meadow `1a`, since 2026-10).** From 768px `.shell > .pane` —
  every view's root — and `.shell > .panel` — a thread, a file, a terminal — are one paper
  card, inset by `--frame-gap`, rounded `--frame-radius`, shadowed `--elev-frame`, on the
  ground the top bar and the channel list share (`--bg-sidebar`, shadcn's `--sidebar`,
  which in dark is *lighter* than the card — shadcn's arrangement, where Meadow's sat below
  the page so the card lifted). The consoles draw the same card with shadcn's Sidebar from
  the same 768px, Tailwind's `md`: `SidebarInset` as
  `<main class="admin-main">`, given the frame's gap, radius and shadow by utilities in
  `features/console/ConsoleShell.tsx`, and its own scroller, so its corners clip what
  scrolls in it. For `.pane` and `.panel` it is a rule about those selectors with nothing
  wrapped round them and no `overflow: hidden` — the header's menus and the message toolbar
  overhang the card — so a view root sets no margin, radius or background of its own, and
  anything that paints to the card's edge clips itself (the file panel does). Everything on
  the ground draws with the sidebar's own colours and never the page's
  (`styles/ground.test.ts` scans the files that draw there): hover and press are
  `--sidebar-foreground` at 6% and 10% (`--ground-hover|press`), secondary text is
  `--ground-muted` (`--sidebar-muted-foreground`, which a theme may set and is otherwise
  mixed from `--sidebar-foreground` at 60%), the row you are on is `--ground-selected` —
  `--sidebar-primary` at 13% — with `--sidebar-primary` text, and badges are
  `--sidebar-primary` with its foreground. Legacy CSS on the ground reads the `--*-on-ground` bridges. A ghost button
  on the ground still hovers with the page's wash — a known gap.
* **Dialogs, menus and popovers are Base UI's, and never on the first load.** They come
  from one lazy chunk: `components/overlays/index.ts` is its barrel, `lib/overlays.ts` the
  only module that imports it (dynamically, preloaded once the page is idle, but not on the
  unsubscribe or consent page), and a first-load component reaches an export through
  `lazyOverlay((m) => m.DialogImpl)`, mounted on open and dropped after the exit, so a chunk
  that failed to load is asked for again on the next opening — though an engine that caches
  the failed module may refuse it until a reload, and a chunk a deploy has replaced answers
  404 however often it is asked. For both, `lib/staleBuild.ts` answers Vite's
  `vite:preloadError` with a toast per page and a Reload button, and leaves the default
  alone so the import still fails into `lazyOverlay`. The same module asks, then and at
  every socket that opens (an update closes them all), whether the served page starts from
  files this one never loaded. Only a yes is called an update: the toast says "Blob was
  updated", "Reload to update" stays in the top bar, and the error boundary says it where a
  view's chunk is gone — and keeps "Something broke" for a crash (`isMissingChunk`). It
  never reloads for anybody. `scripts/bundle-budget.mjs`
  fails the build if Base UI's overlay code reaches a first-load chunk, so first-load code
  never imports `ui/dialog`, `ui/alert-dialog`, `ui/dropdown-menu` or `ui/popover`. The
  dialog's shell paints and scrolls nothing: the first element of its body is the panel
  (`.dialog`, the lightbox's or the palette's), and one without it is text over the page
  (`components/dialogPanels.test.ts`). The
  menus and popovers are shadcn's, with Base UI's own trigger, items, keys, dismissal and
  focus return: the shell's four menus since phase 4, and since phase 5 a message's More
  actions (Remind me… is a submenu), the schedule clock, the person card and both emoji
  pickers. The popovers are dialog-kind (`aria-haspopup="dialog"`), because a select, a
  time field, a grid and a person's card are not menu items under ARIA. The pinned list is
  still a panel of Blob's own, on `useEscape`.

  A popup that a press or a keystroke opens is a module of its own, preloaded beside the
  overlay chunk (`preloadAlso`) and never `lazy()`, which suspends a first render however
  settled its import is and throws a failed one to the error boundary. A menu or popover
  owns its trigger through `components/lazyTrigger.tsx` (`lazyDropdown` is its menu form),
  which loads it through `lib/lazyModule.ts`, as ⌘K's loader
  (`features/palette/lazyPalette.ts`) does: until the module lands the caller's own button
  stands in, and a press on it opens the popup as the module arrives. A message row's
  popups mount on the first press (`mount: 'press'`), since the list is virtualised and a
  row nobody presses should not carry Base UI roots through every scroll. They are
  portalled out of the row, so `:hover` and `:focus-within` no longer hold its toolbar up
  while one opened from it is open:
  `.message-actions:has([data-popup-open], [data-popup-held])` does — More actions and Add
  reaction mark their trigger `data-popup-held` until their exit has played, since focus
  comes home only then — and the person card, whose trigger is the author's name outside
  the toolbar, does not. A dialog opened from a message's menu gives focus back to the row
  (`returnFocus`), because More actions is hidden by then. Each popup
  takes its layer on the Escape stack as it opens — a drawn menu or popover, with every
  submenu its items opened, through `lib/useMenuEscapeLayer.ts`; a press or the palette
  still waiting on its module through `useEscape`. A module that failed to load is asked
  for again on the next press, which Chromium and Firefox fetch and WebKit does not: it
  keeps the failure until a reload, which `lib/staleBuild.ts`'s notice asks for once — so a
  failure's own toast asks for a reload ("Couldn’t open ⟨name⟩. Reload the page to try
  again."), not another press.
* **Overlays enter and leave — dialogs, menus, popovers, toasts, the thread panel, the
  conversation notices, the typing line and inline notes.** Base UI's own play their exit
  on `data-ending-style` and report its end (`onOpenChangeComplete`); a popup's module stays
  drawn once it has been, so nothing has to hold it for its exit. Everything else is held
  through a 150 ms exit by `lib/usePresence.ts` (`{present, state}`; `animationend` on the
  node itself, or the exported `FALLBACK_MS`), with `data-state="closed"` and `inert` on the
  leaving node (a toast instead loses its ×, because `inert` would take its words out of
  the live region) — the thread panel through `ThreadPanelSlot`, which also keeps the
  shell's third column until the panel is gone, and only inside a conversation. A notice
  belongs to the channel it was for: the catch-up strip, the unread jump bar and the typing
  line are keyed by conversation so a switch never fades out the previous channel's. A
  dialog leaves through `DialogPresence` (`components/Dialog.tsx`), which renders nothing
  until it opens, so its autofocus and (CatchUpPanel) request fire exactly when
  `{open && <X/>}` fired them. It mounts Base UI's shell *above* the component that
  renders `<Dialog>`, because Base UI draws a portal's contents a render or two late and
  the forms here focus their first field in a mount effect; the contents tell the shell
  what they are through `lib/dialogHost.ts`. As the exit begins the popup is `inert`, the
  backdrop lets clicks through and focus is back on the opener — if it was still in the
  dialog or on `<body>`; the shell goes when Base UI reports the exit's end, or after
  `FALLBACK_MS`. Reopened mid-exit, it mounts a fresh dialog. A plain `{open && <Dialog/>}`
  makes its own shell, has no exit, and draws its body a render late, so a mount effect
  there finds nothing to focus and Base UI focuses the first tabbable a frame later — the
  command palette's case. The lightbox and the palette are mounted that way, and the
  palette has no entrance either; the console's confirmations and its install dialog leave
  like every other dialog. Escape: `useEscape`'s stack still answers for Blob's own layers,
  stopping and default-preventing the key; a dialog holds the top with a layer that closes
  nothing (`useEscapeLayer`), so Base UI's listener closes it and nothing opened before it
  hears that key, and its popup stops every Escape from inside it — Safari's
  composition-ending one too, which arrives saying `isComposing: false` and which Base UI
  ignores. That layer is first-load code, taken by `DialogPresence` as the dialog opens:
  until the chunk has drawn the shell it answers an Escape itself, so the shell's listener
  never hears it, and the dialog closes as soon as the chunk lands. It answers too for an
  Escape from outside the dialog — focus on the body, or on a toast — because Base UI's
  listener is on `document` in every dialog, and only the top popup stopping the key keeps
  the rest from hearing it: "Confirm it’s you" over New channel closed both. "Inside" is
  the dialog's portal node, not its popup: a menu or popover opened in a dialog is
  portalled beside the popup, and its Escape is its own before it is the dialog's.
* **Motion in the message list is keyed to arriving, never to mounting.** The list is
  virtualised, so a row mounts on every scroll and every channel switch, and anything
  that animates on mount replays on all of them. A message's entrance plays only while
  `freshMessages` in the store marks it — somebody else's landing live in the
  conversation on screen, or yours when you send it — and the row settles the mark on its
  own `animationend`; every mark also expires after `FALLBACK_MS`. What turns up on a row
  later — a link preview, a file, a reaction chip, a changed count (`components/Count.tsx`)
  — is compared with what the row was first drawn with. The same idea keeps views still:
  an empty state arrives only on the view the app opened onto, before anything on it is
  pressed or typed (`lib/firstView.ts`), since every empty state after that was switched
  to — another view, or a tab or filter inside one — and a switch stays instant.
* **Legacy markup inside a shadcn part is an island.** The preflight repair skips
  everything under a `[data-slot]`, so a caller's form in a dialog, the emoji picker's
  grid in its popover or an empty state's action would lose the margins, button chrome and
  inline icons it was written against. Wrap legacy markup that a converted component draws
  in `data-legacy` (on a `contents` span where it must cost no box), and the repair reaches
  it again up to the next `[data-slot]` inside it; wrap nothing already converted. An
  island inside a component inside an island is not reached. `styles/legacyIsland.test.ts`
  holds every repair rule in `app/base.css` to both clauses.
* **`lib/cn-tables.ts` is generated, and committed.** `cn`'s Vite plugin compiles merge
  tables for the class groups the sources use and rewrites the file whenever a fresh scan
  differs — as every build, dev server and vitest run starts — so the app and the tests
  never see a stale copy, but the type checker reads the committed one. Commit it after any
  build that changed it: CI's `check` job builds and fails on a difference, and left stale
  it lands in the next person's unrelated diff. Never edit it by hand (eslint skips it).

Reduced motion is a token policy, not a blanket clamp: distances and scale go to zero and
fades keep their duration. Anything sized for a pointer gets a 44px minimum under
`@media (pointer: coarse)` — `pointer-coarse:min-h-11` on a converted component. The
policy is the block in `app/base.css` (which also zeroes tw-animate's travel for Base UI's
overlays), and the general 44px rule is in `app/narrow-viewports.css`.

### Non-negotiable principles
- **Open source, and agent-native.** Blob is an open-source AI agentic work-team
  communication platform. Every feature ships in this repo under one licence, with nothing
  held back behind a plan check or an enterprise tier — the deployment a team runs is the
  whole product. Agents join a workspace as real members with real permissions, and their
  output lands in the conversation rather than in a panel bolted beside it.
- **The work, not only the talk.** Blob organises a team as well as carrying what it
  says: a thread that reaches a decision leaves a decision behind, and an action agreed in
  a channel becomes a task with a human owner without anybody retyping it elsewhere. This
  is what makes work channels, tasks, decisions, summaries and scheduled runs core rather
  than scope creep. It does not license a project-management product — everything it
  covers lives in a channel, under that channel's membership and permissions.
- **As familiar as Slack.** Someone who uses Slack should not have to learn Blob: the same
  layout, the same words for things — channels, threads, DMs, reactions, ⌘K — and the same
  keyboard reflexes. Where a cleverer interaction competes with the one Slack users already
  have in their fingers, ship Slack's. The only exceptions are the other principles on this
  list, and each one is a deliberate departure rather than a difference for its own sake.
- **The client is the contract.** The React app is the acceptance test for the server. If
  an unmodified client breaks, the server is wrong — this is what carried the TypeScript →
  Python rewrite without a single frontend change.
- **Persist, then broadcast.** No event is ever emitted from inside a transaction. A
  client must never be told about a row that has not committed.
- **Hand-tuned SQL stays SQL.** Not just the chat queries — all of it. `db/models.py`
  exists to define the schema and drive Alembic; it is not a query layer. Every read and
  write in the backend is `text()` with bound parameters, and chat history is
  keyset-paginated, never `OFFSET`. A grep for `session.add(` or `select(` under
  `services/` and `routers/` returns nothing, and a hit is new drift —
  the old `services/meetups.py` was the one exception until 2026-09-12, when it went onto
  `text()` like the rest, and `services/calls.py` inherited that when it replaced it.
- **Ids are UUIDv7.** Chronological sort order is load-bearing: unread state is a string
  comparison, not a count or a timestamp join. This is the one schema decision that
  cannot be retrofitted cheaply.
- **Every write is idempotent on a client-supplied id.** That is what makes optimistic UI
  and offline retry safe rather than duplicating messages.
- **Privacy is a feature, not a gap.** No read receipts. No presence or typing events for
  apps. Private channels answer 404, not 403, because their existence is private.
- **Fail toward the workspace staying up.** A dead mail server, a broken plugin, a slow
  app or a failed unfurl degrades that one thing and nothing else.
- **Find out what the current answer is before building the old one.** Before a feature is
  designed, or a dependency or platform API chosen, look up the present state of the art
  and say what you found; propose the current approach first and give a reason if you
  recommend an older one. Ready is part of the rule — client code means Chrome, Firefox
  and Safari today, which is why the design layer still refuses scroll-driven animations
  (Firefox has them in Nightly only, as of 2026-10). Anchor positioning reached all three
  engines with Firefox 147 in January 2026 but is not Baseline yet, so it may be an
  enhancement with a fallback and not something a layout depends on. "I checked and the
  established option is still right" answers this; "I did not check" does not.

### Architecture rules (machine-enforced — `torsor guard` flags violations)
- forbid_pattern: `(?m)^(?!\s*#).*\bOFFSET\s+:` in `apps/api/src/blob_api/services/*.py` — Chat queries use keyset pagination, never OFFSET — see ADR 0003. (per ADR 0003: SQLAlchemy for schema, verbatim SQL for the hot paths)
- forbid_pattern: `(?m)^(?!\s*#).*\btext\(` in `apps/api/src/blob_api/routers/*.py` — Routers shape and authorize; SQL belongs in a service — see ADR 0003. (per ADR 0003: SQLAlchemy for schema, verbatim SQL for the hot paths)
- forbid_pattern: `(?m)^(?!\s*#).*\bsession\.add\(` and `(?m)^(?!\s*#).*\bselect\(` in `services/*.py` and `routers/*.py` — db/models.py defines the schema; it is not a query layer, and reads are text() with bound parameters — see ADR 0003. (These were prose until 2026-09-14: CLAUDE.md described them as a grep somebody had to remember to run.)
- forbid_layer_import: `blob_api\.routers(\.|$)` in `apps/api/src/blob_api/realtime/*.py` — realtime/ must not import routers/ — the socket tier moves out as a unit. ADR 0004. (per ADR 0004: Persist, then broadcast — structurally)
- forbid_layer_import: `blob_api\.routers(\.|$)` in `apps/api/src/blob_api/plugins/*.py` — plugins/ must not import routers/ — routers depend on the plugin layer, not the reverse. ADR 0005. (per ADR 0005: A plugin's bot is a real user row)

`torsor verify` reports failures that are the workspace layout rather than findings, and
they are traps — but only one of them still reproduces:

* **deps** was described here as failing on any `.py` change, because it resolves its
  manifest from `--root` and the Python one is a level down at `apps/api/pyproject.toml`.
  On 2026-09-01 a plain `torsor verify` from the repo root reported `deps: PASS` after a
  branch that changed some sixty Python files. So do not use this note to wave a deps
  failure away: check it. If it fails again, the manifest path is the first thing to look
  at, not the last.
* **staleness** reports ~27 `stale_path`s claiming files like `services/channels.py`,
  `lib/navigation.ts` and `tests/helpers.py` "no longer exist". Every one of them does.
  The notes write paths in the shorthand this file uses, and the checker resolves them
  from the repo root while the code lives under `apps/api/src/blob_api/` and
  `apps/web/src/`. **Do not "fix" these by deleting the references** — that deletes the
  architectural memory the notes exist to hold. (The single `dangling_link` is a
  generated map file where a `Mapping[str, Any]` annotation parsed as a wiki link.)

The gate CI enforces is `torsor guard --strict --severity error`, which is unaffected by
either.
