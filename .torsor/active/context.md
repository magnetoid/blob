---
type: active-context
status: active
tags: [active]
---

# Active Context

## Current focus

**The entrances, systematically.** A sweep for client methods and server routes with no
control found five more of what pins and custom emoji had already been twice: password
recovery (the server emailed a link to a path the router did not parse), star and mute,
leave, rename and set-topic, the member list, and the Threads view. All are built now,
and **Later** — the one Slack habit with no server either — was built end to end. The
lesson is in the traps list below: this codebase's characteristic bug is a feature that
is complete apart from the way in, and it is invisible from the server side.

Milestone 16 (external apps) shipped and now has a working admin Apps console. The
agentic workspace slice is also in place: thread summaries, human/agent tasks, durable
offline outbox replay, and multilingual message translation are all implemented.

**Milestone 17 (blocks) has shipped** — seven types, `BlockRenderer.tsx`, and
`/api/interactions` checking the `actionId` against the *stored* blocks. This paragraph
said it was still the next seam for long enough that a `/init` pass read it back as fact
and had to check the code to find out otherwise; see the note under "Open questions"
about the unbuilt image, which failed the same way. The roadmap in `progress.md` had it
under Done the whole time.

**Milestone 19 has shipped, both halves.** `POST /api/commands` with six built-ins and a
composer that autocompletes them, and apps may now declare `commands` in their manifest:
a unique index holds the name, dispatch is one signed request with a 3-second budget, and
an app that needs longer answers later through a signed `responseUrl`.

**Multi-workspace shipped.** One server can hold several workspaces; a person is several
user rows, one per workspace, and the switcher hangs off the workspace name in the corner.
`instance_admins` is the real instance-level role that `owner` had been standing in for.
Two bugs that one workspace had kept unreachable came out with it — see the first two
traps below.

**The consoles were split by whose job they are.** `/workspace` runs one workspace —
members, invitations, channels, apps and agents, webhooks, general, appearance. `/admin`
runs the server — accounts, workspaces, health, audit, feedback. Five sections moved out
of `/admin`, which had meant inviting a colleague started in a console named after the
machine. Every old URL redirects, detail ids included. The instance pages only pay off
once a server holds more than one workspace, and today it holds exactly one — see
`progress.md` under Next for what multi-workspace actually needs.

Before those, a smaller gap closed:
**emoji**. The server had shipped `custom_emoji` since the beginning and sent it on every
bootstrap; the client dropped the field on the floor, had no picker, and offered three
hardcoded reactions. There is now `lib/emoji.ts` (a curated set, no new dependency), an
`EmojiPicker` used by both the composer and the reaction toolbar, and `:name:` rendering
in message bodies. A custom emoji beats a built-in one on a name collision, and a body
supplies only a *name* — never a URL — so a message cannot aim an `<img>` anywhere.

## Recent changes

- **AG-UI** — an app may declare `aguiUrl` and answer a mention with no webhook handler
  and no bot token. Blob is the client and the agent is the server, because that is the
  direction every agent framework already ships; see ADR 0011, which also records why an
  answer is buffered and written once rather than streamed into an edit.
- **Milestone 16** — external apps end to end: manifest and scope catalogue,
  SSRF-guarded registration, bots as real users, scoped `/api/v1/` callback API,
  HMAC-signed delivery through a transactional outbox with leased draining.
- **Deployment** — one image serving client and API on one origin,
  `docker-compose.prod.yml` for Coolify, migrations on boot under an advisory lock.
- **Milestones 14–15** — theme system: four presets, admin editor with live preview,
  no-flash boot script.
- **Milestones 11–13** — superadmin console: people, invitations, channels, audit log,
  settings, health, webhooks.
- **Milestones 1–10** — the TypeScript server was rewritten in Python and deleted. The
  React client ran against the new backend unmodified.

## Open questions

- ~~The Docker image build has never been run.~~ **Settled.** CI's `image` job builds it,
  boots `docker-compose.prod.yml` with `--wait`, checks `/healthz` and `/readyz`, and
  asserts the schema reached head — so the entrypoint's advisory-locked migration runs
  against a real Postgres on every push. Left here rather than deleted because the stale
  version of this note outlived the work and later got read back as fact: a full audit
  named the unbuilt image its largest deployment risk, on the strength of a line that had
  been untrue for weeks. A note that says a thing is unverified is itself a claim that
  expires.
- **The plugin console frontend now exists.** Administration → Apps covers install,
  approval, enable/disable, token and secret rotation, uninstall, and delivery-log
  inspection.
- **`fastembed` is not installed**, so torsor recall falls back to hashing embeddings.

## Traps this codebase has already sprung

Worth knowing before changing the equivalent code:

- **This codebase's characteristic bug is a feature complete apart from its entrance,
  and the server cannot see it.** It has happened five times now: custom emoji (table,
  bootstrap field and picker, no way to add one), pins (route and typed client method,
  no viewer), password recovery (tokens minted, hashed, rate-limited and *emailed* to
  `/reset/<token>` — a path `parseRoute` did not match, so the link opened the app and
  did nothing), star and mute (`notify_level` honoured by `notify.decide`, `is_starred`
  *sorted on* by the sidebar, nothing writing either), and the Threads view (whose
  service docstring reads "the sidebar's Threads view"). Every one had green tests: the
  server was right in all five. The cheap check is a scan for exported client methods
  with no call site — `api.channels.setMembership`, `addMembers`, `archive`, `leave`,
  `update`, `api.messages.threads`, `auth.forgotPassword` and `resetPassword` were all
  dead at once. Do it after any milestone that lands a batch of routes.
- **The workspace boundary is only ever safe when it is *inside the statement*.** Four
  bugs of one shape have now been found here, and each was invisible with one workspace
  and silent with several. `assert_channel_access` found a channel by id alone.
  `hub.to_all` sent to every connection on the process behind a docstring that said
  "workspace-wide". `services/channels.add_members` was `INSERT ... SELECT
  unnest(:user_ids)` with two independent foreign keys and no composite constraint, so a
  `users` row from another workspace satisfied the FK and could be planted in a private
  channel. `/api/admin/health` counted every message on the server for any *workspace*
  admin. The rule that would have prevented all four: derive the boundary from a row the
  statement already touches — join `users` to `channels` on `workspace_id` — rather than
  taking it as a parameter, which is something a call site can forget. `POST /api/dms`
  had the check `add_members` was missing, in the same file, the whole time.
- **A fix to one branch of a dispatcher is not a fix.** Both the `to_all` and the
  `assert_channel_access` repairs were correct and neither was generalised: the workspace
  filter went onto one branch of `_deliver_local` and stopped, so `_by_channel` and
  `_by_presence_sub` delivery still consulted no workspace at all. When fixing a boundary
  bug, check every sibling path that reaches the same registry.
- **Any list of ids arriving from a client is a query, not a value.** `presence.sub`
  took `userIds` off the wire, cast each to `str`, truncated at 500 and watched them —
  live attendance telemetry on named people in other workspaces. Ids are not secret here:
  they ride in message payloads and outlive being removed from a workspace, so "you would
  have to know the id" is never the defence. Resolve such a list through SQL carrying the
  caller's workspace, and drop what does not survive **silently** — refusing a specific id
  confirms it names somebody.
- **A diagnostics sink must not share a connection pool with anything that matters.**
  `lib/logbuf`'s handler first used `lib.redis.redis`. A logging handler is called from
  anywhere — including from code running on an event loop that is about to close — and a
  redis-py connection belongs to the loop that opened it, so a write scheduled from the
  wrong place leaves a dead connection in the pool. That pool is presence, rate limiting
  and the pub/sub bridge, so the thing that exists to *report* failures was able to cause
  them. It surfaced as `RuntimeError: Event loop is closed` inside `conftest._clean_state`
  two test files later, which is about how much a production instance of this would have
  resembled its cause. Own client, discarded and rebuilt on any error; a test asserts it
  is not the shared one. The same reasoning applies to anything else added on the side of
  the request path.
- **A logging handler that stores records over the network can eat itself.** Storing a
  record can fail; the failure logs; that record is stored; it fails. `logbuf` drops
  records from `redis.*` and its own logger, and its writer never logs at all — not even
  about being unable to write. There is also a hard in-flight cap, because the failure
  mode is unbounded task fan-out and a clever guard is the wrong kind of defence there.
- **A URL the server builds and the client parses is a contract with no type.**
  `routers/auth.py` composes `f"{PUBLIC_URL}/reset/{token}"` and `features/auth/tokens.ts`
  matches `/^\/reset\/(.+)$/`. Nothing connects them, so a change to either fails no test
  anywhere and breaks every reset email already in an inbox. Both sides now assert the
  shape — `test_password_reset.py` and `AuthScreen.test.tsx` — which is the same argument
  `test_protocol_parity.py` makes about event names.
- **`store.openChannel` deliberately does not navigate, so every user-initiated open
  must.** It is also what the shell calls on arrival to pick a channel to start on, and
  navigating there would discard a deep link to `/search`. The sidebar and the search
  results both omitted it, so clicking a channel from another view loaded it behind a
  screen that stayed put and the click appeared to do nothing. `lib/navigation.ts`
  ::`showChannel` is the one that navigates; use it for anything a person clicked.
- **A menu that owns a dialog cannot dismiss on every click.** `ChannelMenu` renders its
  confirm dialogs beside itself, so the workspace menu's "any click closes" contract
  would unmount the menu, and the dialog with it, on the click that asked for one. Use
  PinnedPanel's contract — clicks outside only, by `ref.contains` — and suspend it while
  a dialog is up, since every click in the dialog is "outside" by that test.

- **Anything that finds a row by id must also check the workspace.**
  `assert_channel_access` looked a channel up by id alone and let `is_public` grant the
  read, so once a server held two workspaces any account could read another workspace's
  public channels by id. The fix joins `users` on `workspace_id` *inside* the query
  rather than taking it as a parameter, because a parameter is something a call site can
  forget. Signup had the mirror of it: it read `workspaces ORDER BY created_at LIMIT 1`
  and joined people to the oldest workspace whatever their invitation said, even though
  the invite row had carried `workspace_id` all along. Both were unreachable while there
  was one workspace, which is exactly why neither was noticed.
- **One email is one person, with one password, across every workspace.** Under Slack's
  model a person is several `users` rows. A reset must write to all of them, a new
  workspace must copy the hash rather than prompt, and `login` must ORDER BY or the
  planner decides which workspace someone lands in. See `services/workspaces`.
- FastAPI returns **422** for validation; this client expects **400 `invalid_input`**.
- Python's `isoformat()` emits microseconds and `+00:00`; the client expects milliseconds
  and `Z`.
- `Request(scope)` asserts an http scope and 500s on a WebSocket upgrade — use
  `HTTPConnection`.
- Raw `text()` queries return `uuid.UUID` unless the asyncpg codec is registered.
- `users_display_name_uniq` is **partial** (`WHERE deactivated_at IS NULL`), so
  reactivating or naming a bot after an existing person needs a clash check first.
- Alembic's `fileConfig` sets the root logger to WARNING as a side effect and, without
  `disable_existing_loggers=False`, silences every logger configured before it.
- Coolify's **Docker Compose Location can silently revert to `/docker-compose.yml`**, the
  dev datastore stack, which has no `app` service — so the site 503s with every container
  gone and no obvious cause. Check that setting first when production is down; the value
  it needs is `/docker-compose.prod.yml`. Attaching a domain is a two-deploy dance for the
  same reason the README gives: Coolify refuses `docker_compose_domains` until it has
  parsed the compose file from git, and it only writes the proxy labels when it recreates
  the container.
- `torsor deps` reports every Python import as unknown here, `fastapi` and `sqlalchemy`
  included. It resolves its manifest from `--root`, and the repo root is a pnpm workspace:
  the Python manifest is at `apps/api/pyproject.toml`, one level down. So `torsor verify`
  fails its deps stage whenever a `.py` file changes, and passes when none has. The gate
  CI enforces is `torsor guard --strict --severity error`, which is unaffected — read a
  deps failure here as the layout, not as a hallucinated dependency.
- **`COOLIFY_URL` is Coolify's, not yours.** Coolify injects it into every container it
  runs, set to that container's *own* address, so a setting by that name can never hold
  the runner's API endpoint on the platform this feature exists to drive. The runner's
  base URL is `COOLIFY_API_URL` for exactly that reason, and a test asserts the old name
  is not read.
- **Do not connect this app to the runner's Docker network.** Coolify's own database is
  aliased `postgres` on the `coolify` network, and so is this stack's. Joining it makes
  `postgres` resolve to two addresses; DNS alternates, and roughly half of all connection
  attempts fail with `password authentication failed for user "blob"` — which reads like
  a credentials problem and is not one. Production went down this way. Reach the runner
  through `host.docker.internal` (mapped to `host-gateway` in the compose file) instead.
- **`host.docker.internal` is a host address, so it lands in the INPUT chain.** On the
  production host that chain has policy DROP, and 8000 is not in its allow-list, so the
  runner's API times out from inside the container while answering fine from the host.
  Nothing logs a refusal — the call just hangs until the deploy timeout. The rule that
  permits it is owned by `blob-coolify-api-fw.service` on the host, which derives the
  bridge and subnet from the Coolify resource UUID and re-adds the rule after boot.
