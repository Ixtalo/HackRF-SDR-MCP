"""Tests for sdr_mcp.cli.doctor (run_doctor orchestration and rendering)."""

import json
from pathlib import Path

import pytest

from sdr_mcp.cli import doctor as doctor_mod
from sdr_mcp.cli.doctor import render, run_doctor
from sdr_mcp.core.result import CheckResult


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> dict[str, list]:
    rec: dict[str, list] = {"config": [], "cli": [], "hw": [], "mcp": [], "verify": []}

    def fake_config(spec, path=None):
        rec["config"].append((spec.name, path))
        return CheckResult(name=spec.check_name, status="pass", detail="ok")

    def fake_cli(specs, **_kw):
        rec["cli"].append([s.name for s in specs])
        return [CheckResult(name="cli:x", status="pass", detail="/x")]

    def fake_hw(strict=False, **_kw):
        rec["hw"].append(strict)
        return CheckResult(name="hackrf_hardware", status="pass", detail="ok")

    def fake_mcp(**_kw):
        rec["mcp"].append(True)
        return CheckResult(name="mcp_stdio", status="pass", detail="ok")

    def fake_verify(spec, **_kw):
        rec["verify"].append(spec.name)
        return CheckResult(name=f"{spec.name}_cli", status="pass", detail="loaded")

    monkeypatch.setattr(doctor_mod, "check_client_config", fake_config)
    monkeypatch.setattr(doctor_mod, "check_cli_tools", fake_cli)
    monkeypatch.setattr(doctor_mod, "check_hackrf_hardware", fake_hw)
    monkeypatch.setattr(doctor_mod, "check_mcp_stdio", fake_mcp)
    monkeypatch.setattr(doctor_mod, "verify_client_cli", fake_verify)
    return rec


class TestRunDoctor:
    @pytest.mark.parametrize(
        "selection,names",
        [
            ("opencode", ["opencode"]),
            ("agy", ["agy"]),
            ("claude", ["claude"]),
            ("both", ["opencode", "agy"]),
            ("all", ["opencode", "agy", "claude"]),
        ],
    )
    def test_checks_each_selected_client_config(self, calls, selection: str, names: list[str]) -> None:
        results = run_doctor(selection, skip_mcp=True)  # type: ignore[arg-type]
        assert [n for n, _ in calls["config"]] == names
        assert calls["cli"] == [names]
        assert [r.name for r in results][-2:] == ["cli:x", "hackrf_hardware"]
        assert calls["mcp"] == []

    def test_config_paths_forwarded_per_client(self, calls, tmp_path: Path) -> None:
        agy = tmp_path / "a.json"
        run_doctor("all", config_paths={"agy": agy}, skip_mcp=True)
        assert dict(calls["config"]) == {"opencode": None, "agy": agy, "claude": None}

    def test_strict_hw_and_mcp(self, calls) -> None:
        results = run_doctor("opencode", strict_hw=True)
        assert calls["hw"] == [True]
        assert calls["mcp"] == [True]
        assert results[-1].name == "mcp_stdio"

    def test_verify_cli_only_for_binaries_on_path(self, calls, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            doctor_mod.shutil, "which", lambda n: f"/usr/bin/{n}" if n in {"agy", "claude"} else None
        )
        results = run_doctor("all", skip_mcp=True, verify_cli=True)
        assert calls["verify"] == ["agy", "claude"]
        assert {"agy_cli", "claude_cli"} <= {r.name for r in results}

    def test_no_verify_by_default(self, calls) -> None:
        run_doctor("all", skip_mcp=True)
        assert calls["verify"] == []


class TestRender:
    RESULTS = [
        CheckResult(name="a", status="pass", detail="ok"),
        CheckResult(name="b", status="warn", detail="meh"),
        CheckResult(name="c", status="fail", detail="bad"),
    ]

    def test_json_shape(self, capsys: pytest.CaptureFixture[str]) -> None:
        render(self.RESULTS, as_json=True)
        assert json.loads(capsys.readouterr().out) == [r.model_dump() for r in self.RESULTS]

    def test_table_contains_names_and_statuses(self, capsys: pytest.CaptureFixture[str]) -> None:
        render(self.RESULTS, as_json=False)
        out = capsys.readouterr().out
        for token in ("a", "b", "c", "pass", "warn", "fail", "bad"):
            assert token in out
