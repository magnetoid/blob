"""The client half of ADR 0012: holding Blob's socket from a laptop.

`tools/agent_bridge.py` is the piece that was missing. Blob has had the server side of
socket agents for a while — an agent with no address dials in and holds a WebSocket — and
there was nothing on the other end of it, so "run your agent on your desktop" was a design
rather than a thing anyone could do.

What is covered here is the part that can be silently wrong. The signature has to match
what the agent verifies with, byte for byte, or every run is refused with a 401 that reads
like the agent being down. And `done` has to be sent on every path, because the server
holds a run open until it is told otherwise — a bridge that fails without saying so costs
the person a full timeout of silence, which is the one outcome worse than an error.
"""

from __future__ import annotations

import asyncio
import json
import logging
import ssl
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
import websockets
from websockets.frames import Close

from blob_api.plugins import signing
from blob_api.tools import agent_bridge

from .test_agui import team  # noqa: F401 — a fixture, used by name


@pytest.fixture
def config(monkeypatch: pytest.MonkeyPatch) -> agent_bridge.Config:
    monkeypatch.setenv("BLOB_URL", "https://chat.example.com")
    monkeypatch.setenv("BLOB_BOT_TOKEN", "blob-bot-abc")
    monkeypatch.setenv("AGENT_AGUI_URL", "http://127.0.0.1:8642/v1/agui")
    monkeypatch.setenv("BLOB_SIGNING_SECRET", "s3cret")
    return agent_bridge.Config()