- **Never run `plesk ext firewall --apply` on a host that also runs Docker.** Plesk
  regenerates its rules with `iptables -F FORWARD` and `iptables -t nat -F`, which flushes
  Docker's DNAT, MASQUERADE and DOCKER-USER rules and drops networking for *every*
  container on the machine until dockerd is restarted. Adding a firewall rule through the
  supported tool is far more destructive than adding one by hand; a single additive
  `-I INPUT` touches nothing else. This is also why the rule needs a systemd unit: the
  Plesk unit rebuilds INPUT from its own database at every boot.
- **AG-UI's wire type values are SCREAMING_SNAKE, not the PascalCase in its docs.** The
  published reference heads each section `TextMessageStart`, because that is the
  TypeScript *interface* name; the discriminator on the wire is `TEXT_MESSAGE_START`.
  Field names are camelCase in every SDK including the Python one, which declares
  `message_id` and serialises `messageId`. Matching the docs' headings parses nothing at
  all and fails silently — a test pins it. `state`, `tools` and `forwardedProps` are also
  *required* keys in `RunAgentInput`, so omitting them is a 422 from any FastAPI-hosted
  agent, which reads like the agent being down.
- **A `srcdoc` frame inherits the policy of the page that frames it.** So does a `blob:`
  or `data:` frame. Under the app's `script-src 'self'`, every inline script in a page
  drawn with `srcdoc` is refused — in production, where the API sends the policy, and not
  in `pnpm dev`, where Vite serves `index.html` with none. A `sandbox` attribute and a
  `<meta>` policy only ever tighten it. A page that has to run is served from its own URL
  under a header policy (`routers/files.page`: `sandbox allow-scripts`, no network,
  `frame-ancestors 'self'`). Check anything framed in the built client, not the dev
  server. The work channel's HTML artifact still uses `srcdoc` and has this bug (ADR 0020).
- **Coolify's lifecycle verbs are POST; its read verbs are GET.** `stop`, `start` and
  `restart` answer a GET with `405 {"message":"This endpoint has changed to a POST
  request."}`, while `GET /applications/{uuid}` and `.../logs` are correct as GETs. The
  asymmetry is not guessable and is pinned by `tests/test_agent_runner_api.py`.
- **Policy that its subject can edit is not policy.** `workspace_settings` is a JSONB
  blob a *workspace admin* writes through `PATCH /api/admin/settings`. Anything limiting
  what a workspace may do belongs in `workspace_policies`, which only instance admins can
  reach. Putting a limit in the first table means the person it limits can lift it.
- **An allowlist by slug controls nothing.** A manifest's `slug` is chosen by whoever
  registers the app and is only format-checked, so "only these app names may be
  installed" is bypassed by picking a name on the list. Identity that cannot be spoofed
  is a repository URL; everything else is a capability question, not an identity one.
- **Two switches gate hosting and private endpoints, and a test that sets one is testing
  the wrong refusal.** The environment flag is the ceiling and the workspace's policy row
  is the floor. `tests/helpers.py::allow_policy` opens the row; without it a test that
  monkeypatches `AGENT_RUNNER` or `AGENT_ALLOW_PRIVATE_ENDPOINTS` now gets a
  `policy_forbidden` it did not mean to assert.
- **Subscribe before you publish, on any Redis request/response pair.** An agent can
  answer a socket run in single-digit milliseconds. Publish the request first and its
  opening events are broadcast to a channel nobody has subscribed to yet — the run then
  hangs until its deadline and is reported as a timeout, having actually succeeded. The
  ordering in `gateway.stream_events` is the fix and the reason it is not three lines.
- **Redis pub/sub is fan-out, so "the holder" can be two processes.** An agent
  reconnecting to a second app process while the first still believes it holds the socket
  means a run published once is delivered twice, answered twice, and posted twice. Claim
  the run id with `SET NX` before acting on it — the same claim `jobs/agui.py` takes on a
  message before answering it.
- **Never iterate a task set while cancelling it if a done-callback discards from it.**
  `AgentConnection` kept its background tasks in a set and had each one discard itself on
  completion; `__aexit__` looped over that live set cancelling, which mutated it mid-loop,
  and the `gather` that followed awaited only what survived. The tasks outlived the
  connection. On the test suite's shared event loop they ran on into the *next* test and
  interleaved with its `TRUNCATE`, so the symptom was foreign-key violations during
  fixture setup in files that have nothing to do with sockets — and it moved between runs.
  Snapshot the set before cancelling, and gather the snapshot.
- **A patch helper that reads the real class at call time cannot be applied twice.**
  `tests/test_agui.py::route_agent_to` captures `real = httpx.AsyncClient` when it runs,
  and `jobs.agui.httpx` is the *same module object* every caller patches. Call it a second
  time and the second fake wraps the first, so the first transport answers both requests —
  a test that asks the agent twice silently gets the first reply for both, and passes.
  Patch once through a mutable slot and swap the slot per call, as `test_agent_runs.py`
  does. Any "patch the module attribute" helper has this shape; the tell is a helper that
  is safe once and wrong twice, which no single-call test can reveal.
- **`/read` is a ratchet on purpose, so rewinding needs its own verb.** The cursor moves
  with `GREATEST(...)`, which means posting an *earlier* message id to it is accepted and
  does nothing — silently. Mark-as-unread is therefore `POST /channels/{id}/unread`
  rather than a smaller value through the same route. The client half is the real problem:
  auto-read is aggressive by design (`openChannel` reads on arrival, and every
  `message.new` in the channel you are looking at reads again), so `suppressReadFor` has
  to hold until you next open a channel, or one arriving message undoes what you asked for
  and nothing says so.
- **Patch a name your module owns, never one it borrows.** The generalisation of the
  `route_agent_to` trap above, and it bites harder. `lib/llm.py` does `import httpx`, and
  so does `tests/helpers.py` — it is one module object, so a fixture that patches
  `llm.httpx.AsyncClient` to inject a fake model transport also replaces the class the
  *test suite's own client* is built from. Every request to the app under test then goes
  to the model's mock. Six tests failed in ways that read as bugs in the feature, and
  nothing pointed at the fixture. Fixture order is what decides whether it happens at all:
  `model` before `client` in the signature means the client is constructed after the
  patch. The fix is a named seam the module owns — `llm.open_client()` — which a test can
  replace with no reach outside the module. Any `monkeypatch.setattr(mod.somelib, ...)`
  has this shape.
- **`LLM_*` is read by the app, not the worker.** A model key set on the API service and
  not on the worker used to produce the worst version of the built-in agent — the worker
  answered mentions and the app only seeded. That agent is retired, and with it the
  worker's only use of the key: Catch-up and thread summaries both run at request time in
  the app (`routers/agentic.py`, `routers/bot_api.py`, `services/catchup.py`); nothing
  under `jobs/` calls `lib/llm.py`. Both services in `docker-compose.prod.yml` still carry
  `LLM_*` so the two processes see one environment and a future worker-side caller does
  not silently lack it — but a key on the app alone is what works today.
- **Killing `pnpm check` mid-run orphans the parallel pytest workers.** `uv run pytest -q
  -n 4` forks onto `blob_test_gw0`..`gw3`; interrupt the run and the workers do not exit
  with it, so they sit on those databases holding locks. The next `pytest` run then fails
  almost every test at setup — the same "wall of errors with no assertion in it" the
  two-heads trap describes, and just as easy to mistake for a real regression. `pgrep -fl
  pytest` first, `pkill -f "pytest -q -n"`, then re-run (seen 2026-09-16).
- **Coolify's env API creates duplicate keys, and which one reaches the container is a
  coin flip.** `POST /api/v1/applications/{uuid}/envs` does not upsert — it appends, and
  so does a `PATCH` that does not match. Every key on the janus-agui app had two entries;
  two of them disagreed, and the running container had `OPENROUTER_API_KEY` **empty**
  despite a 73-character value being configured, while `ANTHROPIC_API_KEY` happened to get
  the non-empty twin. Nothing reports this: the app boots, and the agent is simply unable
  to reach a provider it appears to be configured for. Anything Blob builds on top of this
  API must read the list, delete every row for the key by `uuid`, then `POST` once — and
  a later, cleaner probe corrected the first one, so measure before trusting either of
  these paragraphs on a new Coolify version. What actually holds on 4.3.11: **every
  variable has a hidden `is_preview` twin**, so the raw list shows each key twice even on
  a healthy app — reading it without filtering flags every agent as broken, and the first
  probe misread exactly this. One `POST` creates the prod row *and* the preview twin.
  `POST` for a key that exists anywhere is refused with "use PATCH" — so deleting only
  the prod row leaves a preview row that blocks the rewrite. `PATCH /envs` updates prod
  in place *when there is one prod row*; rows written by older Coolify versions exist
  genuinely duplicated within prod (the disagreeing API-key twins were real), and PATCH
  touches one of such a pair. Delete-every-row-then-POST is the one write that lands in
  the same state from any starting shape. `plugins/runner.py:set_env`, and `env()` must
  filter `is_preview` or the console cries wolf on every key.
- **A `docker compose` network declared `external` is not necessarily joined.** The janus
  stack declares `agents: {external: true, name: blob-agents}` and its container is on its
  own Coolify network only — the compose change shipped but nothing redeployed it. So
  `blob-agents` held Blob's app and worker and no agent at all, and the container-to-
  container path everyone assumed was available did not exist. Check
  `docker network inspect blob-agents` rather than the compose file.
- **Blob's SSH key for the agent shell is confined by a forced command, not by trust.**
  `authorized_keys` pins it to `/usr/local/bin/blob-agent-exec`, so sshd runs that whatever
  the client asks for: the client cannot choose a command, only supply a deployment uuid.
  The wrapper refuses anything that is not a 24-character id, refuses Blob's own uuid so
  the key can never reach the database holding every message, refuses a deployment with
  more than one container rather than guessing, and logs every session to syslog. That is
  how ADR 0010's reasoning survives being overruled — the blast radius of the credential
  is one `docker exec` into one agent container.
- **A hosted AG-UI agent could never be mentioned, and nothing said so.** `listeners_for`
  admits a plugin only when `agui_url IS NOT NULL` or its runtime dials in. `agui_url` came
  solely from a manifest, and a manifest is written before the agent has an address —
  the runner invents the hostname at deploy time. So the one field deciding whether a
  deployed agent can be spoken to was the one field a deployed agent could never fill in.
  Every mention produced no reply, no error, no `agent_runs` row and no log line. The fix
  is `aguiPath` in the manifest — a path *is* knowable in advance — joined to the base the
  runner reports. When adding a field that gates delivery, check that the runtime which
  needs it most is able to supply it.
- **`deploy` answers before the runner has assigned a hostname; only `status` reads one
  back.** Nothing called `status` except the console rendering the deployment panel, so an
  agent installed over the API and never clicked on had `request_url` NULL forever —
  `lease_due` skips those rows, so its events queued with zero attempts and zero errors.
  A URL that only exists after someone looks at a screen is not a URL.
- **`len()` on a `str` is not a byte count.** The agent socket's `MAX_FRAME_BYTES` check
  was `len(raw)` on decoded text, so a frame of non-ASCII could be several times the cap
  and pass. The socket run path also capped events but not bytes, leaving the real ceiling
  at events times frame size. Both caps exist because an agent can be wrong in either
  direction: many tiny events, or few enormous ones.
- **Runs were addressed by id with no check that the sender owned them.** Any
  authenticated bot could publish AG-UI events into any run id it named — fabricated text
  posted as another agent's reply, or a `RUN_ERROR` to end its run. The only obstacle was
  that a UUIDv7 is unguessable, which is why it had not happened rather than why it could
  not. The claim key was already there and already scoped to one run; it now holds the
  claiming plugin's id instead of `"1"`, and `owns_run` reads it back.
- **Two pytest runs against the same database look exactly like a flaky test suite.**
  `_clean_state` TRUNCATEs before every test, so a second run truncates mid-test in the
  first: foreign-key violations on `sessions` during signup, in fixtures with nothing to do
  with the code under test, moving between files on each run. Before hunting a race in
  application code, run `ps aux | grep pytest`.
- **`instance_admins` was not in the test TRUNCATE.** It is keyed on an email rather than a
  user, so it survived its workspace being deleted and survived the reset — making "who is
  the instance admin?" depend on which file signed up first. Three unrelated tests failed
  purely because new test files changed the alphabetical order. A table that outlives the
  rows it references needs naming in the reset explicitly.

- **The protocol-parity suite also checks emission.** Adding an event name to
  `realtime/protocol.py` + `protocol.ts` is not enough — `test_protocol_parity` greps the
  server source for the literal and fails on "declared but never sent". Write the emitter
  in the same commit as the declaration.
- **The parity parser ends a TS union at the first depth-0 semicolon** — including one
  inside a `/** comment */`. Doc comments inside the `ServerEvent` union must not contain
  `;`.
- **`test_agui.py` imports the `sse` module; a helper named `sse` shadows it** and every
  decoder test fails mysteriously. Suffix test helpers (`sse_frame`) instead.
- **Two pytest processes against one database destroy each other** — `_clean_state`
  TRUNCATEs per module. Never run a file-scoped pytest while the full suite runs; the
  failures look like FK violations and policy refusals, not like a collision.
- **httpx `Timeout(total, read=x)` has no total-run wall for a streaming response** —
  the first positional is connect/write/pool, and steady chunks under the read gap can
  stream forever. The absolute bound must be enforced in the read loop
  (`AGUI_MAX_RUN_SEC`), which is also what run cards rely on.

