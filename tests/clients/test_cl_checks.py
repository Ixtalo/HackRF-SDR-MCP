"""Tests for sdr_mcp.clients.checks and core.result."""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from sdr_mcp.clients import (
    AGY,
    CLAUDE,
    OPENCODE,
    ClientSpec,
    build_server_entry,
    check_client_config,
    provision,
    verify_client_cli,
)
from sdr_mcp.core.result import CheckResult


class TestCheckClientConfig:
    def test_repo_configs_pass(self) -> None:
        for spec in (OPENCODE, CLAUDE):
            res = check_client_config(spec)
            assert res.status == "pass", res.detail
            assert res.name == spec.check_name

    def test_pass_detail_format(self, tmp_path: Path) -> None:
        p = tmp_path / "c.json"
        p.write_text(
            json.dumps(
                {"mcpServers": {"hackrf-sdr": {"command": "poetry", "args": ["-m", "sdr_mcp.server"]}}}
            )
        )
        res = check_client_config(AGY, p)
        assert res.detail == f"{p} -> hackrf-sdr (poetry -m sdr_mcp.server)"

    @pytest.mark.parametrize("spec", [OPENCODE, AGY, CLAUDE])
    def test_missing_file_fails(self, spec: ClientSpec, tmp_path: Path) -> None:
        res = check_client_config(spec, tmp_path / "nope")
        assert res.status == "fail"
        assert "not found" in res.detail

    def test_default_path_used(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        res = check_client_config(AGY)
        assert res.status == "fail"
        assert str(tmp_path) in res.detail


def _runner(stdout: str = "", exc: Exception | None = None) -> Any:
    calls: list[dict[str, Any]] = []

    def run(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        calls.append({"cmd": cmd, **kw})
        if exc:
            raise exc
        return subprocess.CompletedProcess(cmd, 0, stdout, "")

    run.calls = calls  # type: ignore[attr-defined]
    return run


class TestVerifyClientCli:
    @pytest.mark.parametrize("spec", [OPENCODE, AGY, CLAUDE])
    def test_pass_and_bounded_call(self, spec: ClientSpec) -> None:
        run = _runner("hackrf-sdr: connected")
        res = verify_client_cli(spec, run_fn=run)
        assert (res.name, res.status) == (f"{spec.name}_cli", "pass")
        call = run.calls[0]
        assert call["cmd"] == list(spec.verify_cmd)
        assert call["stdin"] == subprocess.DEVNULL
        assert call["timeout"] == spec.verify_timeout_s

    def test_not_listed_warns_with_hint(self) -> None:
        res = verify_client_cli(CLAUDE, run_fn=_runner("other-server"))
        assert res.status == "warn"
        assert "/mcp" in res.detail

    def test_opencode_not_listed_fails(self) -> None:
        # opencode reads the repo config without sign-in, so a missing entry is a real error.
        res = verify_client_cli(OPENCODE, run_fn=_runner("other-server"))
        assert (res.name, res.status) == ("opencode_cli", "fail")

    def test_opencode_timeout_still_warns(self) -> None:
        run = _runner(exc=subprocess.TimeoutExpired("opencode", 30))
        assert verify_client_cli(OPENCODE, run_fn=run).status == "warn"

    def test_missing_binary_warns(self) -> None:
        res = verify_client_cli(AGY, run_fn=_runner(exc=FileNotFoundError()))
        assert res.status == "warn"
        assert "not found" in res.detail

    def test_timeout_warns(self) -> None:
        res = verify_client_cli(CLAUDE, run_fn=_runner(exc=subprocess.TimeoutExpired("claude", 30)))
        assert res.status == "warn"
        assert "timed out" in res.detail


class TestProvision:
    def test_build_entry(self, tmp_path: Path) -> None:
        e = build_server_entry(tmp_path)
        root = str(tmp_path.resolve())
        assert e["command"] == "poetry"
        assert e["args"] == ["--directory", root, "run", "python", "-m", "sdr_mcp.server"]
        assert e["env"] == {"SDR_RUNS_ROOT": f"{root}/sdr_runs", "SDR_MAX_DISK_GIB": "5.0"}

    def test_build_entry_custom(self, tmp_path: Path) -> None:
        e = build_server_entry(tmp_path, runs_root=tmp_path / "r", max_disk_gib="9")
        assert e["env"] == {"SDR_RUNS_ROOT": str((tmp_path / "r").resolve()), "SDR_MAX_DISK_GIB": "9"}

    def test_agy_provisions_and_validates(self, tmp_path: Path) -> None:
        cfg = tmp_path / "x" / "mcp_config.json"
        assert provision(AGY, tmp_path, cfg, max_disk_gib="7") == cfg
        assert check_client_config(AGY, cfg).status == "pass"
        assert json.loads(cfg.read_text())["mcpServers"]["hackrf-sdr"]["env"]["SDR_MAX_DISK_GIB"] == "7"

    @pytest.mark.parametrize("spec", [OPENCODE, CLAUDE])
    def test_others_do_not_provision(self, spec: ClientSpec, tmp_path: Path) -> None:
        cfg = tmp_path / "c.json"
        assert provision(spec, tmp_path, cfg) is None
        assert not cfg.exists()

    def test_invalid_existing_raises(self, tmp_path: Path) -> None:
        cfg = tmp_path / "c.json"
        cfg.write_text("[]")
        with pytest.raises(ValueError):
            provision(AGY, tmp_path, cfg)


class TestCheckResult:
    def test_model(self) -> None:
        assert CheckResult(name="a", status="pass", detail="d").model_dump() == {
            "name": "a",
            "status": "pass",
            "detail": "d",
        }
