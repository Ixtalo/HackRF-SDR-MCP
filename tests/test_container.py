"""Unit tests for Containerfile, .containerignore, and podman-run.sh."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTAINERFILE = REPO_ROOT / "Containerfile"
CONTAINERIGNORE = REPO_ROOT / ".containerignore"
PODMAN_RUN = REPO_ROOT / "podman-run.sh"


def _make_fake_podman(bin_dir: Path, log_path: Path) -> Path:
    """Create an executable fake podman shim that logs every argv list as JSONL."""
    shim = bin_dir / "podman"
    shim.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        f"log_file = {str(log_path)!r}\n"
        "args = sys.argv[1:]\n"
        "with open(log_file, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(json.dumps(args) + '\\n')\n"
        "if args[:2] == ['image', 'exists']:\n"
        "    sys.exit(0 if os.environ.get('FAKE_PODMAN_IMAGE_EXISTS', '1') == '1' else 1)\n"
        "if args[:2] == ['image', 'inspect']:\n"
        "    if os.environ.get('FAKE_PODMAN_INSPECT_FAIL') == '1':\n"
        "        sys.exit(125)\n"
        "    sys.stdout.write(os.environ.get('FAKE_PODMAN_IMAGE_CREATED', '4102444800') + '\\n')\n"
        "    sys.exit(0)\n"
        "if args[:1] == ['build']:\n"
        "    target = os.environ.get('FAKE_PODMAN_MUTATE_SCRIPT')\n"
        "    if target:\n"
        "        head, _, rest = open(target, encoding='utf-8').read().partition('\\n')\n"
        "        open(target, 'w', encoding='utf-8').write(head + '\\n# ' + 'x' * 500 + '\\n' + rest)\n"
        "    sys.stdout.write('fake-build-stdout\\n')\n"
        "sys.exit(0)\n",
        encoding="utf-8",
    )
    shim.chmod(0o755)
    return shim


def _read_calls(log_path: Path) -> list[list[str]]:
    if not log_path.exists():
        return []
    return [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line]


def _run_wrapper(
    args: list[str],
    shim: Path,
    usb_dir: Path,
    extra_env: dict[str, str] | None = None,
    *,
    bare: bool = False,
    script: Path = PODMAN_RUN,
) -> subprocess.CompletedProcess[str]:
    """Run podman-run.sh; adds --server unless bare or a mode flag is given (full is the default)."""
    if not bare and "--full" not in args and "--server" not in args:
        args = ["--server", *args]
    env = os.environ.copy()
    env.pop("SDR_RUNS_ROOT", None)
    env.pop("SDR_MAX_DISK_GIB", None)
    env.pop("SDR_RUN_DATE", None)
    env.pop("IMAGE_NAME", None)
    env.pop("PODMAN_SELINUX_DISABLE", None)
    env.pop("PODMAN_AUTO_REBUILD", None)
    env["PODMAN_BIN"] = str(shim)
    env["HACKRF_USB_BUS_DIR"] = str(usb_dir)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [str(script), *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


class TestContainerfile:
    """Verify hardening, multi-stage layout, and runtime defaults in Containerfile."""

    def test_exists_and_uses_multistage_qualified_base_image(self) -> None:
        assert CONTAINERFILE.is_file()
        text = CONTAINERFILE.read_text(encoding="utf-8")
        assert "FROM docker.io/library/python:3.13-slim-trixie AS builder" in text
        assert "FROM docker.io/library/python:3.13-slim-trixie AS runtime" in text

    def test_installs_hackrf_tools_and_sets_non_root_runtime(self) -> None:
        text = CONTAINERFILE.read_text(encoding="utf-8")
        assert "hackrf" in text
        assert "usbutils" in text
        assert "USER 1000:1000" in text
        assert "PYTHONUNBUFFERED=1" in text
        assert "PYTHONDONTWRITEBYTECODE=1" in text
        assert "SDR_RUNS_ROOT=/data/sdr_runs" in text
        assert 'CMD ["python", "-m", "sdr_mcp.server"]' in text


class TestFullStage:
    """Verify the all-in-one 'full' stage (server + claude + agy + opencode) and its build cache layout."""

    CLIENT_URLS = {
        "CLAUDE": "https://claude.ai/install.sh",
        "AGY": "https://antigravity.google/cli/install.sh",
        "OPENCODE": "https://opencode.ai/v2/install",
    }

    @staticmethod
    def _stage(text: str, name: str) -> str:
        parts = re.split(r"^FROM .* AS (\w+)$", text, flags=re.MULTILINE)
        return dict(zip(parts[1::2], parts[2::2], strict=True))[name]

    def test_full_is_last_stage_and_copies_clients(self) -> None:
        text = CONTAINERFILE.read_text(encoding="utf-8")
        assert "FROM runtime AS full" in text
        assert text.index("AS clients") < text.index("AS full")
        assert re.findall(r"^FROM .* AS (\w+)$", text, flags=re.MULTILINE)[-1] == "full"
        assert "COPY --from=clients" in self._stage(text, "full")

    def test_each_client_has_its_own_cached_layer_with_refresh_arg(self) -> None:
        clients = self._stage(CONTAINERFILE.read_text(encoding="utf-8"), "clients")
        runs = [r for r in re.split(r"^(?=RUN )", clients, flags=re.MULTILINE) if r.startswith("RUN ")]
        for name, url in self.CLIENT_URLS.items():
            assert f"ARG {name}_REFRESH" in clients
            matching = [r for r in runs if url in r]
            assert len(matching) == 1, f"{url} must be installed in exactly one RUN layer"
            assert sum(u in matching[0] for u in self.CLIENT_URLS.values()) == 1

    def test_clients_stage_is_independent_of_project_sources(self) -> None:
        clients = self._stage(CONTAINERFILE.read_text(encoding="utf-8"), "clients")
        assert "COPY" not in clients
        assert "sdr_mcp" not in clients

    def test_apt_installs_use_cache_mounts(self) -> None:
        text = CONTAINERFILE.read_text(encoding="utf-8")
        for stage in ("clients", "full"):
            body = self._stage(text, stage)
            assert "--mount=type=cache,target=/var/cache/apt" in body

    def test_server_image_stays_free_of_client_installers(self) -> None:
        runtime = self._stage(CONTAINERFILE.read_text(encoding="utf-8"), "runtime")
        assert "install.sh" not in runtime
        assert "opencode.ai" not in runtime
        assert 'CMD ["python", "-m", "sdr_mcp.server"]' in runtime

    @pytest.mark.parametrize("name", ["mcp.json", "opencode.jsonc", "agy_mcp_config.json"])
    def test_client_configs_launch_server_without_poetry(self, name: str) -> None:
        text = (REPO_ROOT / "container" / name).read_text(encoding="utf-8")
        assert "sdr_mcp.server" in text
        assert "poetry" not in text

    def test_entrypoint_exists_and_is_valid_bash(self) -> None:
        entry = REPO_ROOT / "container" / "entrypoint.sh"
        assert os.access(entry, os.X_OK)
        proc = subprocess.run(["bash", "-n", str(entry)], capture_output=True, text=True, check=False)
        assert proc.returncode == 0, proc.stderr


class TestContainerignore:
    """Verify .containerignore excludes local artifacts, secrets, and caches."""

    @pytest.mark.parametrize(
        "pattern",
        [".git", ".venv", ".devcontainer", "sdr_runs", "*.log", "repomix-*.xml"],
    )
    def test_excludes_expected_patterns(self, pattern: str) -> None:
        assert CONTAINERIGNORE.is_file()
        lines = [line.strip() for line in CONTAINERIGNORE.read_text(encoding="utf-8").splitlines()]
        assert any(line == pattern or line == f"{pattern}/" for line in lines)


class TestPodmanRunScript:
    """Verify podman-run.sh CLI parsing, image builds, hardening flags, and USB handling."""

    @pytest.fixture
    def fake_env(self, tmp_path: Path) -> dict[str, Any]:
        log_path = tmp_path / "podman_calls.jsonl"
        shim = _make_fake_podman(tmp_path, log_path)
        usb_dir = tmp_path / "usb"
        usb_dir.mkdir()
        runs_dir = tmp_path / "runs"
        return {
            "shim": shim,
            "log_path": log_path,
            "usb_dir": usb_dir,
            "runs_dir": runs_dir,
        }

    def test_script_is_executable_and_valid_bash(self) -> None:
        assert PODMAN_RUN.is_file()
        assert os.access(PODMAN_RUN, os.X_OK)
        proc = subprocess.run(["bash", "-n", str(PODMAN_RUN)], capture_output=True, text=True, check=False)
        assert proc.returncode == 0, proc.stderr

    def test_script_passes_shellcheck(self) -> None:
        shellcheck = shutil.which("shellcheck")
        if shellcheck is None:
            pytest.skip("shellcheck not installed")
        proc = subprocess.run([shellcheck, str(PODMAN_RUN)], capture_output=True, text=True, check=False)
        assert proc.returncode == 0, proc.stdout + proc.stderr

    def test_default_run_hardens_container_and_keeps_stdout_clean(self, fake_env: dict[str, Any]) -> None:
        proc = _run_wrapper(
            ["--runs-dir", str(fake_env["runs_dir"])],
            fake_env["shim"],
            fake_env["usb_dir"],
        )

        assert proc.returncode == 0, proc.stderr
        assert proc.stdout == ""
        calls = _read_calls(fake_env["log_path"])
        assert [c[0] for c in calls] == ["image", "image", "run"]
        assert calls[0] == ["image", "exists", "localhost/hackrf-sdr-mcp:latest"]
        assert calls[1] == [
            "image",
            "inspect",
            "--format",
            "{{.Created.Unix}}",
            "localhost/hackrf-sdr-mcp:latest",
        ]

        run_cmd = calls[-1]
        for flag in (
            "--rm",
            "-i",
            "--init",
            "--network=none",
            "--read-only",
            "--tmpfs=/tmp:rw,noexec,nosuid,size=64m",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            f"--volume={fake_env['runs_dir'].resolve()}:/data/sdr_runs:rw",
            f"--volume={fake_env['usb_dir']}:/dev/bus/usb:rw,dev,rslave",
            "localhost/hackrf-sdr-mcp:latest",
        ):
            assert flag in run_cmd
        assert "-t" not in run_cmd
        assert "-e" in run_cmd
        assert "SDR_RUNS_ROOT=/data/sdr_runs" in run_cmd
        assert "SDR_MAX_DISK_GIB=5.0" in run_cmd
        if os.geteuid() != 0:
            assert "--userns=keep-id:uid=1000,gid=1000" in run_cmd
            assert "--group-add=keep-groups" in run_cmd

    def test_auto_builds_missing_image_and_redirects_build_output_to_stderr(
        self, fake_env: dict[str, Any]
    ) -> None:
        proc = _run_wrapper(
            ["--runs-dir", str(fake_env["runs_dir"])],
            fake_env["shim"],
            fake_env["usb_dir"],
            extra_env={"FAKE_PODMAN_IMAGE_EXISTS": "0"},
        )

        assert proc.returncode == 0, proc.stderr
        assert proc.stdout == ""
        assert "fake-build-stdout" in proc.stderr
        calls = _read_calls(fake_env["log_path"])
        assert [c[0] for c in calls] == ["image", "build", "run"]
        assert calls[1] == [
            "build",
            "--target",
            "runtime",
            "-f",
            str(CONTAINERFILE),
            "-t",
            "localhost/hackrf-sdr-mcp:latest",
            str(REPO_ROOT),
        ]

    def test_build_only_builds_without_running(self, fake_env: dict[str, Any]) -> None:
        proc = _run_wrapper(
            ["--build-only"],
            fake_env["shim"],
            fake_env["usb_dir"],
        )

        assert proc.returncode == 0, proc.stderr
        assert proc.stdout == ""
        calls = _read_calls(fake_env["log_path"])
        assert [c[0] for c in calls] == ["image", "build"]

    def test_build_flag_forces_rebuild_even_when_image_exists(self, fake_env: dict[str, Any]) -> None:
        proc = _run_wrapper(
            ["--build", "--runs-dir", str(fake_env["runs_dir"])],
            fake_env["shim"],
            fake_env["usb_dir"],
            extra_env={"FAKE_PODMAN_IMAGE_EXISTS": "1"},
        )

        assert proc.returncode == 0, proc.stderr
        calls = _read_calls(fake_env["log_path"])
        assert [c[0] for c in calls] == ["image", "build", "run"]

    def test_rebuilds_when_image_older_than_sources(self, fake_env: dict[str, Any]) -> None:
        proc = _run_wrapper(
            ["--runs-dir", str(fake_env["runs_dir"])],
            fake_env["shim"],
            fake_env["usb_dir"],
            extra_env={"FAKE_PODMAN_IMAGE_CREATED": "0"},
        )

        assert proc.returncode == 0, proc.stderr
        assert proc.stdout == ""
        assert "rebuilding" in proc.stderr.lower()
        calls = _read_calls(fake_env["log_path"])
        assert [c[:2] for c in calls[:2]] == [["image", "exists"], ["image", "inspect"]]
        assert [c[0] for c in calls[2:]] == ["build", "run"]

    def test_skips_rebuild_when_image_newer_than_sources(self, fake_env: dict[str, Any]) -> None:
        proc = _run_wrapper(
            ["--runs-dir", str(fake_env["runs_dir"])],
            fake_env["shim"],
            fake_env["usb_dir"],
            extra_env={"FAKE_PODMAN_IMAGE_CREATED": "4102444800"},
        )

        assert proc.returncode == 0, proc.stderr
        assert "build" not in [c[0] for c in _read_calls(fake_env["log_path"])]

    @pytest.mark.parametrize(
        ("args", "extra_env"),
        [
            (["--no-rebuild"], None),
            ([], {"PODMAN_AUTO_REBUILD": "0"}),
        ],
    )
    def test_no_rebuild_skips_staleness_check(
        self, fake_env: dict[str, Any], args: list[str], extra_env: dict[str, str] | None
    ) -> None:
        proc = _run_wrapper(
            [*args, "--runs-dir", str(fake_env["runs_dir"])],
            fake_env["shim"],
            fake_env["usb_dir"],
            extra_env={"FAKE_PODMAN_IMAGE_CREATED": "0", **(extra_env or {})},
        )

        assert proc.returncode == 0, proc.stderr
        calls = _read_calls(fake_env["log_path"])
        assert [c[0] for c in calls] == ["image", "run"]

    def test_inspect_failure_keeps_existing_image(self, fake_env: dict[str, Any]) -> None:
        proc = _run_wrapper(
            ["--runs-dir", str(fake_env["runs_dir"])],
            fake_env["shim"],
            fake_env["usb_dir"],
            extra_env={"FAKE_PODMAN_INSPECT_FAIL": "1"},
        )

        assert proc.returncode == 0, proc.stderr
        calls = _read_calls(fake_env["log_path"])
        assert [c[0] for c in calls] == ["image", "image", "run"]

    def test_full_builds_full_target_and_runs_interactive_with_network(
        self, fake_env: dict[str, Any], tmp_path: Path
    ) -> None:
        home = tmp_path / "home"
        proc = _run_wrapper(
            ["--full", "--home-dir", str(home), "--runs-dir", str(fake_env["runs_dir"])],
            fake_env["shim"],
            fake_env["usb_dir"],
            extra_env={"FAKE_PODMAN_IMAGE_EXISTS": "0"},
        )

        assert proc.returncode == 0, proc.stderr
        calls = _read_calls(fake_env["log_path"])
        build_cmd = next(c for c in calls if c[0] == "build")
        assert build_cmd[build_cmd.index("--target") + 1] == "full"
        assert "localhost/hackrf-sdr-mcp-full:latest" in build_cmd

        run_cmd = calls[-1]
        assert run_cmd[-1] == "localhost/hackrf-sdr-mcp-full:latest"
        for flag in ("-i", "-t", "--rm", "--cap-drop=ALL", "--security-opt=no-new-privileges"):
            assert flag in run_cmd
        assert "--network=none" not in run_cmd
        assert f"--volume={home.resolve()}:/home/sdr:rw" in run_cmd
        assert home.is_dir()

    def test_full_passes_command_after_double_dash(self, fake_env: dict[str, Any], tmp_path: Path) -> None:
        proc = _run_wrapper(
            [
                "--full",
                "--home-dir",
                str(tmp_path / "h"),
                "--runs-dir",
                str(fake_env["runs_dir"]),
                "--",
                "claude",
            ],
            fake_env["shim"],
            fake_env["usb_dir"],
        )

        assert proc.returncode == 0, proc.stderr
        run_cmd = _read_calls(fake_env["log_path"])[-1]
        assert run_cmd[-2:] == ["localhost/hackrf-sdr-mcp-full:latest", "claude"]

    def test_full_is_the_default_mode(self, fake_env: dict[str, Any], tmp_path: Path) -> None:
        proc = _run_wrapper(
            ["--home-dir", str(tmp_path / "h"), "--runs-dir", str(fake_env["runs_dir"])],
            fake_env["shim"],
            fake_env["usb_dir"],
            bare=True,
        )

        assert proc.returncode == 0, proc.stderr
        run_cmd = _read_calls(fake_env["log_path"])[-1]
        assert run_cmd[-1] == "localhost/hackrf-sdr-mcp-full:latest"
        assert "-t" in run_cmd
        assert "--network=none" not in run_cmd

    def test_server_flag_selects_hardened_server_image(self, fake_env: dict[str, Any]) -> None:
        proc = _run_wrapper(
            ["--server", "--runs-dir", str(fake_env["runs_dir"])],
            fake_env["shim"],
            fake_env["usb_dir"],
            bare=True,
        )

        assert proc.returncode == 0, proc.stderr
        run_cmd = _read_calls(fake_env["log_path"])[-1]
        assert run_cmd[-1] == "localhost/hackrf-sdr-mcp:latest"
        assert "--network=none" in run_cmd

    def test_server_mode_is_unchanged_by_full_flag_support(self, fake_env: dict[str, Any]) -> None:
        proc = _run_wrapper(
            ["--runs-dir", str(fake_env["runs_dir"])],
            fake_env["shim"],
            fake_env["usb_dir"],
        )

        assert proc.returncode == 0, proc.stderr
        run_cmd = _read_calls(fake_env["log_path"])[-1]
        assert "--network=none" in run_cmd
        assert "--read-only" in run_cmd
        assert "-t" not in run_cmd

    def test_survives_script_edit_during_long_build(self, fake_env: dict[str, Any], tmp_path: Path) -> None:
        script = tmp_path / "podman-run-copy.sh"
        shutil.copy(PODMAN_RUN, script)
        script.chmod(0o755)
        proc = _run_wrapper(
            ["--runs-dir", str(fake_env["runs_dir"]), "--home-dir", str(tmp_path / "h")],
            fake_env["shim"],
            fake_env["usb_dir"],
            extra_env={"FAKE_PODMAN_IMAGE_EXISTS": "0", "FAKE_PODMAN_MUTATE_SCRIPT": str(script)},
            script=script,
        )

        assert proc.returncode == 0, proc.stderr
        assert "Syntaxfehler" not in proc.stderr and "syntax error" not in proc.stderr
        assert [c[0] for c in _read_calls(fake_env["log_path"])][-1] == "run"

    def test_check_runs_hackrf_info(self, fake_env: dict[str, Any]) -> None:
        proc = _run_wrapper(
            ["--check", "--runs-dir", str(fake_env["runs_dir"])],
            fake_env["shim"],
            fake_env["usb_dir"],
        )

        assert proc.returncode == 0, proc.stderr
        run_cmd = _read_calls(fake_env["log_path"])[-1]
        img_idx = run_cmd.index("localhost/hackrf-sdr-mcp:latest")
        assert run_cmd[img_idx + 1 :] == ["hackrf_info"]

    def test_no_usb_omits_mount_without_warning(self, fake_env: dict[str, Any]) -> None:
        proc = _run_wrapper(
            ["--no-usb", "--runs-dir", str(fake_env["runs_dir"])],
            fake_env["shim"],
            fake_env["usb_dir"],
        )

        assert proc.returncode == 0, proc.stderr
        assert proc.stderr == ""
        run_cmd = _read_calls(fake_env["log_path"])[-1]
        assert not any("/dev/bus/usb" in arg for arg in run_cmd)

    def test_missing_usb_dir_warns_and_omits_mount(self, fake_env: dict[str, Any], tmp_path: Path) -> None:
        missing_usb = tmp_path / "does-not-exist"
        proc = _run_wrapper(
            ["--runs-dir", str(fake_env["runs_dir"])],
            fake_env["shim"],
            missing_usb,
        )

        assert proc.returncode == 0
        assert "warning" in proc.stderr.lower() or "/dev/bus/usb" in proc.stderr
        run_cmd = _read_calls(fake_env["log_path"])[-1]
        assert not any("/dev/bus/usb" in arg for arg in run_cmd)

    @pytest.mark.parametrize(
        ("args", "extra_env"),
        [
            (["--selinux-disable"], None),
            ([], {"PODMAN_SELINUX_DISABLE": "1"}),
        ],
    )
    def test_selinux_disable_flag_and_env(
        self, fake_env: dict[str, Any], args: list[str], extra_env: dict[str, str] | None
    ) -> None:
        proc = _run_wrapper(
            [*args, "--runs-dir", str(fake_env["runs_dir"])],
            fake_env["shim"],
            fake_env["usb_dir"],
            extra_env=extra_env,
        )

        assert proc.returncode == 0, proc.stderr
        run_cmd = _read_calls(fake_env["log_path"])[-1]
        assert "--security-opt=label=disable" in run_cmd

    def test_tty_flag_adds_dash_t(self, fake_env: dict[str, Any]) -> None:
        proc = _run_wrapper(
            ["--tty", "--runs-dir", str(fake_env["runs_dir"])],
            fake_env["shim"],
            fake_env["usb_dir"],
        )

        assert proc.returncode == 0, proc.stderr
        run_cmd = _read_calls(fake_env["log_path"])[-1]
        assert "-t" in run_cmd

    def test_custom_options_env_and_command_forwarding(
        self, fake_env: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        proc = _run_wrapper(
            [
                "--runs-dir",
                "rel_runs",
                "--max-disk-gib",
                "12.5",
                "--image",
                "custom:tag",
                "--",
                "sdr-mcp",
                "doctor",
                "--help",
            ],
            fake_env["shim"],
            fake_env["usb_dir"],
            extra_env={"SDR_RUN_DATE": "2026-12-20"},
        )

        assert proc.returncode == 0, proc.stderr
        expected_runs = (tmp_path / "rel_runs").resolve()
        assert expected_runs.is_dir()
        run_cmd = _read_calls(fake_env["log_path"])[-1]
        assert f"--volume={expected_runs}:/data/sdr_runs:rw" in run_cmd
        assert "SDR_MAX_DISK_GIB=12.5" in run_cmd
        assert "SDR_RUN_DATE=2026-12-20" in run_cmd
        img_idx = run_cmd.index("custom:tag")
        assert run_cmd[img_idx + 1 :] == ["sdr-mcp", "doctor", "--help"]

    def test_help_unknown_flag_and_missing_podman(self, fake_env: dict[str, Any], tmp_path: Path) -> None:
        help_proc = _run_wrapper(["--help"], fake_env["shim"], fake_env["usb_dir"])
        assert help_proc.returncode == 0
        assert "Usage:" in help_proc.stdout

        bad_proc = _run_wrapper(["--nope"], fake_env["shim"], fake_env["usb_dir"])
        assert bad_proc.returncode == 2
        assert bad_proc.stderr.strip() != ""

        missing_proc = _run_wrapper(
            [],
            tmp_path / "missing-podman",
            fake_env["usb_dir"],
        )
        assert missing_proc.returncode != 0
        assert missing_proc.stderr.strip() != ""