class Socket:
    """A socket that records what was written to it."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send(self, raw: str) -> None:
        self.sent.append(json.loads(raw))

    def frames(self, kind: str) -> list[dict[str, Any]]:
        return [f for f in self.sent if f.get("t") == kind]


class TestWhatItIsPointedAt:
    def test_https_becomes_wss(self, config: agent_bridge.Config) -> None:
        assert config.socket_url == "wss://chat.example.com/ws/agent"

    def test_http_becomes_ws(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("BLOB_URL", "http://localhost:3000")
        monkeypatch.setenv("BLOB_BOT_TOKEN", "t")
        monkeypatch.setenv("AGENT_AGUI_URL", "http://127.0.0.1:8642/v1/agui")

        assert agent_bridge.Config().socket_url == "ws://localhost:3000/ws/agent"

    def test_a_missing_setting_fails_at_startup(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("BLOB_URL", raising=False)

        # Rather than at the first run, hours later, in a log nobody is watching.
        with pytest.raises(SystemExit):
            agent_bridge.Config()


class TestTheSignature:
    def test_it_matches_what_the_server_produces(self) -> None:
        body = b'{"threadId":"t"}'

        mine = agent_bridge._sign("s3cret", 1755657600, body)
        theirs = signing.sign("s3cret", 1755657600, body)

        # Reimplemented in the bridge so the file can be copied to a laptop and run with
        # nothing but httpx and websockets. That freedom is only safe while this holds,
        # and a drift here is a 401 from the agent that reads like the agent being down.
        assert mine == theirs

    def test_the_server_verifies_it(self) -> None:
        body = b"{}"
        # Now, not a fixed instant: `verify` refuses a timestamp more than MAX_SKEW_SEC
        # from its own clock, which is what stops a captured request being replayed.
        stamp = int(time.time())

        assert signing.verify("s3cret", str(stamp), agent_bridge._sign("s3cret", stamp, body), body)


class TestReadingTheAgentsStream:
    async def test_records_split_across_chunks_are_reassembled(self) -> None:
        # A record routinely straddles a chunk boundary; the decoder holds the partial
        # line until the rest arrives.
        chunks = ['data: {"type": "RUN_ST', 'ARTED"}\n\ndata: {"type": "RUN_FINISHED"}\n\n']
        events = [e async for e in agent_bridge._sse_events(_stream(chunks))]

        assert [e["type"] for e in events] == ["RUN_STARTED", "RUN_FINISHED"]

    async def test_keepalive_comments_are_ignored(self) -> None:
        chunks = [": keep-alive\n\n", 'data: {"type": "RUN_FINISHED"}\n\n']

        events = [e async for e in agent_bridge._sse_events(_stream(chunks))]

        assert [e["type"] for e in events] == ["RUN_FINISHED"]

    async def test_a_final_record_without_a_blank_line_still_arrives(self) -> None:
        events = [e async for e in agent_bridge._sse_events(_stream(['data: {"type": "X"}']))]

        assert [e["type"] for e in events] == ["X"]


class TestRelayingARun:
    async def test_every_event_is_forwarded_under_its_run_id(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        bridge = agent_bridge.Bridge(config)
        _answers_with(monkeypatch, bridge, {"type": "RUN_STARTED"}, {"type": "RUN_FINISHED"})
        socket = Socket()

        await bridge._run(socket, "run-1", {"threadId": "t"})

        assert [f["event"]["type"] for f in socket.frames("event")] == [
            "RUN_STARTED",
            "RUN_FINISHED",
        ]
        assert {f["runId"] for f in socket.frames("event")} == {"run-1"}

    async def test_done_is_sent_last(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        bridge = agent_bridge.Bridge(config)
        _answers_with(monkeypatch, bridge, {"type": "RUN_FINISHED"})
        socket = Socket()

        await bridge._run(socket, "run-1", {})

        assert socket.sent[-1] == {"t": "done", "runId": "run-1"}

    async def test_done_is_sent_even_when_the_agent_fails(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        bridge = agent_bridge.Bridge(config)
        _fails_with(monkeypatch, bridge, RuntimeError("the agent answered 500"))
        socket = Socket()

        await bridge._run(socket, "run-1", {})

        # The server holds a run open until told otherwise. Failing quietly costs the
        # person a full 150-second timeout of nothing at all.
        assert socket.sent[-1] == {"t": "done", "runId": "run-1"}

    async def test_a_failure_before_any_answer_is_reported(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        bridge = agent_bridge.Bridge(config)
        _fails_with(monkeypatch, bridge, RuntimeError("the agent answered 500"))
        socket = Socket()

        await bridge._run(socket, "run-1", {})

        [error] = [f for f in socket.frames("event") if f["event"]["type"] == "RUN_ERROR"]
        assert "500" in error["event"]["message"]

    async def test_a_failure_after_a_real_answer_is_not(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        bridge = agent_bridge.Bridge(config)
        _answers_then_fails(monkeypatch, bridge, {"type": "TEXT_MESSAGE_END"})
        socket = Socket()

        await bridge._run(socket, "run-1", {})

        # Appending an apology under an answer that arrived is how a run that mostly
        # worked reads as broken.
        assert not [f for f in socket.frames("event") if f["event"]["type"] == "RUN_ERROR"]
        assert socket.sent[-1] == {"t": "done", "runId": "run-1"}


class TestKeepingTrackOfRuns:
    async def test_draining_snapshots_before_cancelling(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        bridge = agent_bridge.Bridge(config)
        _answers_with(monkeypatch, bridge, {"type": "RUN_FINISHED"})
        socket = Socket()
        for i in range(3):
            bridge._start_run(socket, f"run-{i}", {})

        await bridge._drain_runs()

        # Each task discards itself from the set on completion, so cancelling while
        # iterating the live set skips half of them and the gather awaits only what
        # survived. Blob's own AgentConnection had exactly this bug.
        assert bridge._runs == set()


def _stream(chunks: list[str]) -> Any:
    """Something shaped enough like an httpx.Response for `_sse_events`."""

    class Fake:
        async def aiter_text(self) -> Any:
            for chunk in chunks:
                yield chunk

    return Fake()


def _install(monkeypatch: pytest.MonkeyPatch, bridge: agent_bridge.Bridge, gen: Any) -> None:
    monkeypatch.setattr(bridge, "_ask_agent", gen)


def _answers_with(
    monkeypatch: pytest.MonkeyPatch, bridge: agent_bridge.Bridge, *events: dict[str, Any]
) -> None:
    async def fake(_run_input: dict[str, Any], *_trace: Any) -> Any:
        for event in events:
            yield event

    _install(monkeypatch, bridge, fake)


def _fails_with(
    monkeypatch: pytest.MonkeyPatch, bridge: agent_bridge.Bridge, error: Exception
) -> None:
    async def fake(_run_input: dict[str, Any], *_trace: Any) -> Any:
        raise error
        yield  # pragma: no cover — makes this an async generator

    _install(monkeypatch, bridge, fake)


def _answers_then_fails(
    monkeypatch: pytest.MonkeyPatch, bridge: agent_bridge.Bridge, event: dict[str, Any]
) -> None:
    async def fake(_run_input: dict[str, Any], *_trace: Any) -> Any:
        yield event
        raise RuntimeError("the stream died")

    _install(monkeypatch, bridge, fake)


class TestServingTheBridge:
    """The download an admin gets, so a laptop needs two commands rather than a checkout.

    Serving the file is the difference between "install Blob on your desktop to run one
    script" and a link. It is admin-only because it is served alongside the tokens it is
    used with — not because the source is secret; it is in a public repository.
    """

    async def test_an_admin_gets_the_script(self, team: dict) -> None:  # noqa: F811
        response = await team["owner"].get("/api/admin/plugins/bridge")

        assert response.status == 200
        body = response.body if isinstance(response.body, str) else ""
        # The real file, not a placeholder: these are the two things a bridge must do.
        assert "BLOB_BOT_TOKEN" in body
        assert '"t": "done"' in body or '{"t": "done"' in body

    async def test_a_member_does_not(self, team: dict) -> None:  # noqa: F811
        assert (await team["member"].get("/api/admin/plugins/bridge")).status == 403


class TestTheRunsTrace:
    """With tracing on, Blob puts the run's `traceparent` on the run frame; the bridge hands
    it to the local agent as the header Blob's own POST would have carried."""

    async def test_a_run_frame_hands_its_trace_on(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        bridge = agent_bridge.Bridge(config)
        started: list[tuple[Any, ...]] = []
        monkeypatch.setattr(bridge, "_start_run", lambda *args: started.append(args))
        parent = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"

        class Frames:
            def __init__(self, frames: list[str]) -> None:
                self._frames = frames

            def __aiter__(self) -> Any:
                return self

            async def __anext__(self) -> str:
                if not self._frames:
                    raise StopAsyncIteration
                return self._frames.pop(0)

        await bridge._read_loop(
            Frames(
                [
                    json.dumps({"t": "run", "runId": "r1", "input": {}, "traceparent": parent}),
                    json.dumps({"t": "run", "runId": "r2", "input": {}, "traceparent": 7}),
                ]
            )
        )
        assert [args[-1] for args in started] == [{"traceparent": parent}, {}]

    async def test_the_local_agent_is_sent_it_as_a_header(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=b'data: {"type": "RUN_FINISHED"}\n\n',
            )

        real = httpx.AsyncClient
        monkeypatch.setattr(
            agent_bridge.httpx,
            "AsyncClient",
            lambda **kwargs: real(**kwargs, transport=httpx.MockTransport(handler)),
        )
        bridge = agent_bridge.Bridge(config)
        parent = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
        events = [e async for e in bridge._ask_agent({}, {"traceparent": parent})]
        assert [e["type"] for e in events] == ["RUN_FINISHED"]
        assert seen[0].headers["traceparent"] == parent


def _local_agent(
    monkeypatch: pytest.MonkeyPatch, answer: Any, seen: list[httpx.Request] | None = None
) -> None:
    """Stand in for the AG-UI server on the same machine: `answer(request)` is its reply."""

    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        reply: httpx.Response = answer(request)
        return reply

    real = httpx.AsyncClient
    monkeypatch.setattr(
        agent_bridge.httpx,
        "AsyncClient",
        lambda **kwargs: real(**kwargs, transport=httpx.MockTransport(handler)),
    )


def _checks(secret: str) -> Any:
    """An agent that verifies Blob's signature against `secret` before anything else, the
    way Janus does: 401 for the wrong one, 400 for a body that is not a run."""

    def answer(request: httpx.Request) -> httpx.Response:
        good = signing.verify(
            secret,
            request.headers.get("x-blob-request-timestamp", ""),
            request.headers.get("x-blob-signature", ""),
            request.content,
        )
        return httpx.Response(400 if good else 401)

    return answer


class TestARefusedToken:
    """Blob accepts the socket and then closes it with 1008, so a refusal arrives as a
    closed connection and never as an HTTP status. Read as "connection lost" it was retried
    for ever: one laptop asked 198,715 times over three months and said nothing useful."""

    def _refuses(
        self, monkeypatch: pytest.MonkeyPatch, bridge: agent_bridge.Bridge, reason: str = ""
    ) -> list[int]:
        tries: list[int] = []

        async def session() -> None:
            tries.append(1)
            raise websockets.ConnectionClosedError(Close(1008, reason), Close(1008, reason), True)

        monkeypatch.setattr(bridge, "_session", session)
        return tries

    async def test_it_stops_and_says_so_to_a_person(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(agent_bridge, "_interactive", lambda: True)
        bridge = agent_bridge.Bridge(config)
        tries = self._refuses(monkeypatch, bridge)

        with pytest.raises(SystemExit) as stopped:
            await asyncio.wait_for(bridge.serve_forever(), timeout=5)

        assert "refused" in str(stopped.value)
        assert len(tries) == 1

    async def test_a_reason_blob_gives_is_the_one_it_says(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # "Add it again" is no help to somebody whose workspace does not allow these at all.
        monkeypatch.setattr(agent_bridge, "_interactive", lambda: True)
        bridge = agent_bridge.Bridge(config)
        self._refuses(monkeypatch, bridge, "the policy says no.")

        with pytest.raises(SystemExit) as stopped:
            await asyncio.wait_for(bridge.serve_forever(), timeout=5)

        assert str(stopped.value) == "Blob refused this agent: the policy says no."

    async def test_a_background_service_waits_instead_of_hammering(
        self,
        config: agent_bridge.Config,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        # Exiting would hand the hammering to whatever restarts it: launchd tries again
        # every ten seconds.
        monkeypatch.setattr(agent_bridge, "_interactive", lambda: False)
        bridge = agent_bridge.Bridge(config)
        self._refuses(monkeypatch, bridge)
        waits: list[float] = []

        async def sleep(seconds: float) -> None:
            waits.append(seconds)
            if len(waits) == 2:
                raise asyncio.CancelledError

        monkeypatch.setattr(agent_bridge.asyncio, "sleep", sleep)
        with caplog.at_level(logging.INFO, logger="blob.bridge"):
            with pytest.raises(asyncio.CancelledError):
                await bridge.serve_forever()

        assert waits == [agent_bridge.REFUSED_RETRY_SEC] * 2
        assert "refused" in caplog.text

    async def test_any_other_close_is_a_lost_connection(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(agent_bridge, "_interactive", lambda: True)
        bridge = agent_bridge.Bridge(config)
        tries: list[int] = []

        async def session() -> None:
            tries.append(1)
            if len(tries) == 3:
                raise asyncio.CancelledError
            raise websockets.ConnectionClosedError(Close(1012, "restarting"), None, None)

        async def sleep(_seconds: float) -> None:
            return None

        monkeypatch.setattr(bridge, "_session", session)
        monkeypatch.setattr(agent_bridge.asyncio, "sleep", sleep)
        with pytest.raises(asyncio.CancelledError):
            await bridge.serve_forever()

        assert len(tries) == 3


class TestReconnecting:
    async def test_the_wait_starts_small_again_after_a_connection_that_worked(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Every long connection ends in an error (a deploy, a closed lid), so a wait that
        # only a clean end reset had grown to a minute within days and stayed there.
        bridge = agent_bridge.Bridge(config)
        tries = 0
        ceilings: list[float] = []

        async def session() -> None:
            nonlocal tries
            tries += 1
            if tries == 4:
                bridge._was_ready = True
            if tries == 6:
                raise asyncio.CancelledError
            raise OSError("gone")

        async def sleep(_seconds: float) -> None:
            return None

        def uniform(_low: float, high: float) -> float:
            ceilings.append(high)
            return 0.0

        monkeypatch.setattr(bridge, "_session", session)
        monkeypatch.setattr(agent_bridge.asyncio, "sleep", sleep)
        monkeypatch.setattr(agent_bridge.random, "uniform", uniform)
        with pytest.raises(asyncio.CancelledError):
            await bridge.serve_forever()

        assert ceilings == [1.0, 2.0, 4.0, 1.0, 2.0]


class TestTheCertificates:
    def test_a_python_with_no_certificates_of_its_own_still_has_some(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The Python from python.org ships with an empty store until a second installer is
        # run, and the socket then failed on Blob's certificate for ever.
        monkeypatch.setattr(
            agent_bridge.ssl,
            "create_default_context",
            lambda: ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT),
        )

        assert agent_bridge._tls().cert_store_stats()["x509_ca"] > 50


class TestCheckingTheAgentFirst:
    """Before it dials Blob, the bridge knocks on the local agent with a signed, empty body:
    nothing a run could start from, and enough to tell "not running", "not there" and "does
    not accept Blob's signature" apart while somebody is looking at the screen."""

    async def test_an_agent_that_accepts_the_signature_is_ready(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen: list[httpx.Request] = []
        _local_agent(monkeypatch, _checks("s3cret"), seen)
        bridge = agent_bridge.Bridge(config)

        assert await bridge._agent_problem() is None
        assert [r.content for r in seen] == [b""]

    async def test_one_that_is_not_running_is_named_by_its_address(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def down(_request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("refused")

        _local_agent(monkeypatch, down)
        problem = await agent_bridge.Bridge(config)._agent_problem()

        assert problem is not None
        assert "http://127.0.0.1:8642/v1/agui" in problem
        assert "Start your agent" in problem

    async def test_one_with_another_secret_is_told_which_line_to_add(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(agent_bridge, "LOCAL_SECRET_FILES", ())
        monkeypatch.setattr(agent_bridge, "_interactive", lambda: True)
        _local_agent(monkeypatch, _checks("another"))

        problem = await agent_bridge.Bridge(config)._agent_problem()

        assert problem is not None
        assert "BLOB_SIGNING_SECRET=s3cret" in problem

    async def test_the_secret_is_never_written_to_a_log(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(agent_bridge, "LOCAL_SECRET_FILES", ())
        monkeypatch.setattr(agent_bridge, "_interactive", lambda: False)
        _local_agent(monkeypatch, _checks("another"))

        problem = await agent_bridge.Bridge(config)._agent_problem()

        assert problem is not None
        assert "s3cret" not in problem

    async def test_an_address_that_takes_no_runs_is_said_to(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(agent_bridge, "LOCAL_SECRET_FILES", ())
        _local_agent(monkeypatch, lambda _request: httpx.Response(404))

        problem = await agent_bridge.Bridge(config)._agent_problem()

        assert problem is not None
        assert "does not take runs" in problem

    async def test_the_secret_the_agent_already_has_is_used(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        # Both ends are on this machine. An agent that was connected before keeps its old
        # secret, and asking its owner to change it and restart is the step that was missed.
        env = tmp_path / ".env"
        env.write_text('OTHER=1\nexport BLOB_SIGNING_SECRET="theirs" # since March\n')
        monkeypatch.setattr(agent_bridge, "LOCAL_SECRET_FILES", (str(env),))
        _local_agent(monkeypatch, _checks("theirs"))
        bridge = agent_bridge.Bridge(config)

        assert await bridge._agent_problem() is None
        # And the runs that follow are signed with it.
        assert bridge.config.signing_secret == "theirs"

    async def test_one_that_wants_a_secret_nobody_gave_says_what_to_set(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(agent_bridge, "LOCAL_SECRET_FILES", ())
        config.signing_secret = ""
        _local_agent(monkeypatch, lambda _request: httpx.Response(401))

        problem = await agent_bridge.Bridge(config)._agent_problem()

        assert problem is not None
        assert "Set BLOB_SIGNING_SECRET" in problem

    async def test_a_background_service_still_connects_an_agent_that_answers_no(
        self,
        config: agent_bridge.Config,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        # It may have run for months under the bridge that never knocked, in front of an
        # agent that refuses an empty body and takes a real run. An upgrade must not end it.
        monkeypatch.setattr(agent_bridge, "LOCAL_SECRET_FILES", ())
        monkeypatch.setattr(agent_bridge, "_interactive", lambda: False)
        _local_agent(monkeypatch, lambda _request: httpx.Response(401))

        with caplog.at_level(logging.INFO, logger="blob.bridge"):
            await asyncio.wait_for(agent_bridge.Bridge(config).wait_for_agent(), timeout=2)

        assert "refused Blob's signature" in caplog.text

    async def test_it_waits_for_the_agent_and_says_each_thing_once(
        self,
        config: agent_bridge.Config,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        bridge = agent_bridge.Bridge(config)
        answers = ["not running", "not running", "wrong secret", None]

        async def problem() -> str | None:
            return answers.pop(0)

        async def sleep(_seconds: float) -> None:
            return None

        monkeypatch.setattr(bridge, "_agent_problem", problem)
        monkeypatch.setattr(agent_bridge.asyncio, "sleep", sleep)
        with caplog.at_level(logging.INFO, logger="blob.bridge"):
            await bridge.wait_for_agent()

        assert answers == []
        assert caplog.text.count("not running") == 1
        assert caplog.text.count("wrong secret") == 1


class TestWhereTheAgentIs:
    def test_the_address_has_a_default(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("AGENT_AGUI_URL")
        assert agent_bridge.Config().agui_url == "http://127.0.0.1:8642/v1/agui"

    def test_something_that_is_not_an_address_fails_at_startup(
        self, config: agent_bridge.Config, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("AGENT_AGUI_URL", "localhost:8642")
        with pytest.raises(SystemExit):
            agent_bridge.Config()
