"""Environment configuration, validated once at boot so misconfiguration fails loudly.

Mirrors the env contract of the TypeScript server exactly, so the same .env drives both
during the port.
"""

from __future__ import annotations

from email.utils import parseaddr
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    NODE_ENV: Literal["development", "test", "production"] = "development"
    #: How expensive a password hash is. `default` is argon2-cffi's own choice and the
    #: only one that ever runs outside the test suite: a stored hash carries its
    #: parameters, so a cheap hash minted anywhere else would verify for as long as that
    #: account existed. `fast` is honoured only when `NODE_ENV=test` — see
    #: `lib/auth.build_hasher` for why the suite wants it.
    ARGON2_PROFILE: Literal["default", "fast"] = "default"
    PORT: int = 3000
    PUBLIC_URL: str = "http://localhost:5173"

    #: Where the built client lives. Set in the image; unset in development, where Vite
    #: serves the client itself and proxies /api and /ws here.
    WEB_DIST: str | None = None

    DATABASE_URL: str
    REDIS_URL: str = "redis://localhost:6379"

    SESSION_SECRET: str = Field(min_length=32)
    SESSION_TTL_DAYS: int = 30

    S3_ENDPOINT: str = "http://localhost:9000"
    S3_PUBLIC_ENDPOINT: str | None = None
    S3_REGION: str = "us-east-1"
    S3_BUCKET: str = "blob-files"
    S3_ACCESS_KEY: str = "blobadmin"
    S3_SECRET_KEY: str = "blobadmin123"  # noqa: S105 — development default; refused in production below
    S3_FORCE_PATH_STYLE: bool = True

    SMTP_HOST: str = "localhost"
    SMTP_PORT: int = 1025
    SMTP_SECURE: bool = False
    SMTP_USER: str | None = None
    SMTP_PASS: str | None = None
    MAIL_FROM: str = "Blob <chat@example.com>"
    #: Where a reply to an away email goes. Unset, the address in MAIL_FROM — which is
    #: the mailbox IMAP_* reads on a deployment that answers replies.
    MAIL_REPLY_TO: str | None = None

    #: Reply by email (ADR 0044). The mailbox the worker reads once a minute for replies to
    #: Blob's away emails. Off unless host, user and password are all set.
    IMAP_HOST: str | None = None
    IMAP_PORT: int = 993
    #: True: TLS from the first byte (993). False: STARTTLS (143), refused if the server
    #: does not offer it — the password never crosses in clear.
    IMAP_SECURE: bool = True
    IMAP_USER: str | None = None
    IMAP_PASS: str | None = None
    IMAP_FOLDER: str = "INBOX"
    #: Delete Blob's handled replies rather than only marking them read: removed at once
    #: where the server offers UID EXPUNGE (UIDPLUS), otherwise flagged deleted for the next
    #: expunge. Never a folder-wide EXPUNGE, which would take other flagged mail with it.
    IMAP_DELETE_HANDLED: bool = False

    #: How many proxies append to `X-Forwarded-For` *after* the one that names the real
    #: caller. The proxy nearest the caller contributes their address, so it does not
    #: count; anything behind it does. One reverse proxy: 0. nginx in front of Coolify's
    #: Traefik, which is the reference deployment: 1. See `lib/net.py` for why the safe
    #: default is a value that is too low rather than a guess.
    TRUSTED_PROXY_HOPS: int = 0

    VAPID_PUBLIC_KEY: str | None = None
    VAPID_PRIVATE_KEY: str | None = None
    VAPID_SUBJECT: str = "mailto:admin@example.com"

    TRANSLATION_PROVIDER: Literal["disabled", "libretranslate", "deepl"] = "disabled"
    TRANSLATION_BASE_URL: str | None = None
    TRANSLATION_API_KEY: str | None = None
    TRANSLATION_TIMEOUT_SEC: float = 10.0

    # The model behind Catch-up and thread summaries — Blob's own two features that need
    # one. The agent a workspace gets is Janus, and it brings its own key, because it is
    # somebody else's program; these two are Blob's, so the key is the server's.
    #
    # "disabled" is the default and a supported way to run — both production instances do:
    # a workspace with no model keeps its agent, Catch-up is not offered, and a thread
    # summary comes from the keyword scan instead. Nothing about that is an error state,
    # so nothing degraded is offered in the UI and nothing 500s.
    #: `deepseek` speaks OpenAI's wire shape at its own host, so it reuses that request
    #: builder and differs only in `DEFAULT_BASES` and `DEFAULT_MODELS` — it is a third
    #: provider, not a third code path. Naming it here rather than telling operators to
    #: set `openai` plus a base URL is the point: the two are not interchangeable, and
    #: `lib/llm.py` asks the provider which structured-output hint an endpoint accepts.
    LLM_PROVIDER: Literal["disabled", "anthropic", "openai", "deepseek"] = "disabled"
    LLM_API_KEY: str | None = None
    #: Override for a proxy or an OpenAI-compatible server run locally. The provider
    #: still decides the request shape; this only moves the host.
    LLM_BASE_URL: str | None = None
    #: Empty means the provider's default in `lib/llm.py`, which is a current model
    #: rather than a cheap one — a summary nobody trusts is worse than no summary.
    LLM_MODEL: str | None = None
    LLM_MAX_TOKENS: int = 2_048
    LLM_TIMEOUT_SEC: float = 120.0
    LLM_READ_TIMEOUT_SEC: float = 60.0

    # Nightly database backups (M3 · B4): `pg_dump` run by the worker and streamed into
    # object storage. A separate bucket is the honest setting — one lost bucket should not
    # take the uploads and the means of restoring the database together — but it falls
    # back to S3_BUCKET so that a backup exists before anybody has thought about it.
    BACKUP_ENABLED: bool = True
    BACKUP_S3_BUCKET: str | None = None
    BACKUP_PREFIX: str = "backups/"
    BACKUP_KEEP_DAYS: int = 14
    BACKUP_HOUR_UTC: int = Field(default=3, ge=0, le=23)
    #: The `pg_dump` to run. Left as `pg_dump`, a backup runs the server's own major
    #: version where Debian keeps it (the image installs 16 and 17); a path is used as is.
    BACKUP_PG_DUMP: str = "pg_dump"

    # Importing a Slack export (ADR 0042). The zip goes straight to the bucket and the
    # worker keeps a copy on its own disk while it imports, so the cap is a disk bound as
    # much as an upload limit. Slack's export is JSON and already compressed; a workspace
    # with years of history fits in a few hundred megabytes.
    SLACK_IMPORT_MAX_BYTES: int = 2 * 1024 * 1024 * 1024
    #: The largest file an import copies from Slack; a larger one leaves a line saying so.
    #: The workspace's own upload limit applies too, whichever is smaller.
    SLACK_IMPORT_MAX_FILE_BYTES: int = 25 * 1024 * 1024
    #: Where the worker keeps the zip while an import runs.
    SLACK_IMPORT_DIR: str = "/tmp/blob-imports"  # noqa: S108 — the worker's own scratch space

    # Transcribing voice messages (M3 · B2): any OpenAI-compatible
    # `POST …/v1/audio/transcriptions`, the base given with or without its `/v1` — OpenAI
    # itself, or a server on your own machine (Speaches, LocalAI, vLLM), which keeps the
    # audio on your own network.
    # Unset is a supported way to run: a voice message plays, and has no transcript.
    STT_BASE_URL: str | None = None
    STT_API_KEY: str | None = None
    STT_MODEL: str = "gpt-4o-mini-transcribe"
    STT_TIMEOUT_SEC: float = 120.0

    # Hosting an agent from a repository. Disabled means agents can still be registered
    # as external apps — only the "and run it for me" half is off. Blob never holds the
    # Docker socket itself; the runner is whatever already owns that privilege.
    #: The commit this server is running, when the host tells it.
    #:
    #: Coolify sets `SOURCE_COMMIT` on the container it deploys, and most CI systems set
    #: one of the others. It is here because the *client* cannot always find out for
    #: itself: the bundle stamps its own commit at build time from the repository, and a
    #: build host that ships a source tree without `.git` — which is what happens here —
    #: leaves it blank. The server is told by whoever deployed it, so it is the one that
    #: knows, and "What's new" asks it.
    SOURCE_COMMIT: str | None = None
    #: The commit the *image* was built from, baked in by whoever built it (CI does, as a
    #: build argument). Preferred over `SOURCE_COMMIT`, which names what the platform
    #: checked out: once production runs the image CI tested rather than building its own,
    #: the two can differ, and what runs is the image.
    BLOB_IMAGE_COMMIT: str | None = None

    #: What a Prometheus scrape of `/metrics` presents as its bearer token. Unset — the
    #: default — and `/metrics` answers 404: the numbers name every agent on the server.
    METRICS_TOKEN: str | None = None
    #: Asked of whoever founds the first workspace on a fresh server (M3 · C3). Unset —
    #: the default — whoever signs up first founds it, becoming its owner and this
    #: server's administrator, and the boot says so; set, the first-run form asks for it.
    SETUP_TOKEN: str | None = None
    #: Where traces go: an OTLP/HTTP collector. Unset, nothing is traced. OpenTelemetry's
    #: SDK reads these two itself, from the process environment; they are declared here
    #: only so a `.env` file can set them as it sets everything else, and
    #: `lib/telemetry.py` hands a value from there to the SDK when the environment has
    #: none. Every other `OTEL_*` variable is the SDK's alone.
    OTEL_EXPORTER_OTLP_ENDPOINT: str | None = None
    OTEL_EXPORTER_OTLP_HEADERS: str | None = None

    AGENT_RUNNER: Literal["disabled", "coolify"] = "disabled"
    #: Where the runner's API lives. Deliberately not COOLIFY_URL: Coolify injects that
    #: name into every container it runs, set to that container's own address, so a Blob
    #: deployed on Coolify would read its own URL and aim the runner at itself. The one
    #: environment where this feature is most likely to be used is the one where that
    #: name cannot be used.
    COOLIFY_API_URL: str | None = None
    COOLIFY_TOKEN: str | None = None
    COOLIFY_PROJECT_UUID: str | None = None
    COOLIFY_SERVER_UUID: str | None = None
    #: Which Docker destination on that server. Only required when the server has more
    #: than one — Coolify refuses the create outright in that case rather than picking,
    #: so it is optional here and sent only when set. Point it at the same destination
    #: Blob itself runs on, so an agent shares the network its workspace is reachable on.
    COOLIFY_DESTINATION_UUID: str | None = None
    COOLIFY_ENVIRONMENT: str = "production"
    AGENT_DEPLOY_TIMEOUT_SEC: float = 30.0

    # A terminal inside a hosted agent's container, for the setup that is not a form: a
    # device-code login, a prompt file, a broken install. Blob never holds the Docker
    # socket for this — it holds an SSH key that the far end's forced command confines to
    # one `docker exec`. See plugins/shell.py and docs/agent-terminal.md.
    AGENT_SHELL: Literal["disabled", "ssh"] = "disabled"
    AGENT_SHELL_HOST: str | None = None
    AGENT_SHELL_PORT: int = 22
    AGENT_SHELL_USER: str = "root"
    #: The private key, inline. Escaped newlines are accepted, because a key pasted into
    #: a dashboard field arrives that way about half the time.
    AGENT_SHELL_KEY: str | None = None
    #: What the host must prove it is: an `ssh-keyscan` line, or the `type key` half of
    #: one. Required — see the module docstring for why there is no way to skip it.
    AGENT_SHELL_HOST_KEY: str | None = None
    AGENT_SHELL_CONNECT_TIMEOUT_SEC: float = 15.0
    #: A terminal nobody is typing at is a held connection and an open root shell. Closed
    #: after this long with no input, which is a session an operator walked away from.
    AGENT_SHELL_IDLE_SEC: float = 900.0
    #: Wall clock, regardless of activity. A long-running job belongs in the agent, not in
    #: a browser tab that has to stay open.
    AGENT_SHELL_MAX_SEC: float = 4 * 60 * 60.0
    #: Concurrent terminals per process. Each is an SSH connection and a PTY.
    AGENT_SHELL_MAX_SESSIONS: int = 8

    # An AG-UI agent is called when it is mentioned and answers over an event stream.
    # Every one of these is a containment bound rather than a tuning knob: a mentioned
    # agent runs in the worker, so an agent that hangs or floods must cost a bounded
    # amount of somebody else's latency.
    #: Whole run, wall clock. After this the run card says failed, and why.
    AGUI_TIMEOUT_SEC: float = 120.0
    #: Between events. Catches an agent that opened a stream and then stopped talking.
    AGUI_READ_TIMEOUT_SEC: float = 30.0
    #: How much conversation the agent is given when it is mentioned outside a thread.
    AGUI_HISTORY_LIMIT: int = 30
    AGUI_MAX_EVENTS: int = 5_000
    AGUI_MAX_BYTES: int = 2 * 1024 * 1024
    #: What one run may hand over as files (`blob.file.*` events), all of them together.
    #: Held in the worker until the stream ends, so this is a memory bound as much as a
    #: size limit; each file must also fit the workspace's own upload limit.
    AGUI_MAX_FILE_BYTES: int = 25 * 1024 * 1024
    #: The hard wall on one run, idle or not. The idle timeouts above catch an agent
    #: that stopped talking; this catches one that keeps talking forever — and it is
    #: what lets real multi-minute agent work exist at all, where the old shape made
    #: AGUI_TIMEOUT_SEC a 120-second ceiling on the whole run.
    AGUI_MAX_RUN_SEC: float = 600.0
    #: One call to a tool on an MCP server an admin connected (ADR 0027), end to end. A
    #: run's own wall clock bounds it too: a call never outlives the run that made it.
    MCP_CALL_TIMEOUT_SEC: float = 60.0
    #: Listing a server's tools when an admin connects or refreshes it, every page.
    MCP_LIST_TIMEOUT_SEC: float = 20.0
    #: How many hops an agent's reply may carry a chain past the person who started it,
    #: server-wide. The ceiling over every workspace's `agent_chain_max_depth`: 0 turns
    #: agent-to-agent off for the whole server, whatever a policy row says. ADR 0013.
    AGENT_CHAIN_MAX_DEPTH: int = 4
    #: Allow an app endpoint on a private address, over plain HTTP.
    #:
    #: Off by default and it should stay off on anything public: the guard it relaxes is
    #: what stops an admin registering an app URL that makes this server fetch its own
    #: network — a database, a Redis, a cloud metadata endpoint.
    #:
    #: It exists because self-hosting has a case the guard was not written for. An agent
    #: running in a container beside this one, on a network only these two share, is
    #: reached the same way Postgres and MinIO are, and requiring a public hostname and a
    #: certificate for that hop means requiring public DNS and a working ACME pipeline to
    #: talk to something one hop away. Turning this on is a statement that the operator
    #: controls the network the app sits on.
    AGENT_ALLOW_PRIVATE_ENDPOINTS: bool = False
    #: Every response carries a Content-Security-Policy and the usual hardening headers
    #: (see `lib/security_headers.py`). Off only for an operator whose proxy sets its own
    #: — two policies on one response are enforced as their intersection, which is how a
    #: working deployment breaks the day the proxy's policy is loosened.
    SECURITY_HEADERS: bool = True
    #: Extra origins for `connect-src` and `img-src`, space-separated, for a deployment
    #: whose object storage or previews live somewhere the policy cannot infer from
    #: `S3_PUBLIC_ENDPOINT`.
    CSP_EXTRA_SOURCES: str = ""

    LIVEKIT_URL: str | None = None
    LIVEKIT_API_KEY: str | None = None
    LIVEKIT_API_SECRET: str | None = None

    #: Where *this process* reaches LiveKit's API, when that is not where browsers do.
    #: `LIVEKIT_URL` is the public `wss://` address; inside the stack the server is
    #: `http://livekit:7880`, which needs no DNS, no TLS and no trip out through the proxy.
    #: Empty means the same place the browser goes.
    LIVEKIT_API_URL: str | None = None

    #: Janus, when it is running as a service in this stack (`COMPOSE_PROFILES=janus`).
    #:
    #: The URL is internal on purpose — `http://janus:8642/v1/agui` on the `blob-agents`
    #: network — and it never reaches `_assert_reachable`, which is the SSRF guard on the
    #: *registration routes*. Blob composes this from its own settings rather than taking
    #: it from anybody, so the exemption is a property of where the code path starts.
    JANUS_AGUI_URL: str | None = None
    #: Shared with the Janus service, which reads it as BLOB_SIGNING_SECRET. One value in
    #: the operator's .env read by both sides, because a container's environment is static
    #: and cannot be told a secret Blob generated after it started.
    JANUS_SIGNING_SECRET: str | None = None
    #: The bearer for Janus's own API — the same value the compose file hands the `janus`
    #: service as `API_SERVER_KEY`. The signing secret authenticates a *run*; this
    #: authenticates everything else Janus exposes, `GET`/`PUT /v1/config` included, which
    #: is what the console's Janus page reads and writes.
    #:
    #: A setting, never a request field. It is full control of that API, so the address it
    #: is sent to is composed from `JANUS_AGUI_URL` and can never come from a caller —
    #: see `services/janus_console.api_base`.
    JANUS_API_SERVER_KEY: str | None = None
    #: What people type after `@`. The slug stays `janus`; only the name is configurable.
    JANUS_AGENT_NAME: str = "Janus"

    @field_validator(
        "SMTP_USER",
        "SMTP_PASS",
        "MAIL_REPLY_TO",
        "IMAP_HOST",
        "IMAP_USER",
        "IMAP_PASS",
        "VAPID_PUBLIC_KEY",
        "VAPID_PRIVATE_KEY",
        "WEB_DIST",
        "TRANSLATION_BASE_URL",
        "TRANSLATION_API_KEY",
        # `.env.example` ships these with nothing after the equals, which is how you show
        # that a setting exists and is optional. Without this they arrive as `""`, which
        # is falsy — harmless everywhere the code writes `X or default`, and wrong in
        # `lib/llm._takes_strict_json_schema`, which asks `is None` to mean "no override,
        # so this really is OpenAI". An operator who copied the example file and set
        # `LLM_PROVIDER=openai` was silently getting the weaker JSON hint on every
        # summary, and nothing failed to say so.
        "LLM_API_KEY",
        "LLM_BASE_URL",
        "LLM_MODEL",
        "STT_BASE_URL",
        "STT_API_KEY",
        "BACKUP_S3_BUCKET",
        "SETUP_TOKEN",
        "COOLIFY_API_URL",
        "COOLIFY_TOKEN",
        "COOLIFY_PROJECT_UUID",
        "COOLIFY_SERVER_UUID",
        "COOLIFY_DESTINATION_UUID",
        "AGENT_SHELL_HOST",
        "AGENT_SHELL_KEY",
        "AGENT_SHELL_HOST_KEY",
        "JANUS_AGUI_URL",
        "JANUS_SIGNING_SECRET",
        "JANUS_API_SERVER_KEY",
    )
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return value or None

    # Not folded into `_blank_is_none` above: that validator returns None for a blank
    # value, and this field is `str`, not `str | None` — every caller downstream, above
    # all `services/janus_agent.manifest()`, assumes a real name. Before this validator, a
    # blank `JANUS_AGENT_NAME=` in an env file reached `Manifest.name`, a
    # `Field(min_length=1, max_length=80)`, as `""`, and pydantic's ValidationError is not
    # an AppError — `services/signup.py` re-raises anything that is not a unique
    # violation, so the first signup on a misconfigured instance returned 500 with no
    # workspace created.
    @field_validator("JANUS_AGENT_NAME")
    @classmethod
    def _blank_janus_name_is_default(cls, value: str) -> str:
        return value if value.strip() else "Janus"

    @model_validator(mode="after")
    def _no_public_storage_login_in_production(self) -> Settings:
        """Refuse to start in production on the storage login printed in this repo.

        `blobadmin` / `blobadmin123` are the development defaults, and they were also what
        the production compose fell back to — so a deployment that never set the pair ran
        MinIO with a root login anyone can read on GitHub, behind a bucket hostname that is
        public by design. Both production instances were found that way on 2026-10-09.
        Failing at boot is the only place the mistake cannot be missed: the app was
        otherwise perfectly happy, and so was every health check.
        """
        if not self.is_prod:
            return self
        defaults = {"blobadmin", "blobadmin123"}
        if (
            not self.S3_ACCESS_KEY
            or not self.S3_SECRET_KEY
            or self.S3_ACCESS_KEY in defaults
            or self.S3_SECRET_KEY in defaults
        ):
            raise ValueError(
                "S3_ACCESS_KEY and S3_SECRET_KEY are unset or still the development "
                "defaults. Set both to your own values (the same pair MinIO's root login "
                "uses, if you run the bundled MinIO) before starting in production."
            )
        return self

    @property
    def is_prod(self) -> bool:
        return self.NODE_ENV == "production"

    @property
    def is_test(self) -> bool:
        return self.NODE_ENV == "test"

    @property
    def s3_public_endpoint(self) -> str:
        return self.S3_PUBLIC_ENDPOINT or self.S3_ENDPOINT

    @property
    def agent_hosting_enabled(self) -> bool:
        """Every piece has to be present, or a deploy fails halfway through."""
        return self.AGENT_RUNNER == "coolify" and all(
            (
                self.COOLIFY_API_URL,
                self.COOLIFY_TOKEN,
                self.COOLIFY_PROJECT_UUID,
                self.COOLIFY_SERVER_UUID,
            )
        )

    @property
    def agent_shell_enabled(self) -> bool:
        """All four, or off.

        The host key is in here rather than checked at connect time so that a server
        missing it reports "the terminal is not set up" — which is true and actionable —
        instead of offering a button that fails with a host-key error every time, which
        reads as an attack rather than as a blank field.
        """
        return self.AGENT_SHELL == "ssh" and all(
            (self.AGENT_SHELL_HOST, self.AGENT_SHELL_KEY, self.AGENT_SHELL_HOST_KEY)
        )

    @property
    def reply_by_email_enabled(self) -> bool:
        return bool(self.IMAP_HOST and self.IMAP_USER and self.IMAP_PASS)

    @property
    def reply_to_address(self) -> str:
        return self.MAIL_REPLY_TO or parseaddr(self.MAIL_FROM)[1]

    @property
    def push_enabled(self) -> bool:
        return bool(self.VAPID_PUBLIC_KEY and self.VAPID_PRIVATE_KEY)

    @property
    def sqlalchemy_url(self) -> str:
        """SQLAlchemy wants the driver named in the scheme; the env carries a plain URL."""
        url = self.DATABASE_URL
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            url = "postgresql+asyncpg://" + url[len("postgresql://") :]
        return url


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()


def served_commit() -> str | None:
    """The commit this process serves, normalised, or None when nobody said.

    One place for the trimming because two callers need the same answer: `/readyz`,
    which the deploy job reads to verify what actually shipped, and `bootstrap`, which
    "What's new" reads. A host that pads the value or pastes a long one must not make the
    two disagree about which build this is.
    """
    return (settings.BLOB_IMAGE_COMMIT or settings.SOURCE_COMMIT or "").strip()[:40] or None
