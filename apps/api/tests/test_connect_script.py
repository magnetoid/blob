"""The one line that connects an agent: what the server serves, and what `sh` does with it.

The script runs on machines this repository never sees, under whatever `sh` and Python they
have, so most of this runs it for real — against a fake `uv`, a fake `python3` — rather than
reading it.
"""

from __future__ import annotations

import ast
import shutil
import subprocess
from pathlib import Path

import pytest

from blob_api.config import settings
from blob_api.tools import agent_bridge, connect_script

from .helpers import Client

SHELLS = [name for name in ("sh", "dash", "bash") if shutil.which(name)]


def run(
    script: str, home: Path, path: Path, shell: str = "sh", **env: str
) -> subprocess.CompletedProcess[str]:
    """Pipe the script into a shell the way the copied command does, with only `path` and
    the system's own tools to find."""
    found = shutil.which(shell)
    assert found
    return subprocess.run(
        [found],
        input=script,
        text=True,
        capture_output=True,
        timeout=60,
        env={"HOME": str(home), "PATH": f"{path}:{tools(home)}", **env},
    )


def tools(home: Path) -> Path:
    """The ordinary tools the script uses and nothing else, so no real Python or uv is found."""
    folder = home.parent / "tools"
    if not folder.exists():
        folder.mkdir()
        for name in ("cat", "mkdir", "mv", "uname"):
            real = shutil.which(name)
            assert real
            (folder / name).symlink_to(real)
    return folder


def stub(folder: Path, name: str, body: str) -> None:
    folder.mkdir(exist_ok=True)
    program = folder / name
    program.write_text(f"#!/bin/sh\n{body}\n")
    program.chmod(0o755)


@pytest.fixture
def home(tmp_path: Path) -> Path:
    folder = tmp_path / "home"
    folder.mkdir()
    return folder


@pytest.fixture
def bin_(tmp_path: Path) -> Path:
    folder = tmp_path / "bin"
    folder.mkdir()
    return folder


SCRIPT = connect_script.render("https://chat.example.com/")


class TestServingIt:
    async def test_a_terminal_with_no_session_may_fetch_it(self, client: Client) -> None:
        answer = await client.get("/api/agents/connect")

        assert answer.status == 200
        assert str(answer.body).startswith("#!/bin/sh")
        assert settings.PUBLIC_URL in str(answer.body)

    async def test_its_neighbours_stay_closed(self, client: Client) -> None:
        # The pair is exact: `/api/agents/mine` mints credentials.
        for path in ("/api/agents", "/api/agents/mine", "/api/agents/connect/x"):
            assert (await client.get(path)).status == 401, path


class TestRunningIt:
    @pytest.mark.parametrize("shell", SHELLS)
    def test_it_runs_the_bridge_with_the_token_in_its_environment(
        self, home: Path, bin_: Path, shell: str
    ) -> None:
        stub(bin_, "uv", 'echo "args: $*"; echo "env: $BLOB_URL $BLOB_BOT_TOKEN"')

        done = run(SCRIPT, home, bin_, shell, BLOB_BOT_TOKEN="blob-bot-abc")

        assert done.returncode == 0, done.stderr
        assert "env: https://chat.example.com blob-bot-abc" in done.stdout
        bridge = home / ".blob" / "agent_bridge.py"
        # Never an argument: those are there for anybody on the machine to list.
        [args] = [line for line in done.stdout.splitlines() if line.startswith("args:")]
        assert args.endswith(str(bridge))
        assert "blob-bot-abc" not in args
        # The bridge arrives whole, whatever quoting is in it.
        assert bridge.read_text() == Path(agent_bridge.__file__).read_text()

    def test_without_the_token_it_says_so_and_touches_nothing(self, home: Path, bin_: Path) -> None:
        done = run(SCRIPT, home, bin_)

        assert done.returncode == 1
        assert "Copy the whole command" in done.stderr
        assert list(home.iterdir()) == []

    def test_a_download_that_stops_half_way_runs_nothing(self, home: Path, bin_: Path) -> None:
        stub(bin_, "uv", "echo ran")
        for share in (0.2, 0.5, 0.98):
            part = SCRIPT[: int(len(SCRIPT) * share)]
            done = run(part, home, bin_, BLOB_BOT_TOKEN="t")
            assert "ran" not in done.stdout
            assert list(home.iterdir()) == []

    def test_without_uv_it_makes_its_own_environment_once(self, home: Path, bin_: Path) -> None:
        # The stand-in for Python makes the environment its `venv` would, with itself in it.
        stub(
            bin_,
            "python3",
            f"""case "$*" in
  *version_info*) exit 0 ;;
  "-m venv"*) for last; do :; done; {shutil.which("mkdir")} -p "$last/bin"
    {shutil.which("cat")} "$0" > "$last/bin/python"
    {shutil.which("chmod")} 755 "$last/bin/python" ;;
  *"pip install"*) echo installed; : > "$HOME/installed" ;;
  *"import httpx"*) [ -e "$HOME/installed" ] ;;
  *) echo "ran $1" ;;
esac""",
        )

        first = run(SCRIPT, home, bin_, BLOB_BOT_TOKEN="t")
        again = run(SCRIPT, home, bin_, BLOB_BOT_TOKEN="t")

        bridge = home / ".blob" / "agent_bridge.py"
        assert first.stdout.splitlines() == ["installed", f"ran {bridge}"], first.stderr
        assert again.stdout.splitlines() == [f"ran {bridge}"], again.stderr

    def test_with_no_python_at_all_it_says_what_to_install(self, home: Path, bin_: Path) -> None:
        done = run(SCRIPT, home, bin_, BLOB_BOT_TOKEN="t")

        assert done.returncode == 1
        assert "Python 3.9 or newer" in done.stderr

    def test_a_python_that_is_too_old_is_passed_over(self, home: Path, bin_: Path) -> None:
        stub(bin_, "python3", "exit 1")
        stub(
            bin_,
            "python3.12",
            'case "$*" in *version_info*) exit 0 ;; *) echo 3.12; exit 1 ;; esac',
        )

        done = run(SCRIPT, home, bin_, BLOB_BOT_TOKEN="t")

        # It got as far as asking the newer one for an environment.
        assert "3.12" in done.stdout


class TestWhatItIsFilledInWith:
    def test_an_address_is_quoted_for_the_shell(self, home: Path, bin_: Path) -> None:
        stub(bin_, "uv", 'echo "$BLOB_URL"')
        script = connect_script.render.__wrapped__("https://x.example/$(touch pwned)'\"")

        done = run(script, home, bin_, BLOB_BOT_TOKEN="t")

        assert done.stdout.strip() == "https://x.example/$(touch pwned)'\""


def test_the_bridge_needs_no_more_than_python_3_9() -> None:
    """A Mac comes with 3.9, and the bridge is run by whatever is there, not by the server's
    own Python."""
    source = Path(agent_bridge.__file__).read_text()

    ast.parse(source, feature_version=(3, 9))
    # `str | None` parses there and then fails; an annotation that is never evaluated does not.
    assert "from __future__ import annotations" in source
