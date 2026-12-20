"""Tests for sdr_mcp.clients.registry."""

from pathlib import Path

import pytest

from sdr_mcp.clients import AGY, ALIASES, CLAUDE, CLIENTS, OPENCODE, resolve_clients


class TestRegistry:
    def test_specs_data(self) -> None:
        assert [s.check_name for s in (OPENCODE, AGY, CLAUDE)] == [
            "opencode_config",
            "agy_mcp_config",
            "claude_mcp_config",
        ]
        assert OPENCODE.verify_cmd == ("opencode", "debug", "config")
        assert AGY.verify_cmd == ("agy", "mcp", "list")
        assert CLAUDE.verify_cmd == ("claude", "mcp", "list")
        assert [s.provisions for s in (OPENCODE, AGY, CLAUDE)] == [False, True, False]
        assert set(CLIENTS) == {"opencode", "agy", "claude"}
        assert ALIASES["all"] == ("opencode", "agy", "claude")

    def test_default_paths(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        assert AGY.default_config() == tmp_path / ".gemini" / "config" / "mcp_config.json"
        assert OPENCODE.default_config() == Path("opencode.jsonc")
        assert CLAUDE.default_config() == Path(".mcp.json")

    def test_spec_is_frozen(self) -> None:
        with pytest.raises(AttributeError):
            OPENCODE.name = "x"  # type: ignore[misc]

    @pytest.mark.parametrize(
        ("sel", "names"),
        [
            ("opencode", ["opencode"]),
            ("agy", ["agy"]),
            ("claude", ["claude"]),
            ("both", ["opencode", "agy"]),
            ("all", ["opencode", "agy", "claude"]),
        ],
    )
    def test_resolve(self, sel: str, names: list[str]) -> None:
        assert [s.name for s in resolve_clients(sel)] == names

    def test_resolve_unknown(self) -> None:
        with pytest.raises(ValueError, match="Unknown"):
            resolve_clients("vim")