- **Coolify deploys compose apps from its stored `docker_compose_raw`, not the repo
  file.** The build uses git, the `up` uses a snapshot captured at app creation — so a
  committed change to `docker-compose.prod.yml` ships the new *image* while the stack
  keeps the old service definitions, env lines included. Found when the worker's new
  `COOLIFY_*` env block never arrived. The API refuses to PATCH `docker_compose_raw`;
  the sync is a psql UPDATE on Coolify's own DB (`applications` table, backup first) or
  the UI's reload-compose button. After any compose change: update the snapshot, then
  deploy.

- **Coolify builds the tip of main, not the commit that asked for the deploy.** The CI
  `deploy` job POSTs after `check`, `image` and `intent` are green, but the build that
  follows checks out whatever `main` is *then* — so a commit pushed during the ~9-minute
  build ships on the previous commit's green run, with none of its own gates. Seen on
  2026-09-14: both instances reported `SOURCE_COMMIT=0955008` while that commit's CI was
  still in progress. CI's own `image` job builds `blob:ci` with `push: false` and discards
  it, so nothing ties the tested image to the deployed one. Since that day `deploy` (a)
  refuses when `git ls-remote` says main has moved on, (b) polls `/readyz`, which reports
  `commit`, on both origins and fails if the served commit is not its own, and (c) runs in
  its own never-cancelled concurrency group. That makes a bypass loud, not impossible —
  closing it is deploying the CI-built image by SHA, which also means syncing
  `docker_compose_raw` (the trap above). Do not read `SOURCE_COMMIT` off a container as
  proof a commit "passed": it proves what was built, not what was tested.

- **A keyed `<MessageList>` leaked its DOM on every channel switch.** `ChannelView` said
  `key={activeChannelId}` — the ordinary React way to reset a list — and React unmounted
  the old component while leaving its DOM in the document. Measured 2026-09-14 against a
  production build, 671 messages in the channel: one `.message-list` became seven after
  six switches, 236 DOM nodes became 4,555, the trace started reporting `DOMSize` and
  `ForcedReflow`, CLS went 0.00 → 0.05, and the switch interaction took 772 ms (383 ms
  script, 387 ms presentation) because every stranded list still took part in layout and
  paint. It got worse the longer the tab was open, which is what "the chat is slow" meant.
  The fix is `conversationId` as a prop plus an explicit reset — `virtualizer.measure()`,
  the stick-to-bottom flag and the two pieces of list state — and a source guard in
  `MessageList.leak.test.tsx` so the key cannot come back. **Count DOM nodes across a few
  channel switches before believing the client is idle**; React having unmounted a
  component is not evidence its elements are gone. The same pattern was in `ThreadPanel`
  (`key={rootId}`) and went the same way.

- **Opening a channel with unread puts you in a window that is behind the tail, and your
  own message was dropped into it.** `openChannel`'s `jumpToUnread` fetches
  `around(lastRead)`, and `history`'s `around` returns *at most `limit // 2`* rows after
  the cursor — 25 on a 50-row page. So with more than 25 unread the loaded list does not
  reach `channels[id].lastMessageId`, and `applyEvent`'s `wasAtTail` test is false for the
  rest of the session. That test exists to stop a live message landing beneath a row
  hundreds older, which is right for everybody else's messages; for your own it meant the
  message you had just typed was thrown away — the optimistic row is deleted the instant
  the 201 lands — so the channel looked like it had swallowed it, and only a reload (once
  the cursor had crept forward) brought it back. Reproduced 2026-09-14 by posting 30
  messages while the tab was closed, opening the channel and sending: the message was the
  newest row the server held and was nowhere in the document. `ensureTailLoaded` in
  `store.ts` now fetches the newest page after your own send, both from `sendMessage` and
  from `flushOutbox`. **This is the fourth route to "messages stop appearing until I
  reload"** — after the thread reply that advanced the pointer, the reconnect replay that
  walked it backwards, and the delete that stranded it, all pinned in
  `store.unread.window.test.ts`. The first three were the pointer being wrong; this one is
  the *window* being behind, which no amount of pointer maintenance fixes.

- **Uninstalling an agent cannot close its DM, so the sidebar kept naming it.**
  `plugins.registry.uninstall` retires a bot as thoroughly as it can — `deactivated_at`
  set, handle released so nobody can mention it, address mangled so the next install can
  reuse the name, every message it sent kept — but nothing closes the conversation, and
  the Agents section was built from "a one-to-one DM with a bot in it" without asking
  whether that bot was still here. One production workspace on 2026-09-14 held six
  retired bots (`BBlob`, `Blob` ×2, `Janus` ×2, `blob`) and four open DMs with them,
  three of the conversations empty. The rule now lives in `conversations.openDms`, which
  both the agent list and the people list are built from, so the two cannot disagree and
  the keyboard walks what the sidebar draws. Excluded rather than moved to Direct
  messages: a deactivated colleague's DM belongs there and stays, an uninstalled program
  is not somebody you have a direct message with.

- **Disabled is not deactivated, and the difference is the handle.** An agent whose app
  an admin switched off answers nothing, so `agentIsAvailable` treats it like a retired
  one in the sidebar, the agent DMs and the mention autocomplete. Do **not** implement
  that by setting `deactivated_at` on the bot while it is disabled, which is the obvious
  shortcut: deactivation calls `handles.release_user`, so the agent would lose its name
  to whoever claimed it next and have nothing to take back when it was re-enabled. It is
  its own wire field, `User.agentDisabled`, computed only in `users.list_users` — the one
  query the client builds its agent list from — with `EXISTS` and not a join, because
  `USER_COLUMNS` is unqualified and `plugins` carries `id`, `name` and `status` of its
  own. A **third** state with the same shape is still open: `agents_enabled` false at
  workspace level makes every run refuse (`jobs/agui.py`) while every agent stays listed.
  **A workspace that has installed the same agent a few times holds several bot rows with
  one display name** — three called "Blob" in that workspace — so anything that finds an
  agent by name must check availability first, which is what `HomeView`'s ask box did
  backwards.

- **A retired model name hangs instead of 404ing, and that is what "the agent does not
  answer" looked like.** Both production instances ran `LLM_MODEL=deepseek-chat` against
  `api.deepseek.com`. On 2026-09-14 that model was gone: `GET /v1/models` listed only
  `deepseek-flash` and `deepseek-v4-pro`, and a completion for `deepseek-chat` returned
  200 headers and then **no body at all** — 60 s from this laptop and from the production
  container alike, so it was neither the network nor the key (`/v1/models` and
  `/user/balance` both answered in under 0.4 s with $9.78 on the account). Every run
  therefore hung to `LLM_READ_TIMEOUT_SEC` and failed. Imba had one agent run in seven
  days; Hadley had none. `deepseek-flash` does not answer either, despite being listed.
  **When an agent goes quiet, ask the provider `GET /v1/models` before reading any Blob
  code** — it says what the account can actually call, and costs one request. Verified
  before switching the default: `deepseek-v4-pro` answers in ~1 s, emits OpenAI-shaped
  `tool_calls`, and streams — it also streams `reasoning_content` with `content: null`,
  which `_openai` already skips because it yields only `str` deltas, so the visible text
  arrives intact and the reasoning is correctly ignored.

- **`MAX(uuid)` does not exist in Postgres.** There is no max aggregate for the type, so
  "the newest message per channel" is `DISTINCT ON (channel_id) … ORDER BY channel_id,
  id DESC`, which also walks the existing index rather than aggregating the table.
  `GREATEST(uuid, uuid)` *does* work — it needs only the btree comparison — which is why
  `mark_read`'s ratchet has always been fine. Hit while writing mark-all-read.
