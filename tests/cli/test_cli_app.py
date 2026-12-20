"""Tests for the sdr-mcp typer app (doctor / provision / serve)."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from sdr_mcp import cli as cli_mod
from sdr_mcp.cli import app
from sdr_mcp.core.result import CheckResult

runner = CliRunner()


def _patch_doctor(monkeypatch: pytest.MonkeyPatch, status: str = "pass") -> dict[str, object]:
    captured: dict[str, object] = {}

    def fake(selection="opencode", **kwargs):
        captured["selection"] = selection
        captured.update(kwargs)
        return [CheckResult(name="x_config", status=status, detail="checked")]

    monkeypatch.setattr(cli_mod, "run_doctor", fake)
    return captured


class TestDoctorCommand:
    def test_help_without_args(self) -> None:
        res = runner.invoke(app, [])
        assert "doctor" in res.output and "provision" in res.output and "serve" in res.output

    @pytest.mark.parametrize("status,code", [("pass", 0), ("warn", 0), ("fail", 1)])
    def test_exit_codes_and_json(self, monkeypatch: pytest.MonkeyPatch, status: str, code: int) -> None:
        _patch_doctor(monkeypatch, status)
        res = runner.invoke(app, ["doctor", "--skip-mcp", "--json"])
        assert res.exit_code == code
        assert json.loads(res.stdout)[0]["status"] == status

    def test_forwards_options(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        cap = _patch_doctor(monkeypatch)
        agy, claude, oc = tmp_path / "a.json", tmp_path / "c.json", tmp_path / "o.jsonc"
        res = runner.invoke(
            app,
            [
                "doctor", "--client", "all", "--agy-config", str(agy), "--claude-config", str(claude),
                "--opencode-config", str(oc), "--strict-hw", "--skip-mcp", "--verify-cli", "--json",
            ],
        )  # fmt: skip
        assert res.exit_code == 0
        assert cap["selection"] == "all"
        assert cap["config_paths"] == {"agy": agy, "claude": claude, "opencode": oc}
        assert cap["strict_hw"] is True
        assert cap["skip_mcp"] is True
        assert cap["verify_cli"] is True

    def test_default_client_is_opencode_without_paths(self, monkeypatch: pytest.MonkeyPatch) -> None:
        cap = _patch_doctor(monkeypatch)
        runner.invoke(app, ["doctor", "--json"])
        assert cap["selection"] == "opencode"
        assert cap["config_paths"] == {}

    def test_invalid_client_rejected(self) -> None:
        assert runner.invoke(app, ["doctor", "--client", "nope"]).exit_code != 0


class TestProvisionCommand:
    def test_writes_agy_config(self, tmp_path: Path) -> None:
        repo = tmp_path / "repo"
        repo.mkdir()
        cfg = tmp_path / "nested" / "mcp_config.json"
        res = runner.invoke(app, ["provision", "--repo-root", str(repo), "--config", str(cfg)])
        assert res.exit_code == 0
        assert f"Provisioned hackrf-sdr MCP server in {cfg}" in res.output
        assert "hackrf-sdr" in json.loads(cfg.read_text(encoding="utf-8"))["mcpServers"]

    def test_invalid_existing_json_exits_one_untouched(self, tmp_path: Path) -> None:
        repo = tmp_path / "repo"
        repo.mkdir()
        cfg = tmp_path / "mcp_config.json"
        cfg.write_text("{broken json", encoding="utf-8")
        res = runner.invoke(app, ["provision", "--repo-root", str(repo), "--config", str(cfg)])
        assert res.exit_code == 1
        assert res.stderr.strip() != ""
        assert cfg.read_text(encoding="utf-8") == "{broken json"

    def test_all_only_writes_agy_and_informs_about_others(self, tmp_path: Path) -> None:
        repo = tmp_path / "repo"
        repo.mkdir()
        cfg = tmp_path / "mcp_config.json"
        res = runner.invoke(
            app, ["provision", "--client", "all", "--repo-root", str(repo), "--config", str(cfg)]
        )
        assert res.exit_code == 0
        assert res.output.count("Provisioned hackrf-sdr MCP server in") == 1
        assert ".mcp.json" in res.output and "opencode.jsonc" in res.output
        assert not (repo / ".mcp.json").exists()

    def test_custom_runs_root_and_disk(self, tmp_path: Path) -> None:
        cfg = tmp_path / "c.json"
        runs = tmp_path / "runs"
        res = runner.invoke(
            app,
            ["provision", "--repo-root", str(tmp_path), "--config", str(cfg),
             "--runs-root", str(runs), "--max-disk-gib", "7.5"],
        )  # fmt: skip
        assert res.exit_code == 0
        env = json.loads(cfg.read_text(encoding="utf-8"))["mcpServers"]["hackrf-sdr"]["env"]
        assert env == {"SDR_RUNS_ROOT": str(runs.resolve()), "SDR_MAX_DISK_GIB": "7.5"}


class TestServe:
    """`sdr-mcp serve` must use the blank-line tolerant stdio entry point."""

    def test_serve_calls_server_main(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import sdr_mcp.server as server_mod

        called: list[bool] = []
        monkeypatch.setattr(server_mod, "main", lambda: called.append(True))
        res = runner.invoke(app, ["serve"])
        assert res.exit_code == 0
        assert called == [True]
