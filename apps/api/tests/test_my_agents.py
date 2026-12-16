"""A member attaches their own agent.

Every install route was an admin's, so a personal agent meant an admin installing one and
handing it over. These pin the member's door: a plain member names an agent and gets a
token; the agent is theirs from the first mention (`owner_user_id` set in the same
transaction, so the ownership gate that already exists does the rest); the policy an
admin set still applies; and everything under `/mine/{id}` answers 404 for an agent that
is somebody else's, because whose agent something is stays private.
"""

from __future__ import annotations

from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import text

from blob_api.db.engine import SessionFactory
from blob_api.lib.errors import AppError
from blob_api.plugins.auth import resolve_bot
from blob_api.realtime import hub
from blob_api.routers.my_agents import PERSONAL_SCOPES
from blob_api.services import agent_access

from .helpers import Client, allow_policy, invite_and_sign_up, sign_up, workspace_id_of


@pytest_asyncio.fixture
async def team(client: Client) -> dict:
    owner = await sign_up(client, "Owner")
    marko = await invite_and_sign_up(owner, "Marko")
    ana = await invite_and_sign_up(owner, "Ana")
    general = (await owner.get("/api/channels")).body["channels"][0]["id"]
    return {
        "owner": owner,
        "marko": marko,
        "ana": ana,
        "general": general,
        "workspace_id": await workspace_id_of(owner),
    }


async def attach(who: Client, name: str = "Desktop Claude") -> dict:
    answer = await who.post("/api/agents/mine", {"name": name})
    assert answer.status == 201, answer.body
    return dict(answer.body)


async def plugin_row(plugin_id: str) -> dict:
    async with SessionFactory() as session:
        row = (
            await session.execute(
                text(
                    """
                    SELECT p.slug, p.runtime, p.owner_user_id, p.installed_by, p.status,
                           array_agg(g.scope ORDER BY g.scope) AS scopes
                      FROM plugins p LEFT JOIN plugin_grants g ON g.plugin_id = p.id
                     WHERE p.id = :id GROUP BY p.id
                    """
                ),
                {"id": plugin_id},
            )
        ).fetchone()
    assert row is not None
    return dict(row._mapping)


