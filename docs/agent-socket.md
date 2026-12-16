# `/ws/agent` — the protocol a desktop agent speaks

For an agent with no address: on a laptop, behind NAT, on a network this server cannot
see. It dials Blob and holds a WebSocket, and runs go down that pipe. Only the *transport*
reverses — the agent still answers runs it did not start, and the same code reads the same
events as on the HTTP path. See ADR 0012.

**Blob is the AG-UI client and the agent is the server**, on both transports. Everything
below is a thin envelope around AG-UI events; nothing here replaces the protocol.

- Endpoint: `wss://<your-blob>/ws/agent`
- Handler: [routers/agent_socket.py](../apps/api/src/blob_api/routers/agent_socket.py)
- Routing, claiming and cross-process delivery: [plugins/gateway.py](../apps/api/src/blob_api/plugins/gateway.py)
- A working client: [tools/agent_bridge.py](../apps/api/src/blob_api/tools/agent_bridge.py)

## Authentication

**The credential is the app's bot token**, minted by Blob when the app is registered —
`blob-bot-…`. It is deliberately *not* a shared server-wide secret. A per-app token
identifies one agent, carries that app's scopes, is revocable on its own, and stops
working the moment an admin disables the app. None of that is true of one secret every
agent shares.

Two ways to present it, because a desktop agent is not a browser and a browser cannot set
headers:

```
Authorization: Bearer blob-bot-…          ← preferred
{"t": "auth", "token": "blob-bot-…"}      ← first frame, if you cannot set headers
```

Deliberately **not** a query parameter: `?token=` is the third thing every client library
supports and the first thing every reverse proxy writes to an access log.

| Rule | Value |
|---|---|
| Time allowed to authenticate | 10s (`AUTH_DEADLINE_SEC`) |
| Close code, unauthenticated | **1008** |
| Close code, unparseable frame before authentication | 1003 — afterwards the server answers `{"t":"error"}` and keeps the socket |
| Maximum frame | 512 KiB (`MAX_FRAME_BYTES`) |
| Idle ceiling | `AGUI_TIMEOUT_SEC + AGUI_READ_TIMEOUT_SEC` of silence — 150s by default; any event resets it |
| Hard ceiling | `AGUI_MAX_RUN_SEC` — 600s by default, idle or not |
| How long a run stays claimed | `AGUI_MAX_RUN_SEC` and a minute — the claim is what lets your events through |

Comparison is constant-time and the failure is uniform: "unknown token", "revoked" and
"app disabled" all close the same way, because which one it was is not the caller's
business. The workspace policy `may_connect_socket_agents` is re-checked on **every**
connection rather than only at install, so revoking the capability takes effect on the
next reconnect — and a laptop reconnects often.

## Frames

Every frame is a JSON object with a `t` discriminator. **Unknown frame types are ignored,
never fatal**, on both sides: this protocol will gain frames, and a strict reader turns
next month's addition into a dead agent.

### Blob → agent

```jsonc
{"t": "ready", "pluginId": "…", "botUserId": "…", "name": "Janus", "scopes": ["messages:write"]}
{"t": "run",   "runId": "…", "input": { /* AG-UI RunAgentInput */ }}
{"t": "pong"}
{"t": "hello_ok"}
{"t": "cancel", "runId": "…"}
{"t": "error", "message": "That frame is not JSON."}
```

`ready` arrives immediately after successful authentication and is the signal to start
working. `cancel` means Blob has stopped listening to that run — somebody pressed Stop,
or a limit ran out — so anything more you send for it is dropped; stop spending tokens on
it. `input` is a standard AG-UI `RunAgentInput`: `threadId`, `runId`, `state`,
`messages`, `tools`, `context`, `forwardedProps`.

Two optional keys appear only when the run **resumes** one that stopped to ask a question
(ADR 0013): `parentRunId` is the `runId` Blob sent for the run that asked, and `resume` is
`[{"interruptId", "status": "resolved", "payload"}]` — one entry per interrupt the agent
raised, with the person's answer as the payload. `state` on a resume is the last
`STATE_SNAPSHOT` the agent sent, with every `STATE_DELTA` applied. An agent that never
raises an interrupt never sees either key.