- **Themeable token names are the keys of stored themes.** `TOKEN_GROUPS` in
  `services/themes.py` lists the 37 names (shadcn's colour names plus presence, unread
  and the sidebar's secondary text) group by group, so a new name goes into its group and nothing moves. A rename or removal
  strands every stored theme that sets it, and `ensure_presets` never refreshes a preset
  row: rekey in a data migration (0078 is the model — it renamed custom themes key by key
  and replaced the presets by slug with a frozen copy). `--accent` is a name in both the
  legacy vocabulary (brand green) and shadcn's (hover wash), so a rekey must ask whether a
  theme already speaks the new one, and a browser holding a palette under the old
  `blob.theme` key must never replay it (the client reads `blob.theme.v2`; `theme-boot.js`
  takes only that old entry's light/dark choice, once, so the first paint is in the right mode).
- **A custom property's computed value is resolved, not literal.** `getComputedStyle`
  returns `#141614` for `--bg: var(--dark-bg)`, which is what lets the dark palette be
  written once and aliased twice — and what stops `ThemesSection`'s colour-input
  normaliser choking on a `var()`. Verified in a browser before relying on it.
- **`justify-content` and `display` cannot be transitioned; `visibility` can.** The switch
  knob teleported because its position was a flex-alignment flip, and the message hover
  toolbar could not animate at all because it was `display: none`. Reveal with
  opacity + `visibility` (co-transitioned) rather than opacity alone — opacity 0 leaves
  every control clickable and in the tab order, which is the same bug the mobile drawer
  had with a bare `transform`.
- **A vitest worker can time out under load and still report "passed".** `pnpm check`
  exited 1 with `[vitest-worker]: Timeout calling "fetch"` and one test *file* never
  collected, while the summary line said 258 passed. Compare the file count against a
  known-good run before believing a green summary.
- **The virtualizer's spacer is a flex item, and flex items shrink.** `.message-list` was
  made a flex column so a short conversation could sit on the composer; that silently
  crushed `.message-list-viewport` — whose inline height stands in for every unrendered
  message — from 6,711px to 488, so the scrollbar described the window instead of the
  conversation and paging back never triggered. `flex: none` on the spacer. The list test
  did not catch it and cannot: happy-dom does no layout, so it asserts the inline style,
  which was never wrong. Found only by loading 600 real messages into a channel.
- **The `flushSync` warnings from the message list are upstream, and the obvious fix is
  worse than the warning.** Opening a channel logs ~20 `flushSync was called from inside
  a lifecycle method` errors. The stack blames `MessageList`, but that is React's *owner*
  stack, not the call site: capturing a real `Error` stack inside a patched
  `console.error` shows `measureElement → resizeItem → notify → flushSync` inside
  `@tanstack/react-virtual`, invoked from the `ref={virtualizer.measureElement}` callback,
  which React runs during commit. React skips the synchronous flush the same way in
  development and production — only the warning is dev-only — so there is no behavioural
  difference to recover. The library's `useFlushSync: false` escape hatch would apply to
  *scroll*-driven updates too, where the flush does work and prevents blank rows, so
  taking it trades a dev-console annoyance for a user-visible one.
  `useAnimationFrameWithResizeObserver` does not help: it only defers the ResizeObserver
  path, not the ref-callback one. Scroll position was verified correct despite the warning
  (`scrollTop + clientHeight === scrollHeight` on channel open). Leave it.
- **The virtualizer sizes its viewport by `clientHeight` since `@tanstack/virtual-core`
  3.19** (`offsetHeight` before). happy-dom reports every `clientHeight` as 0, so a test
  that stubs only `offsetHeight` gets a zero-height viewport and an empty list — which is
  how the thread panel's test went red on the 2026-10-27 dependency pass, with an
  `ECONNREFUSED` to :3000 in the log as a knock-on rather than the cause. Stub all three
  the list reads (`offsetHeight`, `clientHeight`, `getBoundingClientRect`), as
  `MessageList.test.tsx` does. Checked in a browser on that pass with 320 messages: opens
  at the bottom, paging back holds the reader's place, a send sticks.
- **Under Node 25 and later, a happy-dom test's `localStorage` is Node's own**, and that is
  `undefined` (with an ExperimentalWarning) unless `--localstorage-file` is given — it
  shadows happy-dom's, `window.localStorage` included. A test that needs storage defines
  one, as `outbox`, `drafts`, `theme` and the rest already do; CI runs Node 26.
- **`@` autocomplete matches prefixes, and ranks before it caps.** `includes()` made `@e`
  offer "Devin Cole" and `@ma` offer "Priya Raman"; slicing to six before ranking dropped
  the person being typed out of a list that had room for them. `mentionMatch.ts` holds the
  rule, and its tests were checked against the old implementation — pasted back in — to
  confirm they discriminate. Anything that reorders that list is changing which person
  Enter mentions.
- **A pending message's id has to sort like a real one.** The store inserts into a channel
  by comparing id strings, which is only correct because real ids are UUIDv7. The
  optimistic id was `pending-${clientMsgId}` and `clientMsgId` is a v4 from
  `crypto.randomUUID` — random — so two messages typed offline sorted by a coin flip. It
  is now `pending-${createdAt}-${clientMsgId}`: fixed-width ISO time first, id to break a
  same-millisecond tie. The prefix stays in front because six places test for it, and
  `'p' > 'f'` is what keeps every pending row below the real conversation. Anything that
  mints a client-side id belongs in this reasoning.
- **Virtualization silently broke every jump-to-message.** `scrollToMessage` found a row
  with `querySelector` and scrolled it into view. Correct until the list windowed to ~20
  rows, after which it missed every target not already on screen — search results,
  permalinks, saved items and pinned messages all became "open the channel at the bottom"
  while the history was fetched correctly and centred the whole time. Jumps now go through
  `store.pendingScrollMessageId`, which only `MessageList` can answer because only it
  holds the virtualizer. **A list that does not hold the message leaves the request
  standing** rather than clearing it — that is what lets the thread panel answer for a
  reply, which is never in channel history.
- **Lighthouse 100 does not mean the keyboard works.** Three real defects this pass scored
  clean: reaction chips carried "is this mine" only in `data-mine`, and ⌘K and the `@`
  autocomplete moved a selection that existed only in CSS while focus stayed in the input.
  An automated audit checks names and contrast; it cannot tell that a highlight is never
  announced, and it only ever sees the states the page happens to be in — the attachment
  tray does not exist until a file is staged. Read the accessibility tree, and check
  `aria-activedescendant` resolves to an element that actually moves.
- **`title` alone does supply an accessible name.** The attachment tray's remove button
  has no `aria-label` and looked like a gap; the accessibility tree reports it as
  "Remove report-q3.pdf". Check the tree before adding an attribute — `getAttribute` on
  the DOM is not what a screen reader computes.
- **Reactions are the one write with a message's fan-out and no rate limit.** `LIMITS` in
  `lib/rate_limit.py` covers send_message, upload, search, command, translate, catchup,
  login, signup, invite, interaction and webhook, each with a comment justifying its
  number. A reaction toggle writes a row and broadcasts to every member of the channel —
  the same fan-out as a message, which is capped at 30/min — and passes through
  unlimited. Not a defect anyone has hit, and picking the number is a product decision
  rather than a fix, so it is written down rather than guessed at. `interaction` is
  60/60 and is the closest precedent ("pressing a button").
- **Display names take any text; channel names do not.** `POST /api/channels` rejects
  `<img src=x onerror=…>` with `invalid_input`, while `PATCH /api/me` accepts
  `<script>alert(1)</script>` as a display name. Verified inert in the browser — React
  escapes it, no alert, no injected tag, and it renders as literal text — and a display
  name legitimately has to accept every script and most punctuation, so the asymmetry is
  reasonable. Worth knowing before anyone renders a name outside React.
- **The type scale is absolute, so a browser's font-size preference does nothing.**
  `--text-2xs` through the rest are px (`11px`, `10.5px`…), not rem. Browser *zoom* still
  scales everything, which covers most of the need and is what WCAG 1.4.4 is usually read
  against; what is ignored is the "default font size" setting, which is the mechanism for
  wanting larger text without larger images. Verified by setting the root font-size to
  32px and measuring: every dimension identical. Converting the scale to rem is a
  design-system-wide change with real visual risk, so it is a decision rather than a fix.
- **`scrollWidth`/`scrollHeight` are a bad overflow detector in this app.** They include
  absolutely-positioned descendants, and `[data-tooltip]::after` is on a great many
  controls — so a topbar button 30px tall reports `scrollHeight: 58` while clipping
  nothing. Compare against the real children, or check `overflow` first. Three separate
  "findings" this pass were this artifact.
- **A hover toolbar cannot be focused into directly.** `.message-actions` is
  `visibility: hidden` until the row has hover or `:focus-within`, and `focus()` on a
  `visibility: hidden` element is a no-op — so `trigger.focus()` never reveals it and the
  menu measures as invisible. Focus the *row* first, which is the documented route in and
  why the row is a tab stop at all. Any test that reaches for a message action has to go
  through the row.
- **`@here` notifies everyone, exactly like `@channel`.** `lib/mentions.py` parses the
  distinction into `here_only` and a test asserts it, but nothing consumes it —
  `services/notify.py` branches on `everyone` alone. The field's comment claimed "notify
  only active members", which read as behaviour rather than intent; it now says what is
  actually true. Acting on it means choosing what "active" means, and the cost of
  choosing wrong is somebody never learning they were addressed, so it is a product
  decision rather than a defect. The parser keeps the distinction so the decision is
  still available.

## Trap: a recurring schedule that reuses its `client_msg_id`

`scheduled_messages.client_msg_id` is the idempotency key `messages.send` deduplicates
on. A repeating row that keeps it sends once and every occurrence after that resolves to
the row occurrence one created — the schedule fires, the sweep logs a send, and nothing
ever arrives in the channel. `services/scheduled.advance` rotates it, and stores the new
id *before* the next send so a crash mid-flight still retries that one occurrence exactly
once. `tests/test_recurring_schedules.py::test_the_second_occurrence_is_a_second_message`
is the guard.

Two more shapes in the same function, for the same reason — each is silent when wrong:

* The next occurrence is computed from the slot that just fired, never from `now()`. A
  sweep four minutes late would otherwise push a nine o'clock standup to 09:04 and keep
  the drift.
* Missed slots are skipped in a loop, not sent. A worker down over a weekend would wake
  up owing Monday three days of reminders at once. The loop is capped (`MAX_CATCH_UP`) so
  a row whose rule cannot outrun the clock cannot spin the sweep.

And a recurring row never sets `sent_at`: that column is what removes a row from the
sweep's partial index, and a recurrence is never finished. `last_sent_at` answers the
other question — see migration `0024`.

## Traps found in the second defect hunt

Twenty confirmed, all fixed. The ones worth remembering as shapes rather than as bugs:

* **A revocation that writes a row nothing reads.** `invites.revoked_at` was written by
  the admin route and rendered by the admin listing, and neither invite-token consumer
  filtered on it — so "revoke" cancelled the console's description of the invitation and
  not the invitation. It could mint an admin for thirty days afterwards. Whenever a
  column exists to stop something, grep for every *reader* of the thing it stops.
* **A `frozenset` is only a guard where the list is complete.** `plugins/events.py`'s
  `CHANNEL_SCOPED` raises when a listed event is emitted without a channel — and
  `task.created`/`task.updated` were simply not on it, so four call sites omitted the
  channel and every app in the workspace received private-channel task content. The
  enforcement worked perfectly; the vocabulary was short.
* **Deactivating is not releasing.** Uninstalling an app retired its bot's `users` row
  but kept its slug-derived email and its `workspace_handles` row, so the same app could
  never be reinstalled (500 on the unique index) and the retired bot stayed mentionable
  for ever. `routers/admin.py`'s deactivate had always released the handle; the plugin
  path was written separately and did not.
* **`asyncio.wait` stores an exception rather than raising it.** In `realtime/ws.py` the
  reader's exception surfaced from inside the `finally`, *before* `hub.unregister`, so an
  unhandled frame leaked the connection out of the fan-out maps for the life of the
  process. `receive_json` is a bare `json.loads`: `"x"` parses and is not a dict. Teardown
  after `await task` must be reachable from every exception, not two of them.
* **A heartbeat is not a decision.** The ping branch called `presence.mark_active`, which
  is a statement about somebody, every 25 seconds — so `/away` lasted one heartbeat and
  then silently went green. `mark_present` keeps an existing "away" and only decides for
  somebody who has not.
* **A claim that is never withdrawn.** `channel.focus` was sent on open, replayed on every
  reconnect and re-expired by the heartbeat, and nothing ever sent `null` — so a
  minimised tab suppressed web push for the last channel opened, indefinitely. It now
  lives in one effect in `Workspace.tsx` keyed on the route and `visibilitychange`.
* **An overlay's Escape must be the overlay's.** The shell listens on `window` and mounts
  first, so a dialog's bubble-phase listener runs *second* — closing the thread panel
  behind it or marking the channel read on the way. `lib/useEscape.ts` listens in the
  capture phase and calls `stopPropagation`; all four dialogs use it. Two of them had
  been binding nothing at all while carrying a comment saying Escape was "bound above".
* **A debounce is not a staleness guard.** `SearchView` had no cancellation, and the
  earlier request is systematically the slower one (the count scans the whole match set),
  so an abandoned query's results — or its 429 — landed on top of the current one.
* **An effect whose own `finally` flips one of its dependencies is a loop.**
  `MessageTranslation`'s auto-translate re-fired on every failure; a screenful of rows
  each spun their own request, which is what kept the rate limit tripped. Guarding on the
  error is not enough — a store update re-creates the message object and clears it. The
  attempt is keyed on message revision + language in a ref.
* **A composer keyed to nothing keeps the last conversation's files.** `ChannelView` and
  `ThreadPanel` passed only a changed prop, so an attachment uploaded in one channel was
  still in the tray, and still sent, in the next. Drafts hid it: they are keyed per
  channel in the store and switched correctly.

## Rule: a slash command must enforce what its REST route enforces

`services/commands.py` now holds fifteen commands, nine of which do something the REST API
already does — add a member, join, rename, mute, archive, open a DM, set a status. Each one
calls the *same service function* the router calls, and that is the rule rather than a
convenience: a command that reimplements the write is a second place for the membership
check, the plugin event and the socket frame to be forgotten, and it will be forgotten
silently because nothing renders the difference.

Two consequences worth stating.

`CommandResult` carries outcomes rather than performing them. Every field on it —
`added_user_ids`, `removed_user_ids`, `archived`, `open_channel`, `own_channel`, `user`,
`dm_message` — exists because the *router* has to emit something after COMMIT. Nothing in
`services/commands.py` touches `hub`, and putting it there would be the first crack in
persist-then-broadcast.

`own_channel` and `channel` are different on purpose. `channel` goes to everyone in the
channel (`/topic`, `/rename`); `own_channel` goes only to the invoker (`/mute`), because
how loud a channel is for one person is nobody else's business. Sending a mute over
`channel` would tell a channel that somebody had silenced it.

And `/join #private-thing` answers exactly what `/join #no-such-thing` answers. A private
channel's existence is the private part, so "there is one but you can't" is the answer that
must never be given — the query filters on `kind = 'public'` rather than checking access
after finding it.

## Trap: `/dm @Ana Smith are you free` must not send "Smith are you free"

A display name may be two words, so the message in a `/dm` cannot be found by counting
them. `_text_after_names` consumes the *resolved handles* — which `mention_targets` has
already matched longest-first — and what is left is the message. Counting words, or
splitting on the first space after the `@`, breaks every two-word name in the workspace and
does it silently, because the message still sends.

## Rule: Escape belongs to the innermost thing open

`lib/useEscape.ts` owns one capture-phase listener on `window` and a stack; every overlay
pushes onto it while it is open. Nothing else may bind Escape.

The reason is not tidiness. The shell binds Escape too — it is what marks a channel read —
and **two bubble listeners on the same node both run**, so an overlay closing itself never
stopped the shell from also acting: dismissing a menu closed the thread panel behind it,
or destroyed a mark-unread that had just been set. `stopPropagation` from one bubble
listener cannot save another on the same node, which is why every overlay having its own
was never going to work, however carefully each was written.

A stack rather than a flag, because a dialog opened *over* a menu has to close the dialog:
"is something open" would hand the key to whichever claimed it first and leave the newer
one unclosable.

Two of the four dialogs had carried a comment saying Escape was "bound above" while
binding nothing at all.

## Rule: a name in a message is a name, not an instruction

`services/commands._resolve_people` reads only the **leading run** of `@name`s and hands
back the rest as words. Resolving mentions across the whole argument made
`/dm @Ana what did @Bob mean by that?` open a group with Bob in it — a message about
somebody, delivered to them — and `/remove @Third because @Owner asked me to` remove the
person named as the reason.

The handles are tried longest-first and against both lowercasings, because the two sides
of the comparison are lowercased by different things: the handle by Postgres, the typed
text by Python, and for a name like "İlker" those disagree. An `@` that names nobody ends
the run rather than being skipped — the rest is message text and guessing past it is how
the wrong person gets added.

## Trap: a stored row was written under the rules of its own day

`plugins/blocks.action_ids_of` re-parses stored blocks through the same models the write
path uses. Today's image-url validator made an absolute url invalid, and every block
already holding one stopped parsing — so a button on a message from last week answered
500 from the catch-all handler, on a message the client still rendered perfectly.

Validation belongs on the way in. On the way out, read what is there: a stored block that
no longer validates now falls back to reading its action ids from the raw JSON, because
that question has the same answer either way. Any *new* constraint on a stored shape has
to be checked against the read paths, not only the write one.

## Trap: `require_writable` is the only archived guard there is

`services/messages.send` has no `archived` check at all — `assert_channel_access` raises
"This channel is archived and read-only" only when `require_writable` is passed. The
scheduled path asked for membership and not that, so a message could be scheduled thirty
seconds ahead into a channel the send route had just refused, and a *recurring* one posted
into a read-only channel every morning for ever. `mark_failed`'s own docstring named
"the workspace archived it" as a case it handled; it could never be reached.

Related: `last_error` was written to a row nothing selected — `list_for_author` filtered
`canceled_at IS NULL`, and a refusal sets it. The list now returns a refused row precisely
because it has a `last_error`, which is also what distinguishes it from one the author
cancelled themselves.

## Trap: a recurring slot the clock skipped

On the morning a zone springs forward there is no 02:30, and Python resolves a time inside
the gap to an instant an hour later. `next_occurrence` then reads its hour back from that
instant, so one missing minute a year moved a daily reminder **permanently** — the exact
drift the module exists to prevent. It now skips the occurrence instead, which is the
smaller wrong and the true one: that minute did not happen. Detected through PEP 495's
fold, not by converting and comparing — `astimezone` into the zone a datetime is already
in is a no-op and shows nothing.

## Trap: the guide is the one screen that can be wrong without failing

`apps/web/src/lib/help.ts` is prose about behaviour, and prose does not have a test that
goes red when the behaviour changes underneath it. Nothing crashes when it describes a
button that was renamed or a command nobody implements; it teaches people something untrue
and keeps doing it.

So the page generates what it can. The keyboard section renders from `SHORTCUTS` and the
command section from what bootstrap sent, exactly as `ShortcutHelp` does — the same
argument `realtime/protocol.py` makes about the event vocabulary. What a topic cites, it
cites by id: `shortcuts: ['palette']` resolves against `SHORTCUTS` (checked by
`help.test.ts`), and `commands: ['remind']` is checked against `services.commands.COMMANDS`
across the language boundary by `tests/test_help_parity.py`, which also insists the
commands with consequences have a topic at all.

Writing it found two things the code says and the product does not:

* **Archiving a channel cannot be undone.** There is no unarchive route, no console
  control and no `archived_at = NULL` anywhere. The guide says so.
* **`@here` notifies exactly who `@channel` does.** `lib/mentions.py` parses `here_only`
  and nothing reads it — `notify.decide` branches on `mentions_everyone` alone. The
  parsed distinction has never reached a recipient.

## Trap: a popover inside the virtualised message list

Every row in `MessageList` is absolutely positioned and carries a `transform`, which makes
it a **stacking context** — so a panel opened inside one is trapped there no matter how
high its own `z-index`, and the next row down paints straight over it. The person card
looked half-drawn; the `•••` menu had the same latent problem.

Raising the panel cannot work. Raise the *row*: `.message-list-row:has(.menu)` lifts the
whole subtree, because the row is the context. `Menu` unmounts its panel after the exit
animation, so the selector matches only while something is genuinely open.

## Trap: the SPA fallback made a missing file look like a working one

`SinglePageApp` answered any 404 with index.html so that `/c/<uuid>` survives a reload.
That also meant `/icons/icon-192.png` returned **HTML with a 200** — and the four PWA
icons had never been committed, because `.gitignore` said `*.png` repo-wide. The favicon
and the Home Screen icon were missing in production for months with nothing to see: no
error, no log line, a 200 every time.

A path whose last segment has a suffix is now a file request and keeps its 404. Use
`PurePosixPath(path).suffix`, not "contains a dot": StaticFiles normalises the root to
`"."`, which the cruder test read as a file and answered 404 — taking the whole app down.

## Trap: `here_only` and `also_in_channel` were parsed, stored, and read by nobody

Two bits travelled the whole write path and then died. `lib/mentions` set `here_only` and
`notify.decide` branched on `mentions_everyone` alone, so `@here` woke exactly the room
`@channel` did. `messages.send` stored `also_in_channel` and channel history filtered
`thread_root_id IS NULL` in all three paging modes, so the tick above the thread composer
promised a broadcast that reached nobody — including the person who ticked it.

Both are now read. `@here` needs presence, which lives in Redis, so `decide` takes
`active_user_ids` and treats `None` as "notify everyone": a Redis that cannot answer must
not silently turn a mention into a message nobody is told about. History states the rule
once as `IN_CHANNEL_HISTORY` rather than repeating a predicate three times — a fix that
touched only the first query would have looked right until somebody scrolled up.

The lesson both share: a column nothing selects is not a feature, it is a promise the UI
is making on the product's behalf. Grep for the reader before believing the writer.

## Trap: `max(uuid)` is not a Postgres aggregate

Ids are UUIDv7 and sort chronologically, so "the newest reply" reads like `max(r.id)` —
and Postgres has no `max` for uuid: `function max(uuid) does not exist`, at runtime, from
asyncpg. The shape that works is `ORDER BY r.id DESC LIMIT 1`, which uses the index anyway.

`GREATEST(uuid, uuid)` *is* fine — it needs only the comparison operators, which uuid has.
So the read cursor still ratchets forward with `GREATEST`; only the aggregate had to go.

## Trap: two columns on `thread_subscriptions` were write-only

`muted` was never written by anything, so replying subscribed you permanently and the only
escape was muting the whole channel. `last_read_reply_id` *was* written — set to your own
reply each time you posted — and read by nothing, so a thread read to the end looked like
one with ten new replies.

Both are live now: `set_thread_following` writes `muted` (keeping the row, so unfollowing
and refollowing does not present a thread you have read as new), and `threads_for_user`
compares the newest reply id against the cursor as a string, the same trick the channel
list uses. Reading a thread advances the cursor and deliberately does **not** subscribe
you — looking is not asking to be told about it for ever.

## Trap: asyncpg cannot type a parameter it only sees in `IS NULL`

`AND (channel_id IS NULL OR :channel_id IS NULL OR channel_id = :channel_id)` fails at
runtime with "could not determine data type of parameter $3" — the equality gives it a
type, but the `IS NULL` arm is checked first and there is nothing to infer from. Cast it:
`cast(:channel_id AS uuid) IS NULL`. Same family as the `timestamptz` trap already here,
and the same fix.

## Agent ownership: what the two shapes mean

`plugins.owner_user_id` NULL means the workspace's agent — installed by an admin,
answering anyone who mentions it. Set, it means one person's, answering them and whoever
`agent_delegations` says. The gate lives in `jobs/agui.py` and is asked of the person the
*chain* runs on (`chain.initiated_by_user_id`), which at a hop is the person at the root,
not the agent whose reply did the mentioning — see ADR 0013 and the traps below.

A refusal is **silence**, deliberately. Telling the channel "that is not your agent" makes
an owned agent's existence and its owner discoverable by anyone who guesses a name, and the
mention is already visible to everybody — the person who tried can see nothing happened.

## Trap: a second FK between `users` and `plugins` needs `use_alter`

The two tables reference each other — a bot belongs to a plugin, a plugin was installed by
someone — so `Plugin.installed_by` has carried `use_alter=True` since it was added.
`owner_user_id` was written without it and SQLAlchemy immediately answered "unresolvable
cycles between tables plugins, users … foreign key constraints involving these tables will
not be considered", which surfaces as a warning during `alembic check` and nowhere else.
Any further FK across that pair needs `use_alter=True` too. Migrations are unaffected;
this is about metadata-level DDL ordering, not the database.

## Agent chains (ADR 0013): the five places it bites

The loop guard ("only `kind == 'user'` triggers a run") is gone; a *chain* replaced it.
Reading `jobs/agui.py::_run` is the map, and these are the traps around it:

* **Lineage travels through the queue, not the messages table.** A hop is
  `agui_run(message_id, parent_run_id)`, enqueued by `_post_as_bot` itself. Deriving
  "this bot message came from a run" from `messages` alone would make every bot‑API post a
  trigger — and the bot API must stay inert (no person behind it).
* **The answer to a decision must not root a second chain.** `services/agent_chains.answer`
  posts the person's answer through `message_service.announce(..., start_agent_runs=False)`.
  Drop that flag and the answer (which often mentions the agent) roots a fresh chain that
  races the resume on `_claim`, and the agent runs twice.
* **`/api/interactions` branches on `agent_answer:` before forwarding.** The decision
  message's `plugin_id` is the agent's, so without the branch a button press is webhooked to
  the agent as an `interaction.triggered` on a button it never published.
* **`views_for_channel` had a one‑hour window.** A run waiting on a decision is answerable
  for a day; it now stays listed while `status='interrupted' AND answered_at IS NULL`.
  Anything else that lists "recent" runs must make the same exception or the buttons
  outlive the card.
* **`resume` and `parentRunId` only when resuming.** `build_run_input` adds them only for a
  resume. An agent built on an older AG‑UI model with `extra="forbid"` 422s on unknown keys,
  and that failure looks exactly like the agent being down.

And one about tests: `agent_runs.chain_id` is NOT NULL. A test that hand‑inserts a run row
(`test_agui.py::TestBudget`) has to give it a `chain_id` — its own id is right, since a
run nobody chained is its own root.

## Personal agents and memory (slice 3): three things to keep straight

* **`POST /api/agents/mine` is the member's install, and it sets `owner_user_id` in the
  same transaction as `registry.install`.** There is no moment at which the agent is the
  workspace's. Everything under `/api/agents/mine/{id}` answers **404** for an agent that
  is not the caller's — whose agent something is stays private, like a private channel's
  existence. The scopes are fixed (`PERSONAL_SCOPES`); the member never picks.
* **`agent_state` is replaced whole, and only by a run that finished or stopped to ask.**
  A failed or cancelled run's fold was never the agent's considered state, so it must not
  overwrite what was remembered. The key is the AG‑UI `threadId` (thread root, else
  channel), so a thread is its own conversation. A resume's own `state` outranks memory.
* **A scheduled message that mentions an agent already roots a chain** — `send_scheduled`
  goes through `announce`, which enqueues `agui_run`. "Proactive agents" needed no new
  path; `test_a_scheduled_message_that_mentions_an_agent_roots_a_chain` pins that it
  stays wired. Event triggers ("on message.created in #ops") would be the new path.

## Trap: the CSP is `script-src 'self'`, so nothing inline runs

`lib/security_headers.py` puts a Content-Security-Policy on every response. The theme
bootstrap that lived inline in `index.html` had to move to `public/theme-boot.js` for it —
an inline `<script>` needs a hash that changes on every build or a nonce that needs a
server-rendered page, and Blob has neither. Anything added to `index.html` as an inline
script will be blocked in production and work in `pnpm dev` (Vite serves the page, the API
sets no headers there), which is the worst kind of difference. Inline *style attributes*
are allowed (`style-src 'unsafe-inline'`), because React's `style={{}}` is everywhere.

Two things the policy has to keep allowing or the app breaks without an error anyone sees:
the object-storage origin in `connect-src` (uploads are a presigned PUT from the browser)
and `https:` in `img-src`/`media-src` (attachments are a 302 to storage, and CSP checks the
redirect target; link previews show the remote page's own image). `/docs` and `/redoc` get
no CSP because Swagger and ReDoc load from a CDN. A route that already set a policy keeps
it — the feedback snapshot's is stricter on purpose.

## Work channels (ADR 0014): the three places it bites

* **A work channel is a private channel plus a `work_items` row; `work_id` reaches the
  client through a LEFT JOIN in `CHANNEL_STATE_SELECT`.** Anything that builds a channel
  from another query (`browse`, the bot API's `conversations.list`) shows `workId: null`,
  which is correct — those never list private channels — but a new listing must join too
  or the tabs vanish there.
* **A bot cannot join a private channel by itself**, so `agentPluginIds` at start is the
  way an agent gets into a work channel (the starter's `add_members`). Tests that want a
  bot inside one must bring it at start rather than call `conversations.join`.
* **An HTML artifact runs only in `<iframe sandbox="allow-scripts" srcdoc>` with its own
  `default-src 'none'` meta CSP, and only after a click.** `allow-same-origin` beside
  `allow-scripts` hands the page the person's session — never add it. The outer page's
  `frame-src 'self'` is what permits a `srcdoc` frame; loosening the outer CSP to
  `frame-src *` is not needed and would allow real cross-origin frames.

## Trap: two Coolify builds at once crashed dockerd and took the whole host down

On 2026-09-05 a push to `main` (the imba webhook build) and the hadley API deploy ran their
image builds at the same time. Docker 26.1.3's BuildKit panicked
(`llbsolver.captureProvenance` … `flightcontrol`), systemd restarted dockerd, and because
`/etc/docker/daemon.json` has no `"live-restore": true` the new daemon SIGKILLed every
container on the box — some two hundred, Blob's among them — and marked them *manually
stopped*, so `restart: unless-stopped` did nothing and only `restart: always` stacks
(Coolify itself, mailcow) came back. Coolify then regenerated its proxy compose with the
default ports (`80`, `443`, `8080`) which cannot bind beside the host nginx and mailcow, so
the proxy sat in `Created` and every nginx vhost that forwards to it answered 502.

What the box actually looks like, because nothing on it says so: **host nginx
(`/etc/nginx/conf.d/*.conf`) → `https://127.0.0.1:8445` = `coolify-proxy` (Traefik) published
on loopback only as `127.0.0.1:8081:80` and `127.0.0.1:8445:443` (+udp) → containers by their
Coolify `Host()` labels on port 3000.** Those ports are now stored in Coolify's
`servers.proxy.last_saved_proxy_configuration` so a proxy restart keeps them; the proxy also
has to be `docker network connect`ed to every app's UUID-named network, which Coolify does at
deploy time and nobody does after a crash. `127.0.0.1:8090` is a separate `tetra-caddy` for
ACME. Blob's databases live in named volumes and survived; `docker start` of the killed
containers and a redeploy restored everything but nothing here is automatic.

Two rules: **one build at a time** — check `application_deployment_queues` has no
`in_progress` row before triggering the hadley deploy, and after a push wait for the imba
row to finish first. And a deployment row left `in_progress` by a crash blocks nothing
visibly but must be set to `failed` before the app is redeployed.

## Summaries and nudges (ADR 0015): what bites

* **`llm.complete` is the call for documents; `stream_reply` stays for conversation.** On
  current Anthropic models `max_tokens` caps thinking *and* text, so size it for the
  document plus real headroom (summaries use 4096; a full one is ~1200 tokens of JSON)
  and always read
  `stop_reason`: `max_tokens` and `refusal` are typed `LlmError`s, never a fragment parsed
  as an answer. The structured-output hint is dropped for one retry when the provider
  answers 400 about it — servers behind `LLM_BASE_URL` know the field unevenly.
  `open_client()` stays zero-arg; per-call timeouts go on the request.
* **The provider string is a contract with the client.** `heuristic-v1` is the keyword
  scan; `llm:<model>` is the model. `ThreadPanel` branches on the `llm:` prefix for the
  kicker, the label and the "check the sources" note. A new provider value that is not
  one of these renders as a keyword scan.
* **Ids are never asked of the model.** The transcript numbers messages; `sources: [n]`
  maps back in `services/agentic.py:model_summary`. A model that cites at all loses its
  uncited lines; a model that never cites keeps them. Changing that rule changes what an
  "AI summary" promises — update the help topic with it.
* **`open_questions` are objects now** (`{text, messageId, askedByUserId}`); rows written
  before 0029 hold bare strings and `to_thread_summary` reads them as `{text}`. Do not
  "clean up" that branch — the rows exist.
* **A model failure is a 502, not a keyword scan.** `build_summary` only falls back to the
  heuristic when `llm.configured()` is false. The summary route is metered
  (`summarize`) only when a model is configured.
* **The nudge sweep is bounded by UUIDv7 id range**, so a test cannot rewind `created_at`
  to make a question old — its id does not move. Drive time through
  `nudge_unanswered({}, now=…)`; `tests/test_unanswered.py` shows the shape. The window
  is `[now − 24 h − 2 h, now − 24 h]`; a question that slips out is never nudged.
* **"Answered" is one SQL statement** in `services/unanswered.py:candidates`: a live thread
  reply, a reaction by somebody else, a later channel message by another *person* (not an
  app) before the sweep, or any later message in the channel mentioning the asker. Muted
  and opted-out askers are filtered in the same statement so they never occupy the batch. Nothing from `read_states` or
  presence may ever join that statement — that would be a read receipt.
* **The nudge is a `saved_items` row with `remind_at = now()`**, delivered by
  `fire_reminders`. `ON CONFLICT … DO UPDATE` only when the person's own row is still
  `in_progress` with no reminder fired; their own `remind_at` and `note` win. The
  `unanswered_nudges` row is the once-only ratchet — a deleted reminder does not
  re-qualify the question.
* **`channels.nudge_unanswered` reaches the client through `CHANNEL_STATE_SELECT` only.**
  A new listing query that builds a `Channel` without it shows `false`, silently.

## Rule: a channel frame says what the channel is, never who you are in it

`ChannelWithState` is the sidebar's shape — the channel plus *this reader's* membership,
unread flag, mention count and read cursor — and for a long time every channel frame
carried it, including the ones broadcast to a whole room or workspace. So a topic edit
sent everyone the editor's read position and the client applied it wholesale (it replaced
its copy), an admin reopening a channel they were not in told every member they had no
membership, and creating a public channel put it in the whole workspace's sidebar as
though everyone had joined. Fixed 2026-09-06: `services/serialize.py:channel_event` narrows
to `Channel` for anything sent to more than one person, and `membership_event` carries the
per-viewer half as `channel.membership`, addressed to one user — the same split
`group.membership` has always had for groups. The client merges the shared half and
applies the personal half separately.

Two things follow. **Never hand a `ChannelWithState` to `hub.to_channel` or
`hub.to_workspace`** — `channel_event` will strip it, so use it rather than a dict
literal. **A member arriving needs two frames**, `channel.created` then
`channel.membership`; sending only the first leaves the channel in their sidebar looking
unjoined. `tests/test_channel_events.py` pins both directions, including that the room
hears nothing when one person mutes.

## Trap: the search index and the query have to fold the same way

`messages.search_tsv` is `to_tsvector('english', blob_unaccent(body))` since migration
0030, and `services/search.py` matches with
`websearch_to_tsquery('english', blob_unaccent(:query))`. Change one side and the other
stops agreeing — silently, as a search that finds nothing rather than as an error.
`blob_unaccent` is a wrapper that claims IMMUTABLE because a generated column insists on
it and `unaccent(text)` is only STABLE; it is the documented workaround and the price is
a stale index if somebody edits the unaccent dictionary, which nobody does.

A generated column's expression cannot be altered, so 0030 drops and re-adds the column
and rebuilds `messages_search` under the same name — a table rewrite. `db/models.py` has
to carry the same expression verbatim or `alembic check` fails, and `search_tsv` moves to
the end of the column order, which nothing depends on (`MESSAGE_COLUMNS` names columns
and deliberately omits it).

Search has two orderings and each cursor names its own: `rank:id` for relevance, `n:id`
for recency. A cursor from one ordering sent with the other is refused with a 400 rather
than silently answering a different question — `SearchView` passes the sort back with
the cursor for that reason.

## Activity (`services/activity.py`): what the list may and may not contain

Two sources in one `UNION ALL` — mentions of you, reactions to your messages — ordered by
when they happened and keyset-paged on the **triple** `(at, message_id, actor_id)`. The
triple is not decoration: two people reacting to the same message share `at` to the
microsecond often enough, and a pair would drop one at a page boundary. The cursor is
digits and tildes for the same class of reason: an ISO timestamp's `+00:00` decodes as a
space in a query string, so the second page is a 400 that looks like a paging bug.

Membership is the boundary and it lives in the statement, as in search — leaving a
channel takes its activity with it. Muting is deliberately partial: a *direct* mention in
a muted channel still appears (somebody addressed you), a `@channel` one does not (that is
what muting asked for). If that rule changes, the help topic and `test_activity.py` say it
out loud in three places.

"New" is `localStorage['blob.activity.seen']`, written only after a page actually
arrives. There is no server-side seen cursor and no badge — deliberately, for now: a
badge means a count in bootstrap and a write on every visit, and the list is the value.

## Thumbnails: made at completion, not in the worker

`attachments.thumb_key` was dead from the first migration until 2026-09-06. It is written
in `routers/files.py:complete_upload` — deliberately in the request rather than in an arq
job, because an attachment is completed *before* the message carrying it is sent, so the
small copy exists by the time anyone can see the image. A job would need a second
broadcast and would leave a window where the row is wrong. The cost is that the request
does a `get_object`, a resize and a `put_object`; every one of those failing is caught
and logged, and the upload still completes with no thumbnail rather than failing.

Three things that look optional and are not. `ImageOps.exif_transpose` first, or a phone
photo's thumbnail is sideways while the original is upright. The width and height stored
are the *transposed* ones, and they override what the client reported — the client reads
the raw bitmap and does not apply the tag. The re-encode is what strips EXIF, so the copy
the room sees carries no GPS or camera serial while the original still does; do not
"optimise" by copying the original through when it is already small.

The thumbnail is a second object key (`<key>.thumb.webp`) belonging to the same
attachment row, so `routers/files.py:download` matches `object_key OR thumb_key` and
answers with the WebP mime for the latter. A new key derived from an attachment has to be
added to that WHERE clause or it 404s for everyone including the uploader.

`tests/test_thumbnails.py` splits into a pure half that runs anywhere and a half that
needs MinIO and skips loudly without it — `docker compose up -d minio minio-init` before
trusting a green run of the storage tests.

## Quietly is not invisibly: the two delivery paths

Mail and push both swallow their failures on purpose — a dead mail server must not fail
the request that triggered it, and a push service refusing must not take the notify job
down. Until 2026-09-06 neither told anybody afterwards, and both had a way of reporting
success while delivering nothing.

* **`lib/mail.py:send_mail` returns a bool now.** The invite route passes it on as
  `emailed` (null when no address was given), and `forgot-password` answers
  `mailReachable`, which is about the *server* and identical for an address that exists
  and one that does not — the enumeration guard is why it cannot simply say "sent".
  `mail.probe()` opens a connection and says nothing, so it needs no credentials and can
  never send anything by accident; `/api/admin/health` calls it.
* **`lib/webpush.push` replaces the guessing.** It returns `delivered`, `dead` and
  `failed` counts. Before, only `WebPushException` was caught, so a malformed
  `VAPID_PRIVATE_KEY` or a `VAPID_SUBJECT` without `mailto:` raised `VapidException`,
  vanished into `gather(return_exceptions=True)` with no log line, and the test button
  counted it as delivered. `send_push` remains as the dead-ids-only entrance for callers
  that only prune. Every push now carries `timeout=PUSH_TIMEOUT_SEC` — `pywebpush`
  defaults to *no* timeout, and the fan-out runs on `to_thread`, so one unresponsive push
  service used to pin one of the worker's eight threads for good.
* **`jobs/notify.py` guards the focus read.** `presence.focused_channels` runs *after*
  the mention counters have committed; letting a Redis blip raise had arq retry the whole
  job and count every badge twice. It now fails toward notifying, like the `@here`
  presence read forty lines above it.
* **An admin can mint a reset link** (`POST /api/admin/users/{id}/reset-link`, audited as
  `user.reset_link_created`). Before this, `password_resets` was written in exactly one
  place — the self-service route that emails the link — so on a server without working
  mail a forgotten password was permanent, while the README claimed an admin could help.

VAPID keys must be set on **both** the app and the worker: the API serves the public key
and the test button, but the worker does the real fan-out. `docker-compose.prod.yml` sets
them twice for that reason.


## Traps from the MCP endpoint (2026-09-06, ADR 0016)

* **`PUBLIC_ROUTES` is exact; `PUBLIC_PREFIXES` is `startswith`.** `/api/mcp` authenticates
  with its own bearer token and so has to bypass the cookie check — but adding it to
  `PUBLIC_PREFIXES` would have opened every path *beginning* with those characters, and
  the ones next door mint credentials. It is three exact `(method, path)` entries instead.
  Anything under `/api/mcp…` added later needs the same thought.
* **`messages.history()` already answers oldest-first.** Its last act is
  `sorted(..., key=lambda m: m.id)`, whichever direction it paged in. Reversing the list
  on the way out — which looks right, because the SQL says `ORDER BY m.id DESC` — reads a
  channel backwards, and a transcript read backwards still looks like a transcript.
* **`messages.thread()` returns the root *and* the replies.** Fetching the root separately
  and prepending it prints the first message twice.
* **`users` has no `handle` column.** Mentions resolve against `lower(display_name)`
  (`users_display_name_uniq`, partial on `deactivated_at IS NULL`); `handle` belongs to
  `user_groups` and `workspace_handles`. Anything telling a model how to @ somebody has to
  say the display name.
* **The modern MCP revision's mirrored headers have to be *checked*, not merely accepted.**
  `Mcp-Method` and `Mcp-Name` exist so a proxy routing on the header and a server executing
  the body cannot disagree; a server that reads the body and ignores the headers makes the
  guarantee worthless. `routers/mcp.py` compares them — after decoding the `=?base64?…?=`
  sentinel — and answers `-32020` on a mismatch.
* **`from:` has to resolve the same way in both places.** `routers/search.py` accepts an
  exact display name or a prefix that names exactly one person; `services/mcp.py` repeats
  that rule rather than inventing an easier one, because the same query typed in the app
  and at an assistant must not mean two different things. The one deliberate difference is
  the answer to an unresolved name: the app narrows to nothing and says so in `parsed`,
  while the tool raises — an assistant reading an empty result cannot tell a misspelled
  name from a quiet workspace.
* **A tool that says no is not a broken connection.** MCP separates protocol errors from
  tool errors: a missing channel, a spent rate limit or a read-only token is
  `result.isError`, and a JSON-RPC `error` there has the client treat the *server* as
  faulty. Only genuinely malformed requests get JSON-RPC errors.

## Traps from the trust-boundary pass (2026-09-06)

* **`request.client.host` is a value the caller chooses.** The image runs uvicorn with
  `--forwarded-allow-ips "*"`, which makes it read the **leftmost** `X-Forwarded-For`
  entry — and that header is append-only, started by whoever calls. So the login, signup
  and password-reset limits were all bypassable by varying one header, and
  `audit_events.ip` recorded whatever the caller wrote. The wildcard stays, because it is
  also what carries `X-Forwarded-Proto` and therefore HSTS; what changed is that no module
  may read the peer for identity. `lib/caller.client_ip` counts from the *right* using
  `TRUSTED_PROXY_HOPS`, and `test_caller_address.py` fails the build on any `.client.host`
  outside that module. The two ways to misconfigure it are not symmetrical: too low is one
  shared bucket and a useless audit column, too high is the header again — hence a default
  of 0 and an explicit 1 for the nginx→Traefik deployment.
* **A member can mint a bot token for themselves** (`POST /api/agents/mine`), so anything
  the app API will do for a bot, a member can do. `bot_api._resolve_channel` matched
  `kind IN ('public','private')` with no membership clause, which made the *name* an
  existence oracle for private channels — the one thing the 404-not-403 rule exists to
  prevent. `services/mcp.py` had the correct clause and a comment explaining it; the two
  had simply never been compared.
* **A presigned GET serves the stored `Content-Type` unless you pin it.** `mime` comes
  from the uploader (the ticket route validates the *extension*), and an avatar is served
  `inline` to the whole workspace — so `mime: text/html` was stored XSS on the storage
  origin. `presign_download` now sets `ResponseContentType`, echoing only allowlisted image
  types and serving everything else as octet-stream, and `PATCH /api/me` refuses an
  attachment that is not an image.
* **An MCP token is a session that is not in the `sessions` table.** Password reset and
  "sign out everywhere else" deleted rows and closed sockets, and left every assistant
  connection reading. Both now revoke `mcp_tokens` in the same transaction.
* **`initialize` can only agree a handshake version.** `routers/mcp.py` checked the asked
  version against `SUPPORTED_VERSIONS` (modern *and* legacy), so a legacy client politely
  asking for `2026-07-28` was told yes and then 400'd on every request after, because the
  modern path demands a `params._meta` a handshake never sends.

## Trap: an optimistic reaction rolls back to what was true before the click

`store.toggleReaction` writes the new membership straight into the store, then calls the
server, and on failure calls `reacted(...)` again with the value it read *before* the
click. That restore is unconditional: it does not look at what the row says now. So if a
`reaction.added` frame for the same emoji and the same person lands between the optimistic
write and the request's rejection — a retry that succeeded on the server, a second tab, a
socket frame overtaking a slow HTTP response — the rollback undoes a change the server
committed, and the chip is wrong until something refetches the message. Unlike the
transient double-toggle a fast second click causes, this one does not heal on its own:
no further frame is coming for a reaction that is already in the row.

Accepted on 2026-09-16 with the small-motions slice, which specified this revert in so
many words — "on failure it reverts and rethrows so the existing error toast still fires"
— and scoped itself to motion; the race was found in the merge review and ruled out of
the slice rather than fixed in it. The fix, when it is wanted, is for the catch branch to
compare before it reverts: read the row out of the store the way the pre-flight check a
few lines above already does, and revert only if that row still carries the optimistic
value, instead of replaying a value captured a network round trip ago.

## Trap: a serial `pytest` and `pnpm check` share Redis db 15

`tests/workers.py` gives every xdist worker a Redis db of its own by counting *down* from
the configured one — `REDIS_URL` ends `/15`, so `gw0` gets 15, `gw1` 14, and so on — and a
run with no xdist worker id gets no override at all, which means db 15 as well. So a
serial `uv run pytest -q` and a `pnpm check` (whose API half is `pytest -q -n 4`) both
flush and write db 15, and every test wipes Redis at setup. The Postgres halves do not
collide — a serial run is `blob_test` and `gw0` is `blob_test_gw0` — so what this looks
like is not a database error but socket, presence and rate-limit assertions failing in
whichever run lost the race, in ones and twos, differently each time, with both runs
otherwise green when either is run alone.

Found on 2026-09-17 in the Janus console slice, where two agents were working the same
checkout. The rule is one pytest at a time per checkout, whatever the flags; if two are
genuinely wanted, the second needs its own `REDIS_URL` db, not its own `-n`.

## Trap: `torsor guard $(git ls-files '*.py')` cannot see a file you have not staged

CI's intent job is `torsor guard --strict --severity error $(git ls-files '*.py')`, which
is exact there because CI checks out a commit and every file in it is tracked. Run the
same line locally on a branch that adds a module and the new file is simply absent from
the argument list: `git ls-files` reads the index, so an untracked file is guarded by
nothing and the command says PASS. A new service is exactly where a new violation lives —
`services/janus_console.py` was written, guarded green and only actually guarded after the
`git add` — so `git add -A` first, or pass the paths, and treat a PASS on an unstaged
branch as unmeasured rather than clean.

## Trap: two Blob stacks on one host share `blob-agents`, and both called their agent `janus`

The network is named `blob-agents` on purpose — a hosted agent stack deployed beside Blob
joins it by a name it can predict. That also means every Blob stack on the host joins the
*same* network, and Docker's embedded DNS answers a service name with every container that
carries it as an alias on any network the asker shares. With Janus on that network in both
stacks, `janus` resolved to two addresses from inside either app container, a run signed
for one workspace could reach the other workspace's Janus, and that one answered 401
`bad_signature`: right secret, wrong agent (2026-09-18 — Hadley's 02:36:25 UTC run was
rejected by Imba's Janus at 02:36:25.87). The tell is a rejection logged by the *other*
stack's container while this stack's logged nothing.

The Janus service is on `default` only now — the stack's own network, where the name
cannot collide. Anything added to `docker-compose.prod.yml` that a second stack would also
run under the same service name needs the same care: the shared network is for reaching
agents *outside* the stack, never for a service the stack itself owns.

## Traps from the agentic review (2026-10-06): a run that did not end

The review behind `docs/superpowers/specs/2026-10-05-agentic-review.md` found the run path
able to leave a row `running` for hours, three different ways, and a decision that could
never be answered. Each is fixed and pinned; the shapes are worth knowing because each one
reads as correct in isolation.

* **arq's worker-wide `job_timeout` applied to agent runs, and sat below their wall.**
  300 seconds against `AGUI_MAX_RUN_SEC=600`: arq cancelled every run past five minutes
  with its answer unposted. `agui_run` is registered through `arq.func` with its own
  ceiling (`agui_run_timeout_sec`, the wall plus slack) and `max_tries=1` — arq *retries*
  a job it cancelled, which for a run means asking the agent again. Any job whose own
  clock is a setting needs its arq ceiling derived from that setting, not shared.
* **`asyncio.wait` does not cancel what it waits on.** Cancelling the job left the stream
  task talking to the agent for nobody and the Stop watcher polling a closed pubsub once a
  second for the life of the process. `_stream` cancels both on the way out. And
  `await task` raising `CancelledError` is ambiguous — the awaited task was cancelled (the
  Stop button) or *this* one is being cancelled; `Task.cancelling()` tells them apart, and
  swallowing the second kind un-cancels a job arq is trying to stop.
* **A Redis claim that doubles as an ownership check must outlive what it guards.** The
  socket's run claim is the `SET NX` de-duplication *and* what `owns_run` reads on every
  event frame. It expired at a fixed 300s, so a long socket run's later events were
  dropped in silence. `gateway.claim_ttl_sec()` follows `AGUI_MAX_RUN_SEC`.
* **Silent exits from a stream read as success.** The socket's idle and wall exits just
  returned, so half an answer was recorded `succeeded`; a publish that reached nobody
  waited out 150 seconds. `stream_events` now raises `RunTimedOutError` and
  `AgentNotConnectedError` (the publish's receiver count is the tell). A generator that
  can end for different reasons has to say which.
* **A row written before the work needs something that always closes it.** `run_one` had
  no exception boundary after `_start`, and `gather(return_exceptions=True)` discarded
  what escaped unlogged. `_drive` runs inside a handler that marks the row `failed`
  (`STOPPED_MID_RUN` on cancellation, under `asyncio.shield`; `FAILED_INSIDE_BLOB`
  otherwise) unless `_finish` already did.
* **The run row is the ledger, not the agent's message ids.** Posts were keyed on the
  agent's own `messageId`, which most frameworks mint afresh per run, so a second delivery
  of the job posted the answer twice — and an agent reusing an id had its second message
  dropped by the unique index. `agent_runs.start` refuses a second run for the same
  trigger, agent and parent under a transaction advisory lock; posts are keyed
  `agui:{run_id}:{ordinal}`.
* **A resume is not a hop.** It keeps the depth of the run that asked, and at depth > 0
  `admit` ran: it drops the agent whose reply caused a hop as "mentioned itself" — which
  for a resume is the one agent being resumed — and the chain's quarter-hour clock refused
  an answer that took longer. Resumes skip `admit`.
* **Refusing a message's start must refuse its deltas.** `Fold` ignored a
  `TEXT_MESSAGE_START` under a `user`/`system` role, and the first `CONTENT` reopened it
  through the tolerant `setdefault`, posting the quote as the bot's words. Tolerance and
  refusal in the same reducer need an explicit ignore set.
* **A state fold that patches must start from the state it was sent.** `STATE_DELTA`
  patches what the agent was given; a fold starting at `None` failed the first patch and
  lost the memory. And a run that says nothing about state must not write back what it
  was given (`Fold.state_touched`).
* **An action-id prefix that routes must be reserved where apps write.** `/api/interactions`
  hands any press whose id starts `agent_answer:` to the run it names, and only checked
  that the id was on *some* visible message. An app could post a lookalike of another
  agent's decision. `validate_blocks` refuses the prefix from apps, and `answer` requires
  the pressed message to be the run's `decision_message_id`.
* **`pnpm openapi` empties `packages/shared/openapi.json` when the dump fails.** The shell
  redirect truncates the file before Python starts, and the dump needs `DATABASE_URL` and
  `SESSION_SECRET` — absent on a checkout with no `.env`. `git checkout` the file, then
  run it with both set (any values do; nothing connects).

Four smaller holes the review reported, fixed with them:

* **Delivery checked the subscription, never the grant.** `decline_scopes` removed the
  grant and kept `plugins.events`, so an app refused `messages:read` went on receiving
  `message.created`. `events.emit` now requires the event's scope (`EVENT_SCOPES`) in
  `plugin_grants`, and declining prunes the subscriptions that stood on the scope.
* **An agent's loans outlived its owner.** `set_owner` changed the owner and left
  `agent_delegations` live, so the agent kept answering whoever the *previous* owner had
  lent it to. A real change of owner revokes them.
* **The seeded slug could be squatted.** A member naming their own agent "Janus" before
  the seeder reached the workspace took `janus`, and the seeder — which will not adopt a
  row that is somebody's — skipped that workspace for good. `my_agents.free_slug` treats
  `seeded.AGENT_SLUG` as always taken.
* **A WebSocket handshake is a GET, so the HTTP origin check never saw it.** `SameSite=Lax`
  keeps the cookie off a cross-site socket but not off a same-site one — a sibling
  subdomain, which is where hosted agents live — and one of the cookie sockets is a root
  terminal. `SessionMiddleware` treats a socket from a foreign origin as signed out.

On the client, the same review found run state that only moved forward on the server:
a fetched list merged over live frames could put a finished run back to `running`, and a
reconnect never refetched runs. `lib/agentRuns.ts` folds by progress (a view never
replaces one further along), and `resync` calls `reloadRuns`, which may settle only runs
it held as running *before* the request — one that starts while it is out is absent for a
different reason.

## AG-UI 1.0 (2026-10-07): a version is learned, never assumed

AG-UI froze at 1.0 on 2026-09-30, compatible on the event side and not quite on the input
side: the Python SDK refused unknown input members until 0.1.10 (`extra="forbid"` in
0.1.9, `"allow"` from 0.1.10 — checked against the published wheels), so
`protocolVersion`, or a list of content parts where text was expected, is a 422 from an
older agent — the failure that reads exactly like the agent being down. The spec's own
rule is that an agent states its version in `RUN_STARTED.protocolVersion` and a client
omits the field for a peer it knows predates it. So `plugins.agui_version` holds what the
agent last declared (migration 0046), `agui.speaks()` compares MAJOR.MINOR numerically,
and `run_one` sends `protocolVersion` and the files as parts (`jobs/agui_input.py`) only
when it says yes. **Do not send a new input member to every agent because the spec added
it** — gate it on the declared version the same way.

Two shapes changed under the card, both caught by the conformance oracle
(`tests/test_agui_conformance.py`, which builds every event the SDK defines): an
activity is a `content` object patched by `ACTIVITY_DELTA`, not a top-level string, and a
tool result may be a list of parts. A new member of the SDK's `EventType` fails
`test_every_event_the_protocol_defines_is_covered` until it has an entry — that is the
intended way to hear about the next revision.

## Blob's tools for agents (ADR 0022, 2026-10-07): the loop and its traps

`jobs/agui_tools.py` offers the MCP catalogue's tools over AG-UI as client-executed tools,
and `jobs/agui_outcome._drive` is the loop: stream, run the calls the agent left
(`Fold.client_calls` — calls to an offered tool with no `TOOL_CALL_RESULT` from the agent
itself), continue with the results, until it answers, stops to ask, waits on a write, or
a bound ends it. Things to know before changing it:

* **Every call in the agent's turn needs a result.** A model refuses a history where a
  `toolCalls` entry has no matching `tool` message, so calls past the per-round cap, and
  calls queued behind a write that is waiting for approval, are answered "Not run: …"
  rather than dropped.
* **A tool resume is not an AG-UI resume.** The person's Approve resumes Blob's own
  question, so `Chain.tool_resume` carries the write and the exchange, and the agent is
  sent no `resume` entries — it never asked anything. `Chain.resuming` covers both kinds;
  the hop budget skips both (a resume is the person, not a hop).
* **The run row spans the rounds.** One ledger entry, one card, one Stop, one budget
  charge. Posts in a later round are keyed `agui:{run}:{round}:{ordinal}`, because each
  round's fold numbers its posts from one.
* **`McpCaller.room_channel_id` is back** (removed with the built-in agent in 9c75263b).
  It is set for an agent anywhere but its own two-member DM with the person, and a
  person's own assistant over `/api/mcp` never sets it. The search statement takes it as
  `audience_channel_id`, inside the statement, so totals and paging stay honest.
* **A write is checked before it is asked about, and again before it is made.**
  `prepare_write` answers the agent at once for a post that could never succeed;
  `run_write` re-checks access, because the approval can come a day later.
* **`error` on a tool message is 1.0-only.** Older parsers refuse unknown members, so the
  error is always in the text and only added as a field for an agent that speaks 1.0.

## Tasks handed to agents (ADR 0023, 2026-10-07): the hand-off and its traps

`services/task_dispatch.py` turns "assigned to an agent" into a message: a hand-off from
the assigner, in the task's thread, mentioning the agent. The run is an ordinary mention
from there on. Things to know before changing it:

* **`dispatch_message_id` is the chain id.** The hand-off roots the chain (`Chain.root`
  takes the trigger's own id, even for a thread reply), so a run finds its task by
  `chain_id` — the first run and every resume after a question. A hop by another agent
  is on the same chain and is filtered out by the assignee, not by the chain.
* **Settle only what is still in progress, with that agent, on that hand-off.** The
  condition is the whole point: a person who closed or reassigned the task while the
  agent worked must not be overwritten when the run finishes behind them.
  `update_task` clears `dispatch_message_id` when the assignee changes, in the same
  UPDATE — its right-hand side reads the old row.
* **Every way a run ends settles, not only `_finish`.** `refuse` (budget, agents off),
  `_abandon` (restart, a fault inside Blob), the silent path (the bot can no longer post),
  and `expire_agent_decisions` (a question nobody answered) each call `settle`. Miss one
  and a task sits "in progress" for an agent that will never answer.
* **`messages.send(mention_user_ids=…)` skips the body parse.** The hand-off's mentions
  are set outright, so a name in a task's title cannot notify anyone or start a second
  agent. Anything else composed on someone's behalf that wants the parse must not pass
  it.
* **Two saves dispatch, and no others.** A change of hands to an agent, and an agent's
  task moved back to in progress from to do or blocked (the retry — the route cannot clear
  an assignee, so it is the only way back from blocked). Never from done or cancelled.
  The client sends the current assignee back on every save; treating that as a hand-off
  would re-run the agent on a priority change.
* **The save decides under a row lock** (`get_task(..., for_update=True)`). Without it two
  retries that read the same blocked row both handed the task over. A test that fires two
  requests with `gather` does not catch this here — the second one happened to read after
  the first committed — so `test_a_retry_decides_from_the_task_as_it_stands…` holds the
  lock itself and moves the task underneath the request.
* **The card sends only what was touched** (`ThreadTasks.tsx`, `taskEdits`). It used to
  freeze every field the moment one was edited, and a save sent the frozen status back:
  an agent finished, a priority change reopened the task and set the agent going again.

## Watching a run (agentic phase 4, 2026-10-07): what bites

* **Never select `s.agentRuns` whole in a view.** A running card's snapshot replaces its
  run object up to four times a second. Lists take ids (`lib/useRuns.ts` —
  `useRunIdsByMessage`, `useRunIds`, `useBusyAgentNames`, all `useShallow` over flat
  strings) and cards subscribe by id (`AgentRunCardById`). The run frames themselves fold
  in `lib/agentRuns.ts:applyRunEvent`, which returns the same object when nothing changed.
* **The card's `textTail` is a draft, never a record.** `CardFold.snapshot(final=True)` is
  what the row keeps, without it; `posted()` clears it after a round's answers are posted,
  and the job sends the card once more because the stream that would have has ended. A
  quoted message (a non-assistant `role`) is never drafted — the same rule `agui.Fold`
  applies to what is posted.
* **The run view selects `interrupt -> 'items'`, never `interrupt`.** A tool approval keeps
  the whole exchange beside the question (up to 200 KB); forty runs on Home would carry
  forty of them.
* **A choice is answered by its place, and the agent gets the declared value.** The run
  view sends labels only; `POST /api/agent-runs/{id}/answer` takes `choice` (an index) or
  `value` (words), exactly one, and refuses words for a question that offered choices.
* **The decision prompt mentions its asker by id** (`post_as_bot(mention_user_ids=…)`), so
  it notifies them; the body names them too, for the room.
* **The admin run log withholds a run's card where the admin cannot see the room.** It
  lists every run — where, who asked, how it ended, as the console's channel list names
  every room — but the card carries tool calls' arguments and results, the room's own
  words. `list_for_plugin` takes the viewer and blanks `card` outside public rooms and
  rooms they are in (review of phase 4).
* **Run history is keyset on the run id** (UUIDv7) with migration 0049's
  `(channel_id, id)` and `(plugin_id, id)` indexes. There was no index on a run's channel
  before; the conversation's load read through the workspace's.

## Whose memory (ADR 0024, migration 0050): what bites

* **The key has a nullable part.** `agent_state` is unique on (plugin, thread_key,
  person) `NULLS NOT DISTINCT`, so the conversation's memory (person NULL) is one row.
  The upsert's `ON CONFLICT (plugin_id, thread_key, person_id)` infers that index; a
  plain unique index would let two NULL-person rows in and the conflict never fire. Reads
  compare with `person_id IS NOT DISTINCT FROM cast(:person AS uuid)`, cast because
  asyncpg cannot type a bare parameter in that position.
* **`Listener.memory_of` decides whose, not whether.** None for the workspace's agent, the
  person for an owned one — owner and borrowers alike. There is no run without memory
  any more; a test asserting a borrowed run gets `state: None` holds only for its first
  run.
* **An admin's list is filtered to rooms they can see**, inside the statement; clearing
  all of an agent's conversation memories is not, and says nothing of what it cleared.
  A person's own memory never appears to an admin — and neither does any memory of an
  agent somebody owns, person or not: migration 0050 set each owned agent's existing rows
  to its owner, and the admin's list and clear skip owned agents outright, because a row
  of one with no person on it is not the room's (review of phase 5).
* **`thread_key` still is not a foreign key** — it names a channel or a thread root.
  `channel_id` is the real one, and the migration deleted rows whose conversation was
  already gone.

## MCP, second pass (2026-10-08): what bites

* **`text()` reads a colon followed by a word as a parameter — inside string literals too.**
  `'agui:' || :id || ':interrupt'` bound `:interrupt` as `$2` and failed at runtime. Bind
  the whole pattern from Python instead (`agent_runs.answer_of`). `':%'` is safe only
  because `%` is not a word character.
* **2026-07-28 results must say `resultType: "complete"`**, and `tools/list` and
  `server/discover` must carry `ttlMs` and `cacheScope`. Only the modern path adds them
  (`routers/mcp.py:_modern`); a legacy client's results are untouched. `tools/list` is
  `private` because it is filtered by the token's scopes; discovery is `public`.
* **The new person-only tools refuse a room-bound caller** (`_person_only`). Agents are
  never offered them (`jobs/agui_tools` lists what is), but `inbox` and `list_threads` read
  the person's own state and must not answer an agent in a room even if asked.
* **A followed thread in a room the person left is filtered out** (`_visible_channels`):
  `thread_subscriptions` outlives membership. The test proves the thread was listed while
  they were in the room first, or it passes for the wrong reason.
* **Stopping a run is one service** (`services/agent_run_control.stop`), shared by the
  card's Stop and `stop_run`. A rule changed in one place only is how the two drift.

## Observability (ADR 0025, 2026-10-08): what bites

* **Counters live in Redis, not in the process.** Runs are counted in the worker and MCP
  calls in an API process, and `/metrics` is served by whichever API process the scrape
  reaches. An in-memory counter there would answer for its own process only. Everything
  counts into the one hash `metrics:v1` (`lib/metrics.py`).
* **A metric write is built inside its guard.** A write is "never raises", and an
  exception thrown while the client call is *built*, before there is anything to await,
  escaped the first version. `_bounded` takes a callable, not an awaitable, for that reason.
* **A histogram writes every bucket on every observation**, adding 0 where the value does
  not fit. A series missing its lower buckets reads as having no data there, not as zero.
  The test needs a slow value to prove it: a fast one fills every bucket anyway.
* **No OTLP endpoint means nothing touches the wire.** OpenTelemetry's no-op tracer still
  propagates an *incoming* context, so `inject` and `extract` are gated on
  `telemetry._configured`, not on whether a span records. `extract` takes only string
  `traceparent`/`tracestate`: the SDK's parser raises `TypeError` on a number from
  `params._meta`.
* **`.env` does not reach the SDK.** pydantic-settings reads `.env` into `Settings`, and
  the SDK reads `os.environ`. `OTEL_EXPORTER_OTLP_ENDPOINT` and `_HEADERS` are declared on
  `Settings`, and `configure` copies them into the environment when it has none.
* **`trace.set_tracer_provider` works once per process.** The tests install one in-memory
  provider for the whole session (`_install_provider`) and switch tracing per test with
  `telemetry._configured`. The flags in a `traceparent` read `03`, not `01`: SDK 1.45 sets
  W3C Level 2's "random" bit. Compare against the span's own `trace_flags`.
* **A run's events follow the card's privacy rules.** Reasoning loses its words unless the
  agent's row shows reasoning, and an admin reads the events only where they can see the
  room. A run that broke inside Blob keeps its events too: `_abandon` stores the trail,
  because a broken run is the one an operator most wants to read.
* **`recent_errors.read` caps what it returns at ten**, and that hid a writer that kept
  everything. The test reads `jsonb_array_length` off the column itself.
* **FastAPI traces requests itself since 0.162.** Once any tracer provider exists — and
  `configure` sets one whenever `OTEL_EXPORTER_OTLP_ENDPOINT` is — its native telemetry
  wraps every request in a second SERVER span beside `RequestMetricsMiddleware`'s, with
  `url.path` and `url.query` on it: a search term in a trace. `create_app` switches all of
  it off (`FastAPI(telemetry={...})`), and the server-span test checks every finished span
  for `url.*`. A FastAPI release that adds another switch belongs in that dict.

## Ratchets (agentic review phase 8, 2026-10-08): what moved and why

* **A foreign key with no index makes every delete of its target a table scan.** The
  nightly sweep deletes month-old runs, and each one made Postgres look for runs naming it
  as `parent_run_id` and artifacts naming it as `run_id`. With 40,000 runs, removing 8,000
  took 56 seconds inside one transaction; with `agent_runs_parent` and
  `work_artifacts_run` (migration 0053) it takes 0.3. A new nullable FK into a table
  that gets swept needs its index in the same migration. Messages are never hard-deleted
  by the app, so the FKs *into* `messages` from `agent_runs` were measured as not worth it.
* **The two listener queries are one select and one filter** (`jobs/agui_admission.py`:
  `_LISTENER_SELECT`, `_ANSWERS`, `_listener`). A rule about which agent may answer goes
  in `_ANSWERS`, so a mention and a DM cannot disagree about it again.
* **Every signed request takes its headers from `signing.signed_headers`** — webhook
  deliveries, slash commands and AG-UI runs. `tools/agent_bridge.py` keeps its own copy on
  purpose: the console serves that file as a standalone script.
* **A run's `agent_run.started` frame is the service's view** (`agent_runs.view_of`),
  read inside the transaction that wrote the row — a refused run and a starting one alike.
  The hand-built dicts it replaced had already drifted: no `tokens`, `seen` or `decision`.
* **`routers/plugins.py` is three routers on one prefix**: what an app is
  (`plugins.py`), what an agent is told and may do (`plugin_controls.py`), and what it did
  (`plugin_logs.py`). `plugins.py` is included first because it declares the literal
  paths (`/bridge`, `/catalog`, `/activity`) that a `/{plugin_id}` route would swallow.
  `plugins/registry.py` split the same way: the setters behind the controls are
  `plugins/agent_settings.py`, and the delivery log's reads are in `plugins/delivery.py`
  beside the outbox they list.
* **There is no `local` runtime.** ADR 0009's loader was never built; migration 0053
  takes it out of `plugins_runtime_check` (and `builtin` out of
  `agent_runs_transport_check`, empty since 0041). A row put there by hand stops the
  migration with a sentence rather than a constraint error.
* **Columns written and never read were each decided.** `plugin_secrets.rotated_at` and
  `bot_tokens.last_used_at` are now on the app's card (`registry.credential_times`);
  `plugin_grants.granted_by/at`, `agent_delegations.granted_by` and
  `scheduled_messages.sent_message_id` are kept as records and say so in `db/models.py`.
  A reviewer finding them again should read those comments before proposing a drop.
* **`sourceRatchets.test.ts` counts whole-map `agentRuns` selectors** (zero) and scans of
  the map (four). A component that needs runs takes them from `lib/useRuns.ts`.

## Connecting an agent (2026-12-15): what trying it on a real Mac found

* **A refused bot token arrives as close code 1008, never as an HTTP status.** `/ws/agent`
  accepts and then authenticates, so a client that only looks for a 401 on the upgrade treats a
  dead token as a dropped connection and retries it for ever.
* **The Python from python.org trusts no certificate** until its "Install Certificates" script
  is run. `httpx` brings `certifi` and `websockets` does not use it, so the bridge failed there
  on every server while everything tested with `uv` or Homebrew passed.
* **The bridge runs on other people's Python**, 3.9 on a Mac. `test_connect_script.py` parses it
  as 3.9; nothing in it may be evaluated that 3.9 cannot (`str | None` outside an annotation).
* **A bot made while people are looking has to be announced** (`services/users.announce`): a
  client learns who is here when it loads and draws an unknown id as "Someone".
* **`agent_bridge.py` ends up inside a shell heredoc** (`tools/connect_script.py`), so it must
  never hold the line `BLOB_AGENT_BRIDGE_END`.

## Connecting and inviting an agent (2026-12-16): what a trial in the app found

* **One import can split the first load's chunk.** `AgentRunCard` is drawn by the consoles too;
  importing the connect window's opener there (`useConnectAgent`) took Dialog, Icon and the `cn`
  tables out of the entry chunk into chunks of their own, and the first load grew 3 KB for a
  button of 0.2. Handed in as a prop by `MessageList`, it costs what it weighs.
* **A run's row is the room's.** Anything on it is broadcast to the channel, so it can never say
  whose agent it is; the asker's client asks `api.agents.mine()` instead.
* **`agui_run` leases a message for five minutes**, and a mention of an absent agent takes that
  lease and leaves no run. A second go for agents added since needs a lease of its own (`late`).