class TestAttaching:
    async def test_a_member_gets_an_agent_that_is_theirs(self, team: dict) -> None:
        attached = await attach(team["marko"])

        agent = attached["agent"]
        assert attached["botToken"].startswith("blob-bot-")
        assert attached["signingSecret"]
        assert agent["online"] is False
        row = await plugin_row(agent["id"])
        assert row["runtime"] == "socket"
        assert str(row["owner_user_id"]) == team["marko"].user_id
        assert str(row["installed_by"]) == team["marko"].user_id
        assert row["slug"] == "desktop-claude"
        # The four an answering agent needs, and not one the member chose.
        assert row["scopes"] == sorted(PERSONAL_SCOPES)

    async def test_and_it_answers_only_them_from_the_first_mention(self, team: dict) -> None:
        # No second step, no admin: the ownership gate that already exists reads the
        # column this route set, so Ana mentioning Marko's agent does nothing.
        attached = await attach(team["marko"])
        bot_user_id = attached["agent"]["botUserId"]

        async with SessionFactory() as session:

            async def may(actor: Client) -> bool:
                allowed = await agent_access.commandable_by(
                    session,
                    workspace_id=team["workspace_id"],
                    actor_id=actor.user_id,
                    channel_id=team["general"],
                    bot_user_ids=[bot_user_id],
                )
                return bot_user_id in allowed

            assert await may(team["marko"]) is True
            assert await may(team["ana"]) is False
            assert await may(team["owner"]) is False

    async def test_open_clients_are_told_who_it_is(
        self, team: dict, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # A client draws an id it was never told about as "Someone", and the first thing a
        # person does with a new agent is open a conversation with it.
        sent: list[tuple[str, Any]] = []
        monkeypatch.setattr(hub, "to_workspace", lambda ws, event: sent.append((ws, event)))

        attached = await attach(team["marko"], "Rex")

        [(workspace_id, event)] = [s for s in sent if s[1]["t"] == "user.updated"]
        assert workspace_id == team["workspace_id"]
        assert event["user"]["id"] == attached["agent"]["botUserId"]
        assert event["user"]["displayName"] == "Rex"
        assert event["user"]["kind"] == "bot"

    async def test_two_agents_with_the_same_name_get_distinct_slugs(self, team: dict) -> None:
        first = await attach(team["marko"], "Helper")
        second = await attach(team["ana"], "Helper")

        assert first["agent"]["slug"] == "helper"
        assert second["agent"]["slug"] == "helper-2"

    async def test_a_name_too_short_to_slug_is_refused(self, team: dict) -> None:
        refused = await team["marko"].post("/api/agents/mine", {"name": "!!"})
        assert refused.status == 400

    async def test_the_bridge_is_downloadable_by_a_member(self, team: dict) -> None:
        answer = await team["marko"].get("/api/agents/bridge")
        assert answer.status == 200
        assert "agent_bridge" in str(answer.body) or "BLOB_BOT_TOKEN" in str(answer.body)


class TestThePolicyStillApplies:
    async def test_a_workspace_that_may_not_connect_socket_agents_refuses(self, team: dict) -> None:
        await allow_policy(team["workspace_id"], may_connect_socket_agents=False)

        refused = await team["marko"].post("/api/agents/mine", {"name": "Desktop Claude"})

        assert refused.status == 403, refused.body
        assert refused.body["error"]["code"] == "policy_forbidden"

    async def test_the_app_limit_counts_personal_agents(self, team: dict) -> None:
        await allow_policy(team["workspace_id"])
        async with SessionFactory() as session:
            async with session.begin():
                await session.execute(
                    text("UPDATE workspace_policies SET max_apps = 1 WHERE workspace_id = :ws"),
                    {"ws": team["workspace_id"]},
                )
        await attach(team["marko"], "First")

        refused = await team["ana"].post("/api/agents/mine", {"name": "Second"})

        assert refused.status == 403, refused.body


class TestWhoseItIs:
    async def test_mine_lists_only_mine(self, team: dict) -> None:
        await attach(team["marko"], "Marko's")
        await attach(team["ana"], "Ana's")

        mine = (await team["marko"].get("/api/agents/mine")).body["agents"]

        assert [a["name"] for a in mine] == ["Marko's"]

    async def test_somebody_elses_agent_answers_404_not_403(self, team: dict) -> None:
        attached = await attach(team["marko"])
        agent_id = attached["agent"]["id"]

        assert (await team["ana"].delete(f"/api/agents/mine/{agent_id}")).status == 404
        assert (await team["ana"].get(f"/api/agents/mine/{agent_id}/channels")).status == 404
        assert (
            await team["ana"].post(f"/api/agents/mine/{agent_id}/channels/{team['general']}")
        ).status == 404
        # Still there, untouched.
        assert (await plugin_row(agent_id))["status"] == "enabled"

    async def test_an_admin_installed_agent_is_not_mine(self, team: dict) -> None:
        # Unowned agents are the workspace's; they do not show up as anyone's.
        installed = await team["owner"].post(
            "/api/admin/plugins",
            {
                "slug": "shared",
                "name": "Shared",
                "runtime": "socket",
                "version": "1.0.0",
                "events": [],
                "scopes": ["messages:read", "messages:write"],
            },
        )
        assert installed.status == 201, installed.body

        assert (await team["owner"].get("/api/agents/mine")).body["agents"] == []

    async def test_removing_mine_retires_it(self, team: dict) -> None:
        attached = await attach(team["marko"])
        agent_id = attached["agent"]["id"]

        gone = await team["marko"].delete(f"/api/agents/mine/{agent_id}")

        assert gone.status == 200, gone.body
        assert (await team["marko"].get("/api/agents/mine")).body["agents"] == []
        async with SessionFactory() as session:
            left = (
                await session.execute(
                    text("SELECT count(*) FROM plugins WHERE id = :id"), {"id": agent_id}
                )
            ).scalar_one()
        assert left == 0


class TestWhereItGoes:
    async def test_only_my_channels_are_offered(self, team: dict) -> None:
        made = await team["owner"].post("/api/channels", {"name": "owners-only", "kind": "private"})
        assert made.status == 200, made.body
        attached = await attach(team["marko"])

        offered = (
            await team["marko"].get(f"/api/agents/mine/{attached['agent']['id']}/channels")
        ).body

        names = [c["name"] for c in offered["channels"]]
        assert "general" in names
        assert "owners-only" not in names
        assert all(c["joined"] is False for c in offered["channels"])

    async def test_i_can_add_it_to_a_channel_i_am_in(self, team: dict) -> None:
        attached = await attach(team["marko"])
        agent_id = attached["agent"]["id"]

        added = await team["marko"].post(f"/api/agents/mine/{agent_id}/channels/{team['general']}")

        assert added.status == 200, added.body
        offered = (await team["marko"].get(f"/api/agents/mine/{agent_id}/channels")).body
        general = next(c for c in offered["channels"] if c["id"] == team["general"])
        assert general["joined"] is True

        removed = await team["marko"].delete(
            f"/api/agents/mine/{agent_id}/channels/{team['general']}"
        )
        assert removed.status == 200, removed.body

    async def test_but_not_to_one_i_am_not_in(self, team: dict) -> None:
        made = await team["owner"].post("/api/channels", {"name": "owners-only", "kind": "private"})
        private_id = made.body["channel"]["id"]
        attached = await attach(team["marko"])

        refused = await team["marko"].post(
            f"/api/agents/mine/{attached['agent']['id']}/channels/{private_id}"
        )

        # 404, because the channel's existence is the private part.
        assert refused.status == 404, refused.body

    async def test_the_channel_is_told_when_it_comes_and_goes(
        self, team: dict, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Nobody was, so the member list of everybody in the room was a reload behind, and
        # `@` went on ranking an agent that had just been added as one that was not there.
        attached = await attach(team["marko"])
        bot_id = attached["agent"]["botUserId"]
        path = f"/api/agents/mine/{attached['agent']['id']}/channels/{team['general']}"
        sent: list[tuple[str, Any]] = []
        monkeypatch.setattr(hub, "to_channel", lambda cid, event: sent.append((cid, event)))

        assert (await team["marko"].post(path)).status == 200
        assert (await team["marko"].delete(path)).status == 200

        assert sent == [
            (team["general"], {"t": t, "channelId": team["general"], "userId": bot_id})
            for t in ("member.joined", "member.left")
        ]


class TestConnectingItAgain:
    """The command is shown once. Closing it used to cost you the agent."""

    async def test_a_new_command_replaces_the_one_before(self, team: dict) -> None:
        first = await attach(team["marko"])
        agent_id = first["agent"]["id"]

        answer = await team["marko"].post(f"/api/agents/mine/{agent_id}/connection")

        assert answer.status == 200, answer.body
        again = answer.body
        # The same agent: its name, its channels and what it remembers are still its own.
        assert again["agent"]["id"] == agent_id
        assert again["agent"]["botUserId"] == first["agent"]["botUserId"]
        assert again["signingSecret"] != first["signingSecret"]
        assert (await resolve_bot(again["botToken"])).plugin_id == agent_id
        with pytest.raises(AppError):
            await resolve_bot(first["botToken"])

    async def test_it_is_only_mine_to_ask_for(self, team: dict) -> None:
        attached = await attach(team["marko"])
        path = f"/api/agents/mine/{attached['agent']['id']}/connection"

        assert (await team["ana"].post(path)).status == 404
        # The owner of the workspace included: it would be a way to answer as my agent.
        assert (await team["owner"].post(path)).status == 404
        assert await resolve_bot(attached["botToken"])

    async def test_one_that_blob_calls_keeps_its_token(self, team: dict) -> None:
        # Installed by an admin and handed over. Its token is on a server somewhere, and a
        # new one would cut it off with nothing on this side to run.
        attached = await attach(team["marko"])
        agent_id = attached["agent"]["id"]
        async with SessionFactory() as session:
            await session.execute(
                text(
                    "UPDATE plugins SET runtime = 'external',"
                    " request_url = 'https://agent.example.com' WHERE id = :id"
                ),
                {"id": agent_id},
            )
            await session.commit()

        refused = await team["marko"].post(f"/api/agents/mine/{agent_id}/connection")

        assert refused.status == 400, refused.body
        assert refused.body["error"]["code"] == "no_socket"
        assert await resolve_bot(attached["botToken"])

    async def test_a_workspace_that_stopped_allowing_it_refuses(self, team: dict) -> None:
        attached = await attach(team["marko"])
        await allow_policy(team["workspace_id"], may_connect_socket_agents=False)

        refused = await team["marko"].post(f"/api/agents/mine/{attached['agent']['id']}/connection")

        assert refused.status == 403, refused.body


class TestTheSeededName:
    async def test_a_member_cannot_take_the_seeded_agents_slug(self, team: dict) -> None:
        # The seeder refuses to adopt a row that is somebody's, so a personal agent that
        # took `janus` before the seeder reached the workspace kept it from ever having
        # the agent every workspace gets.
        await allow_policy(team["workspace_id"])
        attached = await attach(team["marko"], "Janus")
        row = await plugin_row(attached["agent"]["id"])
        assert row["slug"] != "janus"
        assert row["slug"].startswith("janus-")


class TestWhenTheOwnerLeaves:
    async def test_deactivating_a_person_turns_their_agents_off(self, team: dict) -> None:
        # Left on, a departed member's assistant kept its token, its socket and its
        # events from every room its bot is in — and whoever it was lent to could still
        # set it going. Disabled, every path that reaches an agent refuses it.
        await allow_policy(team["workspace_id"])
        mine = await attach(team["marko"])
        theirs = await attach(team["ana"], "Ana's helper")

        deactivated = await team["owner"].post(
            f"/api/admin/users/{team['marko'].user_id}/deactivate"
        )
        assert deactivated.status == 200, deactivated.body

        assert (await plugin_row(mine["agent"]["id"]))["status"] == "disabled"
        # Only theirs: somebody else's agent is untouched.
        assert (await plugin_row(theirs["agent"]["id"]))["status"] == "enabled"

        bot = team["owner"].fork()
        bot._http.headers["authorization"] = f"Bearer {mine['botToken']}"
        bot._http.cookies.clear()
        assert (await bot.get("/api/v1/auth.test")).status == 403

        async with SessionFactory() as session:
            why = (
                await session.execute(
                    text("SELECT last_error FROM plugins WHERE id = :id"),
                    {"id": mine["agent"]["id"]},
                )
            ).scalar_one()
            audited = (
                await session.execute(
                    text(
                        """
                        SELECT metadata FROM audit_events
                         WHERE action = 'plugin.disabled' AND target_id = :id
                        """
                    ),
                    {"id": mine["agent"]["id"]},
                )
            ).scalar_one()
        assert why == "Turned off because its owner was deactivated."
        assert audited["reason"] == "owner_deactivated"
