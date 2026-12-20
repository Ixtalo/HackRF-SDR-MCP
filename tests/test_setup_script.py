"""Unit tests for scripts/setup.sh and .devcontainer/post-create.sh Claude Code support."""

import json
import os
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SETUP_SCRIPT = REPO_ROOT / "scripts" / "setup.sh"
POST_CREATE_SCRIPT = REPO_ROOT / ".devcontainer" / "post-create.sh"


def _make_shim(bin_dir: Path, name: str, log_path: Path, body: str = "") -> Path:
    """Create an executable shim script that records invocations as JSONL."""
    shim = bin_dir / name
    shim.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        f"with open({str(log_path)!r}, 'a', encoding='utf-8') as fh:\n"
        f"    fh.write(json.dumps({{'bin': {name!r}, 'args': sys.argv[1:]}}) + '\\n')\n"
        f"{body}\n"
        "sys.exit(0)\n",
        encoding="utf-8",
    )
    shim.chmod(0o755)
    return shim


def _base_env(tmp_path: Path) -> tuple[Path, dict[str, str], Path]:
    """Create an isolated HOME and PATH with poetry and HackRF tool shims only."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    home_dir = tmp_path / "home"
    home_dir.mkdir()
    log_path = tmp_path / "calls.jsonl"
    _make_shim(bin_dir, "poetry", log_path, "if sys.argv[1:] == ['--version']: print('Poetry 2.0.0')")
    for tool in ("hackrf_info", "hackrf_sweep", "hackrf_transfer"):
        _make_shim(bin_dir, tool, log_path)
    env = os.environ.copy()
    env["HOME"] = str(home_dir)
    env["PATH"] = f"{bin_dir}:/usr/bin:/bin"
    return bin_dir, env, log_path


def _run_setup(args: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(SETUP_SCRIPT), *args], capture_output=True, text=True, env=env, check=False, timeout=120
    )


def _read_invocations(log_path: Path) -> list[dict[str, object]]:
    if not log_path.exists():
        return []
    return [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line]


class TestSetupScript:
    """Verify setup.sh Claude Code CLI provisioning and post-create.sh defaults."""

    def test_setup_script_and_post_create_are_valid_bash(self) -> None:
        for script in (SETUP_SCRIPT, POST_CREATE_SCRIPT):
            res = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True, check=False)
            assert res.returncode == 0, f"{script} syntax error: {res.stderr}"

    def test_help_documents_claude_all_and_skip_claude(self) -> None:
        res = subprocess.run([str(SETUP_SCRIPT), "--help"], capture_output=True, text=True, check=False)
        assert res.returncode == 0
        assert "claude" in res.stdout
        assert "all" in res.stdout
        assert "--skip-claude" in res.stdout

    def test_invalid_client_exits_with_code_2(self) -> None:
        res = subprocess.run(
            [str(SETUP_SCRIPT), "--client", "invalid"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 2

    def test_claude_mode_uses_existing_claude_and_invokes_doctor(self, tmp_path: Path) -> None:
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        home_dir = tmp_path / "home"
        home_dir.mkdir()
        log_path = tmp_path / "calls.jsonl"

        _make_shim(
            bin_dir,
            "poetry",
            log_path,
            "if sys.argv[1:] == ['--version']: print('Poetry 2.0.0')",
        )
        for tool in ("hackrf_info", "hackrf_sweep", "hackrf_transfer"):
            _make_shim(bin_dir, tool, log_path)
        _make_shim(
            bin_dir,
            "claude",
            log_path,
            "if sys.argv[1:] == ['--version']: print('1.0.0')\n"
            "elif sys.argv[1:] == ['mcp', 'list']: print('hackrf-sdr: connected (stdio)')",
        )

        env = os.environ.copy()
        env["HOME"] = str(home_dir)
        env["PATH"] = f"{bin_dir}:{os.environ['PATH']}"

        res = subprocess.run(
            [str(SETUP_SCRIPT), "--client", "claude", "--skip-tests"],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        assert res.returncode == 0, f"stderr: {res.stderr}\nstdout: {res.stdout}"
        assert "Claude Code CLI:" in res.stdout

        poetry_calls = [c["args"] for c in _read_invocations(log_path) if c["bin"] == "poetry"]
        assert ["run", "sdr-mcp", "doctor", "--client", "claude", "--verify-cli"] in poetry_calls
        assert [
            "run",
            "sdr-mcp",
            "provision",
            "--client",
            "claude",
            "--repo-root",
            str(REPO_ROOT),
        ] in poetry_calls
        assert not any("sdr_mcp.agy_config" in " ".join(args) for args in poetry_calls)

    def test_claude_skip_flag_skips_claude_provisioning(self, tmp_path: Path) -> None:
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        home_dir = tmp_path / "home"
        home_dir.mkdir()
        log_path = tmp_path / "calls.jsonl"

        _make_shim(
            bin_dir,
            "poetry",
            log_path,
            "if sys.argv[1:] == ['--version']: print('Poetry 2.0.0')",
        )
        for tool in ("hackrf_info", "hackrf_sweep", "hackrf_transfer"):
            _make_shim(bin_dir, tool, log_path)

        env = os.environ.copy()
        env["HOME"] = str(home_dir)
        env["PATH"] = f"{bin_dir}:/usr/bin:/bin"

        res = subprocess.run(
            [str(SETUP_SCRIPT), "--client", "claude", "--skip-claude", "--skip-tests"],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        assert res.returncode == 0, f"stderr: {res.stderr}\nstdout: {res.stdout}"
        assert "skipped (--skip-claude)" in res.stdout

    def test_claude_skip_flag_does_not_run_installer(self, tmp_path: Path) -> None:
        bin_dir, env, log_path = _base_env(tmp_path)
        _make_shim(bin_dir, "curl", log_path)

        res = _run_setup(["--client", "claude", "--skip-claude", "--skip-tests"], env)
        assert res.returncode == 0, f"stderr: {res.stderr}\nstdout: {res.stdout}"
        assert not any(c["bin"] == "curl" for c in _read_invocations(log_path))

    def test_claude_missing_is_installed_via_official_installer(self, tmp_path: Path) -> None:
        bin_dir, env, log_path = _base_env(tmp_path)
        # The curl shim emits an installer script that drops a claude shim into ~/.local/bin.
        installer = (
            'mkdir -p "$HOME/.local/bin"\n'
            "printf '#!/bin/sh\\necho 1.0.0\\n' > \"$HOME/.local/bin/claude\"\n"
            'chmod +x "$HOME/.local/bin/claude"\n'
        )
        _make_shim(bin_dir, "curl", log_path, f"print({installer!r})")

        res = _run_setup(["--client", "claude", "--skip-tests"], env)
        assert res.returncode == 0, f"stderr: {res.stderr}\nstdout: {res.stdout}"
        assert "Installed claude: 1.0.0" in res.stdout
        curl_calls = [c["args"] for c in _read_invocations(log_path) if c["bin"] == "curl"]
        assert ["-fsSL", "https://claude.ai/install.sh"] in curl_calls

    def test_strict_hw_is_forwarded_to_doctor(self, tmp_path: Path) -> None:
        bin_dir, env, log_path = _base_env(tmp_path)
        _make_shim(bin_dir, "claude", log_path)

        res = _run_setup(["--client", "claude", "--skip-tests", "--strict-hw"], env)
        assert res.returncode == 0, f"stderr: {res.stderr}\nstdout: {res.stdout}"
        poetry_calls = [c["args"] for c in _read_invocations(log_path) if c["bin"] == "poetry"]
        assert [
            "run",
            "sdr-mcp",
            "doctor",
            "--client",
            "claude",
            "--verify-cli",
            "--strict-hw",
        ] in poetry_calls

    def test_shell_post_checks_are_gone(self, tmp_path: Path) -> None:
        bin_dir, env, log_path = _base_env(tmp_path)
        _make_shim(bin_dir, "claude", log_path)

        res = _run_setup(["--client", "claude", "--skip-tests"], env)
        assert res.returncode == 0, f"stderr: {res.stderr}\nstdout: {res.stdout}"
        claude_calls = [c["args"] for c in _read_invocations(log_path) if c["bin"] == "claude"]
        assert ["mcp", "list"] not in claude_calls

    def test_all_mode_provisions_opencode_agy_and_claude(self, tmp_path: Path) -> None:
        bin_dir, env, log_path = _base_env(tmp_path)
        _make_shim(
            bin_dir,
            "opencode",
            log_path,
            "if sys.argv[1:] == ['debug', 'config']: print('{\"hackrf-sdr\": {}}')",
        )
        _make_shim(bin_dir, "agy", log_path)
        _make_shim(bin_dir, "claude", log_path)

        res = _run_setup(["--client", "all", "--skip-tests"], env)
        assert res.returncode == 0, f"stderr: {res.stderr}\nstdout: {res.stdout}"
        for header in ("OpenCode CLI:", "Antigravity CLI (agy", "Claude Code CLI:"):
            assert header in res.stdout

        poetry_calls = [c["args"] for c in _read_invocations(log_path) if c["bin"] == "poetry"]
        assert ["run", "sdr-mcp", "doctor", "--client", "all", "--verify-cli"] in poetry_calls
        assert [
            "run",
            "sdr-mcp",
            "provision",
            "--client",
            "all",
            "--repo-root",
            str(REPO_ROOT),
        ] in poetry_calls

    def test_post_create_defaults_to_all_clients(self) -> None:
        text = POST_CREATE_SCRIPT.read_text(encoding="utf-8")
        assert "./scripts/setup.sh --client all --skip-tests" in text
