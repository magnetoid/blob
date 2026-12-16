---
type: decision
status: accepted
tags: [adr, plugins, agents, protocol, realtime]
links: [0011-agui-is-an-inbound-transport, 0010-agents-deploy-as-containers, 0004-persist-then-broadcast, 0005-bots-are-real-users]
rules: []
---

# ADR 0012: An agent with no address may dial in and hold the connection

## Context
[[0011-agui-is-an-inbound-transport]] settled that **Blob is the AG-UI client and the
agent is the server**, and the reasoning still holds: every framework ships an AG-UI
server, none ships a client that pushes into somebody else's inbox, and being the client
is what makes "your existing agent already works" true.

It assumes the agent has an address. `external` means "here is a URL, call it";
[[0010-agents-deploy-as-containers]] means "here is a repository, and the runner will
produce a URL". Both assume something Blob can route to.

The case people keep asking for has no address at all: the agent runs on their own
machine. No public hostname, no certificate, no route in through their router. Every
answer that keeps Blob dialling requires the operator to run something else forever — a
Cloudflare tunnel, ngrok, a port forward — and to keep it running for the agent to stay
reachable. For a self-hosted product whose point is that the deployment a team runs is the
whole product, "install a second network product first" is a bad first step.

## Decision
A fourth runtime, `socket`. The agent opens a WebSocket to `/ws/agent`, authenticates
with its bot token, and holds it. Runs are written down that connection and its AG-UI
events come back up.

**This reverses who dials, and nothing else.** The agent still answers runs it did not
initiate; Blob still drives; the events are the same AG-UI events, folded by the same
`Fold` over the same rules. `plugins/agui.py` is a pure function of events precisely so a
second transport costs a reader and no semantics. 0011 is qualified, not overturned: it is
a decision about *who is the client of the protocol*, and Blob still is.

**A socket agent declares no URL, and one is refused.** Two answers to "where is it" is
worse than one, and the live connection is authoritative.

**Connecting is registering.** An admin registers the agent in the console and gets a
token; the agent announces its name, description and version when it connects. That is
the whole of "importing" a desktop agent — it says what it is rather than being described
by hand in a console it has never heard of.

**What it may do is not self-declared.** `hello` carries identity, never scopes. An agent
that could widen its own grants by asserting them on connect would make the consent
screen decorative; scope changes go through the same `needs_review` path an app update
does.

**Liveness lives in Redis, not in a column.** A TTL key the holder refreshes. A row
saying "connected" outlives the process that wrote it and then lies; a key that stops
being refreshed stops existing.

## Consequences
- **The process holding the socket is not the process running the job.** Mentions are
  handled by the arq worker; sockets are held by an API process. Every run therefore
  crosses processes through Redis, the same way `realtime/hub.py` does it, and a second
  container still needs no code change.
- **Pub/sub is fan-out, so a run can reach two holders.** An agent reconnecting to a
  second process while the first still believes it has the socket would otherwise be
  asked twice and answer twice. The holder claims the run id with `SET NX` before writing
  anything — the same claim `jobs/agui.py` already takes on a message.
- **Subscribing happens before publishing.** An agent can answer in single-digit
  milliseconds; publishing first sends the opening events to a channel nobody is
  listening on, and the run then appears to hang and time out having actually succeeded.
- **No signature on a socket run, deliberately.** An HMAC proves to the *agent* that a
  request came from Blob, which matters when anyone can POST to its URL. This agent
  authenticated when it dialled in, and the connection it holds is the proof.
- **The token is not accepted as a query parameter.** `?token=` is the third thing every
  client library supports and the first thing every reverse proxy writes to an access
  log. Header, or a first frame for clients that cannot set one.
- An agent that is not connected degrades to an apology in the channel rather than to
  silence. The person asked something and is owed an answer, even if it is "not now".
- The trust model is unchanged from [[0005-bots-are-real-users]]: the bot is a real user
  row, `assert_channel_access` runs against it, and private channels stay private with no
  new code. A socket adds a transport, never a capability — which is the same sentence
  0011 ends on, and it is still the test.

## Addendum, 2026-12-15: one command to connect one

"Connecting is registering" held on the server and not for the person, who got a token, a file
to download and seven lines to paste. The page now hands over one line. It fetches a script from
`GET /api/agents/connect` that finds a Python, makes an environment, writes the bridge and runs
it (`tools/connect_script.py`).

- **The route is public, as one exact pair in `PUBLIC_ROUTES`.** A terminal has no session. It serves the bridge, which is in a public repository, and this server's own address,
  which comes from `PUBLIC_URL` and never from the request. The credentials are in the command,
  handed to `sh` in its environment: an argument is there for anybody on the machine to list.
- **The bridge checks the agent before it dials.** A connected bridge is what Blob shows as
  "online", so one in front of an agent that is not running, or that refuses Blob's signature,
  was an agent that looked fine and failed every question.
- **It will use the signing secret the agent already has**, from a short list of files on that
  machine. Both ends are the same person's and on the same computer; the secret proves to the
  agent that a run came through their bridge, and goes to nobody else.
- **1008 is a refusal, not a lost connection.** The socket is accepted before the token is
  looked at, so the 401 branch the bridge had never ran: one laptop retried a removed agent's
  token 198,715 times in three months, saying "connection lost".
  A refusal that is the workspace's app policy says so in the close reason, because a new token
  would not help; nobody without a good token is told.
- **An older setup is never taken offline by the new check.** With no terminal attached, an agent
  that answers the knock with a no is logged and connected anyway.

## Addendum, 2026-12-16: one window, and an agent that was not there

Connecting ended at a connected agent that sat in no channel, heard no mention, and, once its
terminal closed, could only be removed and made again. One window (`ConnectAgentDialog.tsx`) now
goes from the name to the channels, and the two silences have a way out of them.

- **A command can be replaced** (`POST /api/agents/mine/{id}/connection`). It mints a new token,
  revokes the others and rotates the signing secret, so a command left on a computer somebody no
  longer has stops working. It is lasting reach, so it asks for a recent sign-in like the first.
  It is never done by opening the window: an agent asleep with its laptop comes back by itself,
  and would be locked out of it.
- **A mention of an agent that is not in the channel is still silent to the channel.** Whose
  agent it is, and that it exists, are not the room's business. The person who wrote it is told,
  by their own client, and only of agents that would answer them.
- **Added because of a question, it answers that question.** `AddMembersInput.answering` names a
  message of the caller's own in that channel which mentioned the agents being added, and the run
  job takes it up for those agents alone. Nobody can have an agent answer another person's words
  that way, and an agent that already answered does not answer twice: the run row says so.
- **`NOT_CONNECTED` is matched by its words** on the client (`AGENT_NOT_CONNECTED`, held equal by
  `test_protocol_parity.py`). A field on the run saying "its owner may connect it" would have
  told the whole channel whose agent it is, so the asker's client looks among their own instead.
