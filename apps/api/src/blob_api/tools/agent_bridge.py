"""Hold Blob's agent socket from a laptop, and forward runs to a local AG-UI server.

This is the client half of ADR 0012, and the reason it exists is that an agent on a
desktop has no address. It is behind NAT, on a network this server cannot see, and asleep
half the day — so Blob cannot call it. It dials Blob instead and holds a WebSocket, and
runs go down that pipe. Only the *transport* reverses: the agent still answers runs it did
not start, and the same `Fold` reads the same events.

**It bridges rather than implements.** A run arrives, and this forwards it to an AG-UI
server already running on the same machine — `POST /v1/agui` for Janus — signed exactly as
Blob signs an HTTP delivery, then relays the event stream back frame by frame. Nothing
here knows what an agent *is*. That is the whole point: the agent's own tested AG-UI path
answers, unmodified, and this is a hundred lines of plumbing rather than a second
implementation of a protocol that already works.

It follows that this works for any AG-UI server, not only Janus. Point `AGENT_AGUI_URL` at
whatever speaks the protocol locally.

Blob hands out one line that fetches this file, gives it what it needs and runs it
(`tools/connect_script.py`). By hand, beside the agent:

    export BLOB_URL=https://chat.example.com
    export BLOB_BOT_TOKEN=blob-bot-...        # from Blob, when you add the agent
    export BLOB_SIGNING_SECRET=...            # the same secret the agent verifies with
    export AGENT_AGUI_URL=http://127.0.0.1:8642/v1/agui    # the default
    python agent_bridge.py

It runs on somebody else's machine, on whatever Python that has: nothing here may need more
than Python 3.9, which is what a Mac comes with, or more than `httpx` and `websockets`.

The token is the app's **bot token**, minted by Blob when the app is registered. It is
deliberately not a shared server-wide secret: it identifies one app, carries that app's
scopes, is revocable on its own, and stops working the moment an admin disables the app —
none of which is true of a single `AGENT_WEBSOCKET_TOKEN` every agent would share.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import os
import random
import ssl
import sys
import time
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import certifi  # httpx brings it
import httpx
import websockets

log = logging.getLogger("blob.bridge")

#: Matches the server's `gateway.MAX_FRAME_BYTES`. A frame larger than this is refused at
#: the other end, so there is no point assembling one.
MAX_FRAME_BYTES = 512 * 1024

#: The server answers `{"t": "pong"}`. This is well inside any proxy's idle timeout, and
#: a socket that has gone away is discovered by the send failing rather than by a timer.
PING_INTERVAL_SEC = 25.0

#: How long to wait for the local agent, end to end. The server gives up at
#: `AGUI_TIMEOUT_SEC + AGUI_READ_TIMEOUT_SEC` (150s by default); finishing first means the
#: person gets the agent's own error rather than a generic timeout.
#:
#: Overridable, because the relationship is what matters and the default only holds against
#: the server's default. An operator who lowers theirs inverts it, and then every slow run
#: ends in a generic server timeout instead of the agent saying what went wrong.
AGENT_TIMEOUT_SEC = float(os.getenv("AGENT_TIMEOUT_SEC", "") or 140.0)

#: How many runs may be in flight at once. A laptop is not a server, and an agent asked
#: five questions in five seconds should queue rather than thrash.
MAX_CONCURRENT_RUNS = 3

RECONNECT_MIN_SEC = 1.0
RECONNECT_MAX_SEC = 60.0

#: Where Janus serves AG-UI, and so the first place to look for an agent on this machine.
DEFAULT_AGUI_URL = "http://127.0.0.1:8642/v1/agui"

#: Blob accepts the socket before it looks at the token, so a refusal is this close code and
#: not an HTTP status.
CLOSE_UNAUTHORIZED = 1008

#: How often a bridge nobody is watching asks again once it has been refused. An admin may
#: switch the agent back on, so it does ask; a removed agent never comes back, so it does
#: not ask often.
REFUSED_RETRY_SEC = 5 * 60.0

#: Said when Blob gives no reason, which is when the token is what it refused.
REFUSED = (
    "it was removed, switched off, or given a new command. If it is still in Blob, under "
    "Settings, My agents, press Connect there and run the command you get; if not, add it again."
)

#: How often to look again for an agent that is not ready, and how long one knock may take.
AGENT_CHECK_SEC = 3.0
AGENT_KNOCK_TIMEOUT_SEC = 10.0

#: Where an agent that was connected before keeps the secret it checks runs with. Both ends
#: are on this machine, so using the one it has beats asking its owner to change it.
LOCAL_SECRET_FILES = ("~/.janus/.env",)


class Config:
    """Everything from the environment, checked once so a typo fails at startup."""

    def __init__(self) -> None:
        self.blob_url = _require("BLOB_URL").rstrip("/")
        self.token = _require("BLOB_BOT_TOKEN")
        self.agui_url = os.getenv("AGENT_AGUI_URL", "").strip() or DEFAULT_AGUI_URL
        if not self.agui_url.startswith(("http://", "https://")):
            raise SystemExit(f"AGENT_AGUI_URL is not a web address: {self.agui_url}")
        # Optional: an agent that verifies no signature simply ignores the headers. Blob
        # always sends them, so the default is to send them here too.
        self.signing_secret = os.getenv("BLOB_SIGNING_SECRET", "")
        self.name = os.getenv("AGENT_NAME") or None
        self.description = os.getenv("AGENT_DESCRIPTION") or None
        self.version = os.getenv("AGENT_VERSION") or None

    @property
    def socket_url(self) -> str:
        """The `/ws/agent` URL, with the scheme swapped for its WebSocket equivalent.

        Any path on `BLOB_URL` is kept and `/ws/agent` appended to it, because a Blob
        served under a sub-path is a real deployment and discarding the prefix produced a
        URL that 404s — reported as the token being wrong, since a refused upgrade looks
        the same either way.
        """
        parts = urlsplit(self.blob_url)
        scheme = "wss" if parts.scheme == "https" else "ws"
        prefix = parts.path.rstrip("/")
        return urlunsplit((scheme, parts.netloc, f"{prefix}/ws/agent", "", ""))


def _require(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(f"{name} is not set. See the module docstring for what it wants.")
    return value


def _interactive() -> bool:
    """Whether a person is reading this, or a log file is."""
    return sys.stderr.isatty()


def _tls() -> ssl.SSLContext:
    """The machine's own certificates and `certifi`'s.

    The Python from python.org has none until its second installer is run, and the socket
    then failed on every server's certificate. The machine's own stay in, because a Blob on
    a private network is often signed by a company's authority that `certifi` never heard of.
    """
    context = ssl.create_default_context()
    context.load_verify_locations(certifi.where())
    return context


def _local_secrets() -> Iterator[tuple[str, str]]:
    """Each signing secret an agent on this machine already has, and the file it is in."""
    for name in LOCAL_SECRET_FILES:
        try:
            lines = Path(name).expanduser().read_text(encoding="utf-8").splitlines()
        except (OSError, ValueError):
            continue
        for line in lines:
            key, _, value = line.strip().partition("=")
            secret = value.split(" #")[0].strip().strip("'\"")
            if key.split()[-1:] == ["BLOB_SIGNING_SECRET"] and secret:
                yield secret, name


def _trace_of(frame: dict[str, Any]) -> dict[str, str]:
    """The trace context a run frame carries when Blob traces: the W3C headers, as given."""
    return {
        key: value
        for key in ("traceparent", "tracestate")
        if isinstance(value := frame.get(key), str) and 0 < len(value) <= 512
    }


def _sign(secret: str, timestamp: int, body: bytes) -> str:
    """Blob's scheme, which is Slack's: `v0=hex(hmac_sha256("v0:{ts}:{body}"))`.

    Reimplemented in ten lines rather than imported, so this file can be copied to the
    machine the agent runs on and executed with nothing but `httpx` and `websockets`.
    """
    base = f"v0:{timestamp}:".encode() + body
    return "v0=" + hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()


def _signed(secret: str, body: bytes) -> dict[str, str]:
    """The headers that sign `body` now — none without a secret."""
    if not secret:
        return {}
    timestamp = int(time.time())
    return {
        "x-blob-request-timestamp": str(timestamp),
        "x-blob-signature": _sign(secret, timestamp, body),
    }


async def _sse_events(response: httpx.Response) -> AsyncIterator[dict[str, Any]]:
    """The JSON objects out of a `text/event-stream`.

    Only `data:` lines are read. AG-UI's discriminator is the JSON `type` field rather
    than the SSE event name, so an agent that sets both cannot disagree with itself.
    """
    buffer = ""
    data: list[str] = []
    async for chunk in response.aiter_text():
        buffer += chunk
        while "\n" in buffer:
            line, buffer = buffer.split("\n", 1)
            line = line.rstrip("\r")
            if line.startswith(":"):
                continue  # a comment, and the usual shape of a keep-alive
            if line:
                name, _, value = line.partition(":")
                if name == "data":
                    data.append(value[1:] if value.startswith(" ") else value)
                continue
            if data:
                raw, data = "\n".join(data), []
                with contextlib.suppress(ValueError):
                    parsed = json.loads(raw)
                    if isinstance(parsed, dict):
                        yield parsed
    # Whatever arrived without a trailing newline is still a line, and whatever was
    # collected without a trailing blank line is still a record. An agent that ends its
    # stream on the last byte of the last event — no final "\n\n" — would otherwise have
    # its answer dropped silently, which is the same bug `lib/sse.py::close` exists for.
    if buffer:
        line = buffer.rstrip("\r")
        if not line.startswith(":"):
            name, _, value = line.partition(":")
            if name == "data":
                data.append(value[1:] if value.startswith(" ") else value)
    if data:
        with contextlib.suppress(ValueError):
            parsed = json.loads("\n".join(data))
            if isinstance(parsed, dict):
                yield parsed


class Bridge:
    def __init__(self, config: Config) -> None:
        self.config = config
        self._limit = asyncio.Semaphore(MAX_CONCURRENT_RUNS)
        self._runs: set[asyncio.Task[None]] = set()
        #: Whether the connection now ending got as far as being let in.
        self._was_ready = False
        #: Whether something answered the last knock, whatever it said.
        self._agent_answers = False

    async def wait_for_agent(self) -> None:
        """Hold off until the agent on this machine can answer, saying what is missing.

        Connected first, Blob would show the agent as online and every question to it would
        fail in the channel. Here the person who can put it right is looking at the screen,
        and once they have, this carries on by itself.

        With nobody looking, it waits only for an agent that is not running. One that
        answers and says no is reported and connected anyway: a service that has worked for
        months may have an agent that refuses an empty body and takes a real run.
        """
        told = None
        while True:
            problem = await self._agent_problem()
            if problem is None:
                return
            if problem != told:
                log.warning("%s", problem)
                told = problem
            if self._agent_answers and not _interactive():
                return
            await asyncio.sleep(AGENT_CHECK_SEC)

    async def _agent_problem(self) -> str | None:
        """Why the local agent could not answer a run, or None. Keeps the secret it accepts."""
        url = self.config.agui_url
        given = self.config.signing_secret
        refused = 0
        for secret, source in [(given, ""), *_local_secrets()]:
            status = await self._knock(secret)
            self._agent_answers = status is not None
            if status is None:
                return (
                    f"Nothing is answering at {url}. Start your agent and this carries on by "
                    "itself. If it listens somewhere else, run the command again with "
                    "AGENT_AGUI_URL set to its address."
                )
            if status not in (401, 403, 404, 405):
                if source:
                    log.info("Using the signing secret your agent already has, from %s.", source)
                    self.config.signing_secret = secret
                return None
            refused = status

        if refused in (404, 405):
            return (
                f"Something is running at {url}, but it does not take runs there ({refused}). "
                "Set AGENT_AGUI_URL to the address where your agent serves AG-UI."
            )
        if not given:
            return (
                f"Your agent at {url} wants a signature ({refused}). Set BLOB_SIGNING_SECRET to "
                "the secret it checks; Blob shows one when you add the agent."
            )
        line = "BLOB_SIGNING_SECRET=" + (given if _interactive() else "(from Blob)")
        return (
            f"Your agent at {url} refused Blob's signature ({refused}). Add this line to the "
            f"agent's settings and restart it; this carries on by itself:\n\n    {line}\n\n"
            "Janus keeps its settings in ~/.janus/.env."
        )

    async def _knock(self, secret: str) -> int | None:
        """What the agent answers to a signed, empty body; None when nothing is there.

        Empty on purpose. The signature is over the bytes, so a right one is accepted and a
        wrong one refused as it would be for a run, and no agent can start a run from it.
        """
        headers = {"content-type": "application/json", **_signed(secret, b"")}
        try:
            async with httpx.AsyncClient(timeout=AGENT_KNOCK_TIMEOUT_SEC) as client:
                answer = await client.post(self.config.agui_url, content=b"", headers=headers)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            return None
        except httpx.HTTPError:
            # Something is there and did not say no: a slow agent is not an absent one.
            return 200
        return answer.status_code

    async def serve_forever(self) -> None:
        """Connect, and keep connecting.

        A laptop closes its lid, a wifi network changes, a deploy restarts the server.
        None of those should need a person, so every disconnect is a reconnect with
        backoff — full jitter, because a server coming back to fifty agents that all
        reconnect on the same schedule is a server that goes down again.
        """
        delay = RECONNECT_MIN_SEC
        while True:
            self._was_ready = False
            try:
                await self._session()
            except websockets.InvalidStatus as error:
                status = error.response.status_code
                if status in (401, 403):
                    await self._refused("")
                    continue
                log.warning("connection refused with %s", status)
            except websockets.ConnectionClosed as error:
                if error.rcvd is not None and error.rcvd.code == CLOSE_UNAUTHORIZED:
                    await self._refused(error.rcvd.reason)
                    continue
                log.warning("connection lost: %s", error)
            except (OSError, websockets.WebSocketException) as error:
                log.warning("connection lost: %s", error)
            except Exception:
                log.exception("unexpected failure in the connection loop")

            if self._was_ready:
                # It worked until it did not, so the next retry starts small. Asked of the
                # connection rather than of how it ended: a long one nearly always ends in
                # an error, and the wait then only ever grew.
                delay = RECONNECT_MIN_SEC
            wait = random.uniform(0, delay)  # noqa: S311 — reconnect jitter, not cryptography
            log.info("reconnecting in %.1fs", wait)
            await asyncio.sleep(wait)
            delay = min(delay * 2, RECONNECT_MAX_SEC)

    async def _refused(self, reason: str) -> None:
        """Stop, or wait a good while: a refusal does not get better by trying again at once.

        To a person it is the end, with what to do about it. Under a service manager an exit
        is a restart ten seconds later, so there it stays and asks rarely.
        """
        what = f"Blob refused this agent: {reason or REFUSED}"
        if _interactive():
            raise SystemExit(what)
        log.error("%s Asking again in %d minutes.", what, REFUSED_RETRY_SEC // 60)
        await asyncio.sleep(REFUSED_RETRY_SEC)

    async def _session(self) -> None:
        """One connection, from handshake to disconnect."""
        # The token goes in a header rather than a query parameter on purpose: `?token=`
        # is the first thing every reverse proxy writes to an access log. Blob also
        # accepts a first frame of `{"t":"auth","token":...}` for clients that cannot set
        # headers, which is not this one.
        async with websockets.connect(
            self.config.socket_url,
            additional_headers={"Authorization": f"Bearer {self.config.token}"},
            max_size=MAX_FRAME_BYTES,
            open_timeout=30,
            ping_interval=None,  # the protocol has its own ping; two is noise
            ssl=_tls() if self.config.socket_url.startswith("wss:") else None,
        ) as socket:
            heartbeat = asyncio.create_task(self._heartbeat(socket))
            try:
                await self._read_loop(socket)
            finally:
                heartbeat.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await heartbeat
                await self._drain_runs()

    async def _heartbeat(self, socket: Any) -> None:
        while True:
            await asyncio.sleep(PING_INTERVAL_SEC)
            await socket.send(json.dumps({"t": "ping"}))

    async def _read_loop(self, socket: Any) -> None:
        async for raw in socket:
            try:
                frame = json.loads(raw)
            except ValueError:
                log.warning("ignoring a frame that is not JSON")
                continue
            if not isinstance(frame, dict):
                continue

            kind = frame.get("t")
            if kind == "ready":
                self._was_ready = True
                log.info(
                    "%s is connected to %s. Keep this running.",
                    frame.get("name"),
                    self.config.blob_url,
                )
                await self._say_hello(socket)
            elif kind == "run":
                run_id, run_input = frame.get("runId"), frame.get("input")
                if isinstance(run_id, str) and isinstance(run_input, dict):
                    self._start_run(socket, run_id, run_input, _trace_of(frame))
            elif kind == "pong":
                pass
            elif kind == "hello_ok":
                log.debug("Blob accepted the description")
            elif kind == "error":
                log.warning("Blob said: %s", frame.get("message"))
            else:
                # Unknown frames are ignored rather than fatal, for the reason the server
                # gives about unknown AG-UI events: this protocol will gain frames, and a
                # strict reader turns next month's addition into a dead agent.
                continue

    async def _say_hello(self, socket: Any) -> None:
        """Describe ourselves, if there is anything to say.

        Connecting *is* registering: an agent says what it is on the way in rather than
        being described by hand in a console it has never heard of. What it may *do* is
        not up for self-declaration — scopes stay whatever an admin approved.
        """
        fields = {
            k: v
            for k, v in (
                ("name", self.config.name),
                ("description", self.config.description),
                ("version", self.config.version),
            )
            if v
        }
        if fields:
            await socket.send(json.dumps({"t": "hello", **fields}))

    def _start_run(
        self,
        socket: Any,
        run_id: str,
        run_input: dict[str, Any],
        trace: dict[str, str] | None = None,
    ) -> None:
        task = asyncio.create_task(self._run(socket, run_id, run_input, trace))
        # Held in a set so a run is not garbage-collected mid-flight, and discarded on
        # completion. `_drain_runs` snapshots the set before cancelling — iterating a live
        # set whose members remove themselves from it silently skips half of them.
        self._runs.add(task)
        task.add_done_callback(self._runs.discard)

    async def _run(
        self,
        socket: Any,
        run_id: str,
        run_input: dict[str, Any],
        trace: dict[str, str] | None = None,
    ) -> None:
        """Forward one run to the local agent and relay what it says.

        `done` is sent in a `finally`, always. The server holds a run open until it is
        told otherwise, so a bridge that failed without saying so would cost the person a
        full timeout of silence — the one outcome worse than an error.
        """
        posted = 0
        try:
            async with self._limit:
                async for event in self._ask_agent(run_input, trace or {}):
                    posted += 1
                    await socket.send(json.dumps({"t": "event", "runId": run_id, "event": event}))
        except Exception as error:
            log.exception("run %s failed", run_id)
            if posted == 0:
                # Only when nothing was said. Appending an error under a real answer is
                # how a run that mostly worked reads as broken.
                with contextlib.suppress(Exception):
                    await socket.send(
                        json.dumps(
                            {
                                "t": "event",
                                "runId": run_id,
                                "event": {"type": "RUN_ERROR", "message": str(error)[:400]},
                            }
                        )
                    )
        finally:
            with contextlib.suppress(Exception):
                await socket.send(json.dumps({"t": "done", "runId": run_id}))

    async def _ask_agent(
        self, run_input: dict[str, Any], trace: dict[str, str] | None = None
    ) -> AsyncIterator[dict[str, Any]]:
        """POST the run to the local AG-UI server, signed the way Blob signs a delivery —
        and carrying the run's trace, as Blob's own POST would, when the frame had one."""
        body = json.dumps(run_input).encode()
        headers = {
            "content-type": "application/json",
            "accept": "text/event-stream",
            **(trace or {}),
            **_signed(self.config.signing_secret, body),
        }

        timeout = httpx.Timeout(AGENT_TIMEOUT_SEC, read=AGENT_TIMEOUT_SEC)
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream(
                "POST", self.config.agui_url, content=body, headers=headers
            ) as response:
                if response.status_code >= 400:
                    detail = (await response.aread()).decode("utf-8", "replace")[:300]
                    raise RuntimeError(f"the agent answered {response.status_code}: {detail}")
                async for event in _sse_events(response):
                    yield event

    async def _drain_runs(self) -> None:
        """Cancel what is still in flight, snapshotting first.

        The set is mutated by each task's done-callback, so cancelling while iterating it
        skips members and the gather that follows awaits only what survived. Blob's own
        `AgentConnection` had this bug and the symptom was tasks outliving the connection.
        """
        pending = list(self._runs)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)


async def _serve(config: Config) -> None:
    # Built in here because before Python 3.10 a semaphore belongs to the loop that is
    # running when it is made.
    bridge = Bridge(config)
    await bridge.wait_for_agent()
    await bridge.serve_forever()


def main() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(message)s"
        if _interactive()
        else "%(asctime)s %(levelname)-7s %(name)s  %(message)s",
    )
    # One line per request, and the bridge knocks every few seconds while it waits.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    config = Config()
    log.info("Connecting the agent at %s to %s.", config.agui_url, config.blob_url)
    try:
        asyncio.run(_serve(config))
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
