"""Adding an agent to a channel where it was already asked something.

A mention reaches only members, so an agent named somewhere it is not says nothing and
leaves no trace: no run, no card, no error. The client offers to add it, and the person's
question is still sitting there. `answering` is what lets that one click be enough — the
agent answers the message that named it, and nobody who heard it already is asked twice.
"""

from __future__ import annotations

from typing import Any

import pytest
import pytest_asyncio

from blob_api.jobs import agui as agui_job
from blob_api.routers import channels as channels_router

from .helpers import send_message
from .test_agent_follows import runs
from .test_agent_tools import says
from .test_agui import (
    _resolve_the_example_host,  # noqa: F401 — autouse in its own module
    messages_in,
)
from .test_task_dispatch import (
    _nothing,
    desk_fixture,  # noqa: F401 — the fake agent and its room
)


@pytest_asyncio.fixture
async def late(desk: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The agent, and a channel with two people in it that the agent has not been added to."""
    owner = desk["owner"]
    room = (await owner.post("/api/channels", {"name": "quiet-room", "kind": "public"})).body[
        "channel"
    ]["id"]
    added = await owner.post(f"/api/channels/{room}/members", {"userIds": [desk["member"].user_id]})
    assert added.status == 200, added.body
    queued: list[tuple[Any, ...]] = []

    def record(job: str, *args: Any) -> Any:
        # Noted as it is asked for, not whenever the loop gets round to the task.
        queued.append((job, *args))
        return _nothing()

    monkeypatch.setattr(channels_router, "enqueue", record)
    return {**desk, "room": room, "queued": queued}


async def asked(late: dict[str, Any], body: str = "@Helper what shipped?") -> str:
    """Ask in the room, and let the job find that the agent is not there."""
    late["state"]["scripts"] = [says("Three things.")]
    sent = await send_message(late["owner"], late["room"], body)
    assert late["bot"] in sent.body["message"]["mentionUserIds"]
    message_id = str(sent.body["message"]["id"])
    await agui_job.handle_agui_run(message_id)
    assert late["state"]["seen"] == [] and await runs(late) == []
    return message_id


async def add(late: dict[str, Any], answering: str | None, who: str = "owner") -> list[Any]:
    """Add the agent to the room, and say what that set going."""
    late["queued"].clear()
    added = await late[who].post(
        f"/api/channels/{late['room']}/members",
        {"userIds": [late["bot"]], "answering": answering},
    )
    assert added.status == 200, added.body
    return [job[1:] for job in late["queued"] if job[0] == "agui_run"]


async def test_added_with_the_question_it_answers_it(late: dict[str, Any]) -> None:
    message_id = await asked(late)

    [job] = await add(late, message_id)
    assert job == (message_id, None, [late["bot"]])
    # Moments after the job that found it absent, whose lease on the message still stands.
    await agui_job.handle_agui_run(*job)

    assert [run.status for run in await runs(late)] == ["succeeded"]
    assert "Three things." in [m["body"] for m in await messages_in(late["room"])]

    # The job delivered again asks it nothing again.
    await agui_job.handle_agui_run(*job)
    assert len(late["state"]["seen"]) == 1


async def test_added_without_one_it_is_only_added(late: dict[str, Any]) -> None:
    await asked(late)
    assert await add(late, None) == []


async def test_an_agent_that_was_there_is_not_asked_twice(late: dict[str, Any]) -> None:
    message_id = await asked(late)
    assert len(await add(late, message_id)) == 1
    assert await add(late, message_id) == []


async def test_it_answers_only_the_message_of_whoever_added_it(late: dict[str, Any]) -> None:
    # A run is on its asker's authority (ADR 0013), so adding an agent to somebody else's
    # question must not be a way to make them ask it.
    message_id = await asked(late)
    assert await add(late, message_id, who="member") == []


async def test_nor_a_message_from_another_channel(late: dict[str, Any]) -> None:
    sent = await send_message(late["owner"], late["general"], "@Helper and here?")
    assert await add(late, str(sent.body["message"]["id"])) == []


async def test_nor_one_that_never_named_it(late: dict[str, Any]) -> None:
    sent = await send_message(late["owner"], late["room"], "what shipped?")
    assert await add(late, str(sent.body["message"]["id"])) == []
