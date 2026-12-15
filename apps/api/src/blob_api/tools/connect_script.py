"""The script behind the one line that connects an agent on somebody's own machine.

    curl -fsSL https://chat.example.com/api/agents/connect \\
      | BLOB_BOT_TOKEN=… BLOB_SIGNING_SECRET=… sh

Connecting an agent used to be a download and seven lines to paste, and each line was a
place to stop: a Python too old, a package not installed, an address to change. This does
all of it. It writes `agent_bridge.py` under `~/.blob`, finds something to run it with, and
runs it.

**It carries no credential**, so anybody may read it — the token and the signing secret are
in the line a person copies, handed to `sh` in its environment rather than as arguments,
which other people on the machine could list. The server fills in one thing, its own
address, from its own configuration and never from the request.

Plain `sh`, because that is what every Mac and Linux machine has. The whole of it is one
function called on the last line, so a download that stops half way runs nothing.
"""

from __future__ import annotations

import shlex
from functools import lru_cache
from pathlib import Path

_BRIDGE = Path(__file__).resolve().parent / "agent_bridge.py"

#: Ends the copy of the bridge inside the script; a line of its own that the bridge, being
#: Python, cannot contain by accident.
_END = "BLOB_AGENT_BRIDGE_END"

_SCRIPT = r"""#!/bin/sh
# Connects the agent on this machine to Blob. Copy the whole command from Blob: it carries
# the agent's token, and this script does not.
set -eu

blob_connect() {
  BLOB_URL=@BLOB_URL@
  if [ -z "${BLOB_BOT_TOKEN:-}" ]; then
    echo "The agent's token is missing. Copy the whole command from Blob and run it again." >&2
    exit 1
  fi
  export BLOB_URL BLOB_BOT_TOKEN

  umask 077
  home="${BLOB_AGENT_HOME:-$HOME/.blob}"
  bridge="$home/agent_bridge.py"
  mkdir -p "$home"
  cat > "$bridge.$$" <<'@END@'
@BRIDGE@
@END@
  mv -f "$bridge.$$" "$bridge"

  # uv brings its own Python, so it works where the machine's is too old or missing.
  if command -v uv >/dev/null 2>&1; then
    exec uv run --quiet --no-project --python '>=3.9' \
      --with httpx --with 'websockets>=14' "$bridge" </dev/null
  fi

  python=$(blob_python) || {
    echo "This needs Python 3.9 or newer, and there is none here. This installs what it needs:" >&2
    echo "  curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
    echo "Then open a new terminal and run the command from Blob again." >&2
    exit 1
  }
  if ! "$home/venv/bin/python" -c 'import httpx, websockets' >/dev/null 2>&1; then
    echo "Setting up, once..." >&2
    "$python" -m venv --clear "$home/venv" || {
      echo "Python could not make an environment in $home/venv." >&2
      echo "On Debian and Ubuntu, 'sudo apt install python3-venv' is what is missing." >&2
      exit 1
    }
    "$home/venv/bin/python" -m pip install --quiet --disable-pip-version-check \
      httpx 'websockets>=14'
  fi
  exec "$home/venv/bin/python" "$bridge" </dev/null
}

# The first Python here that is new enough.
blob_python() {
  for name in python3 python3.14 python3.13 python3.12 python3.11 python3.10 python; do
    found=$(command -v "$name" 2>/dev/null) || continue
    # A Mac without Apple's developer tools has a python3 that only offers to install them.
    if [ "$found" = /usr/bin/python3 ] && [ "$(uname)" = Darwin ]; then
      xcode-select -p >/dev/null 2>&1 || continue
    fi
    if "$found" -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
      echo "$found"
      return 0
    fi
  done
  return 1
}

blob_connect
"""


@lru_cache(maxsize=1)
def render(blob_url: str) -> str:
    """The script for the Blob at `blob_url`, with this version's bridge inside it."""
    bridge = _BRIDGE.read_text(encoding="utf-8").rstrip("\n")
    if _END in bridge.splitlines():  # pragma: no cover — a bridge that ended the script early
        raise RuntimeError("the bridge contains the line that ends it")
    return (
        _SCRIPT.replace("@BLOB_URL@", shlex.quote(blob_url.rstrip("/")))
        .replace("@END@", _END)
        .replace("@BRIDGE@", bridge)
    )
