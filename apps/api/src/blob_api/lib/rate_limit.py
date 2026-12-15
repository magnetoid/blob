"""Sliding-window rate limiting in Redis using sorted sets.

The limiter fails open: when Redis is unreachable the request proceeds unlimited
rather than erroring. A guard must never become the outage — a Redis blip that
500s every message send, login and search would take the workspace down to protect
it from load it is not receiving.
"""

from __future__ import annotations

import logging
import time
from typing import NamedTuple

from .errors import too_many_requests
from .redis import rate_key, redis

log = logging.getLogger(__name__)


class Limit(NamedTuple):
    #: Requests allowed per window.
    max: int
    #: Window length in seconds.
    window_sec: int


LIMITS: dict[str, Limit] = {
    "login": Limit(10, 900),
    "signup": Limit(5, 3600),
    "password_reset": Limit(5, 3600),
    # Finishing one: the token is checked before the hash now, but a guessing loop
    # still costs a database round trip apiece, so it gets a ceiling like sign-in.
    "password_reset_finish": Limit(10, 900),
    # Confirming who you are before a sensitive action, and changing a password while
    # signed in: both check a password, so both get sign-in's ceiling — per person, since
    # the caller already holds a session and an address would only spread the guesses.
    "reauth": Limit(10, 900),
    # Asking for a passkey challenge, signed out. Cheap, but each is a key in Redis for
    # five minutes, and a page that offers passkey autofill asks once per visit.
    "passkey_options": Limit(30, 600),
    # Starting and finishing a single sign-on round trip, per address: each start is a
    # state in Redis for ten minutes and a request to the provider for its keys.
    "sso": Limit(30, 600),
    "send_message": Limit(30, 60),
    # Saving a draft as somebody types (ADR 0037): the client waits for a pause, so a
    # minute of steady typing is a few dozen saves; this leaves room for two devices.
    "draft": Limit(120, 60),
    # Asking for an export (M3 · B4): each builds a zip of a workspace's history.
    "export": Limit(5, 3600),
    # Errors a browser reports (ADR 0025): a fault in a render loop must not flood Redis.
    "client_error": Limit(60, 3600),
    # Adding and taking away share one bucket: each is a frame to every member of the
    # channel and an event to every app subscribed to it, the same fan-out a message has,
    # and toggling one emoji in a loop was the cheapest way to make a room's sockets busy.
    # Twice `send_message`, because a person clearing a few reactions in a row is normal.
    "react": Limit(60, 60),
    "upload": Limit(20, 60),
    # Opening files in the side panel. A preview reads the bytes through this process,
    # so it is not free, but somebody flicking through a channel's files opens many.
    "preview": Limit(60, 60),
    # Starting a call is also how you join one that's already live, so ten a minute
    # has to be generous enough for a channel's members to join in quick succession —
    # a tighter limit would throttle joins, not loops. Nothing here rings anybody;
    # it only ever gates the caller's own next request.
    "start_call": Limit(10, 60),
    # `/token` is the route that actually joins a call, and it is more frequent than
    # starting one — a reload re-joins. A shared bucket with `start_call` would make a
    # reload storm look like abuse; this one is generous enough that it never does.
    "call_token": Limit(30, 60),
    "search": Limit(30, 60),
    "webhook": Limit(60, 60),
    "invite": Limit(30, 3600),
    # An import's zip and its people (ADR 0042): a handful of uploads an hour, and a few
    # rounds of invitations of up to five hundred people each.
    "import": Limit(10, 3600),
    "import_invite": Limit(10, 3600),
    # Pressing a button is cheaper and more frequent than writing a message, but it
    # still reaches an app over the network, so it is not free.
    "interaction": Limit(60, 60),
    # Reading a conversation in another language is a handful of calls, not a stream of
    # them — and each one can bill a third party, so this is the workspace's wallet as
    # much as its capacity. Cached translations never reach here.
    "translate": Limit(20, 60),
    # A command can post a message, so it cannot be cheaper than sending one. The window
    # matches `send_message` for that reason rather than by coincidence.
    "command": Limit(30, 60),
    # Every catch-up can fan out several model calls, each billing a third party.
    # Safe to gate hard because the limiter fails open — a Redis blip cannot turn
    # this guard into the outage.
    "catchup": Limit(10, 300),
    # A model-written thread summary is one metered call per press of Refresh, and any
    # member can press it on any thread they can read. Only consumed when a model is
    # configured — the keyword scan is free and should never 429.
    "summarize": Limit(10, 300),
    # Registering an agent mints credentials and a bot user. Nobody needs more than a
    # handful an hour, and a loop that does would fill the workspace with bots.
    "agent_attach": Limit(5, 3600),
    # An assistant reads far faster than a person and can loop. Generous enough that
    # working through a channel's history never trips it, and keyed by the *person*, so
    # minting a second connection does not buy a second allowance. A write still spends
    # `send_message` on top of this.
    "mcp_tool": Limit(120, 60),
    # OAuth for the MCP endpoint (ADR 0029). Registering a client is unauthenticated and
    # writes a row, so it is held per address. The token endpoint is called by an
    # assistant's own servers, many people behind one address, so its ceiling only stops
    # a flood; its codes and refresh tokens are 256 random bits, not guessable either way.
    # Starting a consent may fetch a client's metadata document, so it is held per person.
    "oauth_register": Limit(30, 3600),
    "oauth_token": Limit(600, 60),
    "oauth_authorize": Limit(30, 600),
    # Replies by email (ADR 0044), per person: a mail program stuck in a loop, or somebody
    # who holds a copy of the email, stops here rather than filling a channel.
    "mail_reply": Limit(30, 3600),
    # The mail Blob sends back about a reply — a refusal, or a file that did not make it.
    # Few, so a loop that slipped past the automatic-mail checks cannot become one.
    "mail_reply_notice": Limit(5, 3600),
}


async def consume(name: str, subject: str) -> None:
    """Raise 429 when the subject has exhausted the window."""
    limit = LIMITS[name]
    key = rate_key(name, subject)
    now = time.time()
    now_ns = time.time_ns()
    window_start = now - limit.window_sec

    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.zremrangebyscore(key, 0, window_start)
            pipe.zcard(key)
            pipe.zadd(key, {str(now_ns): now})
            pipe.expire(key, limit.window_sec)
            results = await pipe.execute()
        count = results[1]
    except Exception:
        # Fail open, the same posture as `queue.enqueue`: the limiter is a guard on
        # the write path, not part of it, and its failure must stay its own.
        log.warning("rate limiter unavailable; letting %s through", name, exc_info=True)
        return

    if count >= limit.max:
        raise too_many_requests("Too many attempts. Try again in a moment.")