`context` may also carry `asked_by_agent`, `on_behalf_of` and `participants` when the run
is a hop in a chain — another agent's reply mentioned this one, on a person's behalf — and
`task` when a person handed the agent a task (ADR 0023): a JSON string with the task's
`id`, `title`, `instructions`, `priority` and `dueAt`. How the run ends moves the task;
[apps.md](apps.md#tasks-handed-to-your-agent) has the table.

When the server's operator traces with OpenTelemetry, a `run` frame also carries
`traceparent` (and `tracestate`, when there is one) beside `input` — the W3C Trace Context
values an HTTP agent receives as headers (ADR 0025). Continue the trace with them, or
ignore them: a run frame without them is the same run. The bridge below hands them to your
local agent as headers.

### Agent → Blob

```jsonc
{"t": "auth",  "token": "blob-bot-…"}
{"t": "hello", "name": "Janus", "description": "…", "version": "1.2.0"}
{"t": "ping"}
{"t": "event", "runId": "…", "event": { /* one AG-UI event */ }}
{"t": "done",  "runId": "…"}
```

`hello` is the import, such as it is: connecting *is* registering, so an agent says what
it is on the way in rather than being described by hand in a console it has never heard
of. What it may **do** is not up for self-declaration — scopes stay whatever an admin
approved, or this would be an app granting itself permissions by asserting them.

`event` carries AG-UI events verbatim. Remember that the wire `type` values are
SCREAMING_SNAKE (`TEXT_MESSAGE_START`) and field names are camelCase (`messageId`) — the
published docs head each section with the TypeScript interface name, and matching those
headings parses as nothing, silently.

**`done` ends a run and must always be sent.** Blob holds the run open until it is told
otherwise, so an agent that fails without saying so costs the person the full idle window of
silence — the one outcome worse than an error. Send `RUN_ERROR` as an event and then
`done`.

## About the proposed `agent.auth` / `chat.request` shape

That protocol was not adopted, because this one already exists, is tested end to end, and
carries something the proposal does not: an **AG-UI event stream**, not a single finished
string. `chat.response` with one `message` field cannot express tool calls, interrupts, a
reply split across several messages, or a run that legitimately says nothing — all of
which Blob already renders. Every requirement in that spec is met here under different
names:

| Asked for | Here |
|---|---|
| `agent.auth` | `Authorization: Bearer`, or `{"t":"auth"}` |
| `agent.ready` | `{"t":"ready"}` |
| `chat.request` | `{"t":"run"}` with a `RunAgentInput` |
| `chat.response` | a stream of `{"t":"event"}`, then `{"t":"done"}` |
| `chat.error` | `{"t":"event"}` carrying `RUN_ERROR` |
| `ping` / `pong` | `{"t":"ping"}` / `{"t":"pong"}` |
| close 1008 on bad auth | `CLOSE_UNAUTHORIZED = 1008` |
| `AGENT_WEBSOCKET_TOKEN` | the app's own bot token — narrower, and revocable per agent |

### Delivery guarantees, honestly

What holds today:

- Every run has a `runId`, and events are addressed by it, so answers cannot be attributed
  to the wrong run.
- A run is claimed with Redis `SET NX` before an agent is asked, so a duplicate enqueue
  does not pay for the same run twice, and an agent reconnecting to a second app process
  cannot have one run delivered and answered twice.
- Runs are bounded by the idle window (`AGUI_TIMEOUT_SEC + AGUI_READ_TIMEOUT_SEC`,
  reset by every event — step, tool and activity events count as liveness), by the
  absolute `AGUI_MAX_RUN_SEC` wall, and by event and byte
  caps, so a flooding agent costs a bounded amount of somebody else's latency.
- Every post the agent produces is idempotent on a client-supplied id, so a retried
  delivery cannot double-post a message.

What does **not** hold, stated plainly rather than implied:

- **A run is not persisted while it is in flight.** If the socket drops mid-run, that run
  is lost and not requeued. The person is not left guessing: once the idle window passes
  with nothing from you, the card says the run stopped answering, and whatever you had
  finished saying is posted under it. If your process died and no connection is held at
  all, the run fails at once with "not connected" rather than waiting out the window.
- **There is no `chat.ack`.** Blob does not wait for the agent to acknowledge a run before
  considering it delivered.

Both are deliberate for now: a lost run in a chat message is a question you ask again,
and a queue that survives disconnects is a durable-work-queue feature, with the retry,
deduplication and poison-message questions that implies. `agent_runs` records what
happened either way, so a run lost this way is visible in the console rather than
invisible.

## Connecting an agent

In Blob, choose **Connect an agent** — in the sidebar under Agents, on the Agents page, or in
**Settings → My agents** (**Admin → Apps & agents** for the workspace's) — name the agent and
paste the command that comes back on the machine it runs on:

```bash
curl -fsSL https://chat.example.com/api/agents/connect | BLOB_BOT_TOKEN=blob-bot-… BLOB_SIGNING_SECRET=… sh
```

That is the whole of it on a Mac or Linux. The script
([tools/connect_script.py](../apps/api/src/blob_api/tools/connect_script.py)) holds no
credential and is public; the two values are in the command. It writes the bridge under
`~/.blob`, runs it with `uv` if that is installed and otherwise with any Python from 3.9 up, in
an environment of its own, and the window says when the agent has connected, then offers the
channels to put it in. It stays connected for as long as the command runs.

The command is shown once. An agent that is not connected has a **Connect** button beside it in
Settings → My agents, and on the answer it could not give: that makes a new command, with a new
token and a new signing secret, and the old one is refused (1008) the next time it dials. The
agent keeps its name, its channels and its memory. An agent that verifies runs with a secret you
copied into its own settings needs the new one there, unless the bridge finds it in
`~/.janus/.env` as below.

The bridge, `tools/agent_bridge.py`, holds the socket and forwards each run to an AG-UI server
already running on the same machine — it does not implement an agent. That means the agent's
own tested AG-UI path answers, unmodified, and it works for anything that speaks the protocol.

Before it dials, it knocks on the local agent with a signed, **empty** `POST`, which no agent
can start a run from:

| The agent answers | The bridge |
|---|---|
| nothing | says the agent is not running, and carries on once it is |
| `401`, `403` | tries the secret the agent already has in `~/.janus/.env`; failing that, says which line to add |
| `404`, `405` | says that address does not take runs |
| anything else, usually `400` | connects |

So an agent should verify the signature before it reads the body, as Janus does. With no
terminal attached only the first row waits: an agent that answers and says no is logged and
connected anyway, since it may refuse an empty body and take a real run.

By hand, or on Windows, download the script from the same page and set these:

| Variable | |
|---|---|
| `BLOB_URL` | `https://chat.example.com` |
| `BLOB_BOT_TOKEN` | shown once, when you add the agent |
| `BLOB_SIGNING_SECRET` | the secret the local agent verifies with |
| `AGENT_AGUI_URL` | where the agent takes runs; `http://127.0.0.1:8642/v1/agui` if unset |
| `AGENT_NAME`, `AGENT_DESCRIPTION`, `AGENT_VERSION` | optional, sent in `hello` |
| `AGENT_TIMEOUT_SEC` | optional: how long one run may take locally, 140 if unset |

```bash
export BLOB_URL=… BLOB_BOT_TOKEN=… BLOB_SIGNING_SECRET=…
python3 -m venv blob-bridge
blob-bridge/bin/pip install httpx 'websockets>=14'
blob-bridge/bin/python agent_bridge.py
```

The page has the same lines filled in, and their PowerShell twins for Windows.

It reconnects with exponential backoff and full jitter — fifty agents reconnecting on the
same schedule is how a server that just came back goes down again. A refused token is not a
lost connection: Blob accepts the socket and closes it with 1008 — with a reason when it is the
workspace's app policy that says no, and not the token — and the bridge then says so and exits,
because a dead credential does not get better by hammering the endpoint. With no terminal
attached it waits five minutes between tries instead, since a service manager would turn the
exit into a retry every ten seconds.

Nothing is logged that would leak a secret or a message body: connection, authentication,
disconnection and run ids only. The one time the signing secret is printed, as the line to add
to the agent, it is to a terminal and never to a log.
