"""Tests for sdr_mcp.clients.formats (entry validation, JSONC, upsert)."""

import json
from pathlib import Path

import pytest

from sdr_mcp.clients import AGY, CLAUDE, ConfigError, McpServersFormat, OpencodeFormat

GOOD_ARGS = ["run", "python", "-m", "sdr_mcp.server"]
GOOD_OC = {"type": "local", "command": ["python", "-m", "sdr_mcp.server"]}


def _write(path: Path, obj: object) -> Path:
    path.write_text(json.dumps(obj), encoding="utf-8")
    return path


def _oc(tmp_path: Path, entry: object) -> Path:
    return _write(tmp_path / "opencode.jsonc", {"mcp": {"servers": {"hackrf-sdr": entry}}})


def _std(tmp_path: Path, entry: object) -> Path:
    return _write(tmp_path / "cfg.json", {"mcpServers": {"hackrf-sdr": entry}})


class TestOpencodeFormat:
    def test_valid_entry(self, tmp_path: Path) -> None:
        e = OpencodeFormat().load_entry(_oc(tmp_path, {**GOOD_OC, "environment": {"A": "b"}}))
        assert e.command == ["python", "-m", "sdr_mcp.server"]
        assert e.environment == {"A": "b"}

    def test_repo_config_valid(self) -> None:
        assert OpencodeFormat().load_entry(Path("opencode.jsonc")).type == "local"

    def test_missing_file(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError, match="not found"):
            OpencodeFormat().load_entry(tmp_path / "nope.jsonc")

    def test_missing_entry(self, tmp_path: Path) -> None:
        p = _write(tmp_path / "o.jsonc", {})
        with pytest.raises(ConfigError, match="hackrf-sdr"):
            OpencodeFormat().load_entry(p)

    def test_disabled(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError, match="disabled"):
            OpencodeFormat().load_entry(_oc(tmp_path, {**GOOD_OC, "disabled": True}))

    @pytest.mark.parametrize(
        "entry",
        [
            {"type": "remote", "url": "https://example.com/mcp"},
            {"type": "local", "command": ["python", "-m", "other.server"]},
            {"type": "local", "command": []},
            {"type": "local", "command": "python -m sdr_mcp.server"},
            {"type": "local", "command": ["python", 1, "sdr_mcp.server"]},
            {"type": "local", "command": ["sdr_mcp.server"], "environment": {"K": 1}},
        ],
    )
    def test_invalid_entry(self, tmp_path: Path, entry: dict[str, object]) -> None:
        with pytest.raises(ConfigError):
            OpencodeFormat().load_entry(_oc(tmp_path, entry))

    def test_entry_not_object(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError, match="must be an object"):
            OpencodeFormat().load_entry(_oc(tmp_path, "x"))

    @pytest.mark.parametrize("mcp_value", ['"oops"', "[]", "42"])
    def test_non_object_mcp_section(self, tmp_path: Path, mcp_value: str) -> None:
        p = tmp_path / "o.jsonc"
        p.write_text(f'{{"mcp": {mcp_value}}}', encoding="utf-8")
        with pytest.raises(ConfigError, match="mcp"):
            OpencodeFormat().load_entry(p)

    def test_non_object_root(self, tmp_path: Path) -> None:
        p = tmp_path / "o.jsonc"
        p.write_text("[1]", encoding="utf-8")
        with pytest.raises(ConfigError, match="root"):
            OpencodeFormat().load_entry(p)

    def test_unparsable(self, tmp_path: Path) -> None:
        p = tmp_path / "o.jsonc"
        p.write_text("{not json", encoding="utf-8")
        with pytest.raises(ConfigError, match="Failed to parse"):
            OpencodeFormat().load_entry(p)


class TestJsoncRobustness:
    def test_comments_trailing_commas_and_slashes_in_strings(self, tmp_path: Path) -> None:
        p = tmp_path / "o.jsonc"
        p.write_text(
            '{ // line\n "$schema": "https://x.y/z", /* block */\n'
            ' "mcp": {"servers": {"hackrf-sdr": {"type": "local",\n'
            '  "command": ["python", "-m", "sdr_mcp.server",],\n'
            '  "environment": {"U": "http://a//b,}",},},},},}',
            encoding="utf-8",
        )
        e = OpencodeFormat().load_entry(p)
        assert e.environment == {"U": "http://a//b,}"}


class TestMcpServersFormat:
    @pytest.mark.parametrize("fmt", [AGY.fmt, CLAUDE.fmt])
    def test_valid_with_env(self, tmp_path: Path, fmt: McpServersFormat) -> None:
        e = fmt.load_entry(_std(tmp_path, {"command": "poetry", "args": GOOD_ARGS, "env": {"K": "v"}}))
        assert e.full_command() == "poetry run python -m sdr_mcp.server"

    def test_repo_claude_config_valid(self) -> None:
        assert CLAUDE.fmt.load_entry(Path(".mcp.json")).type == "stdio"

    def test_claude_accepts_stdio_type_and_omitted(self, tmp_path: Path) -> None:
        for extra in ({"type": "stdio"}, {}):
            CLAUDE.fmt.load_entry(_std(tmp_path, {"command": "poetry", "args": GOOD_ARGS, **extra}))

    @pytest.mark.parametrize("t", ["http", "sse"])
    def test_claude_rejects_other_types_but_agy_ignores(self, tmp_path: Path, t: str) -> None:
        p = _std(tmp_path, {"type": t, "command": "poetry", "args": GOOD_ARGS})
        with pytest.raises(ConfigError, match="type"):
            CLAUDE.fmt.load_entry(p)
        assert AGY.fmt.load_entry(p).command == "poetry"

    @pytest.mark.parametrize("fmt", [AGY.fmt, CLAUDE.fmt])
    def test_missing_file_invalid_json_and_missing_entry(self, tmp_path: Path, fmt: McpServersFormat) -> None:
        p = tmp_path / "c.json"
        with pytest.raises(ConfigError, match="not found"):
            fmt.load_entry(p)
        p.write_text("{oops", encoding="utf-8")
        with pytest.raises(ConfigError, match="Failed to parse"):
            fmt.load_entry(p)
        for content in ("{}", '{"mcpServers": {}}', '{"mcpServers": []}', "[]"):
            p.write_text(content, encoding="utf-8")
            with pytest.raises(ConfigError):
                fmt.load_entry(p)

    @pytest.mark.parametrize("fmt", [AGY.fmt, CLAUDE.fmt])
    def test_disabled(self, tmp_path: Path, fmt: McpServersFormat) -> None:
        p = _std(tmp_path, {"command": "poetry", "args": GOOD_ARGS, "disabled": True})
        with pytest.raises(ConfigError, match="disabled"):
            fmt.load_entry(p)

    @pytest.mark.parametrize("fmt", [AGY.fmt, CLAUDE.fmt])
    @pytest.mark.parametrize(
        "entry",
        [
            {"args": GOOD_ARGS},
            {"command": "", "args": GOOD_ARGS},
            {"command": "poetry", "args": "not-a-list"},
            {"command": "poetry", "args": ["run", 123, "sdr_mcp.server"]},
            {"command": "poetry", "args": GOOD_ARGS, "env": "bad"},
            {"command": "poetry", "args": GOOD_ARGS, "env": {"K": 1}},
            {"command": "poetry", "args": ["run", "python", "-m", "other.server"]},
        ],
    )
    def test_invalid_entry(self, tmp_path: Path, fmt: McpServersFormat, entry: dict[str, object]) -> None:
        with pytest.raises(ConfigError):
            fmt.load_entry(_std(tmp_path, entry))

    def test_error_detail_names_location(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError, match=r"mcpServers\.hackrf-sdr\.args"):
            AGY.fmt.load_entry(_std(tmp_path, {"command": "poetry", "args": "x"}))


class TestUpsert:
    ENTRY = {"command": "poetry", "args": GOOD_ARGS}
    FMT = McpServersFormat(stdio_type=False)

    def test_creates_parent_dirs_and_file(self, tmp_path: Path) -> None:
        p = tmp_path / "a" / "b" / "c.json"
        assert self.FMT.upsert(p, "hackrf-sdr", self.ENTRY) == p
        assert json.loads(p.read_text())["mcpServers"]["hackrf-sdr"] == self.ENTRY

    def test_merges_preserving_other_keys_and_servers(self, tmp_path: Path) -> None:
        p = _write(tmp_path / "c.json", {"theme": "x", "mcpServers": {"other": {"command": "o"}}})
        self.FMT.upsert(p, "hackrf-sdr", self.ENTRY)
        data = json.loads(p.read_text())
        assert data["theme"] == "x"
        assert data["mcpServers"]["other"] == {"command": "o"}
        assert data["mcpServers"]["hackrf-sdr"] == self.ENTRY

    def test_idempotent_and_updates(self, tmp_path: Path) -> None:
        p = tmp_path / "c.json"
        self.FMT.upsert(p, "hackrf-sdr", {"command": "old"})
        self.FMT.upsert(p, "hackrf-sdr", self.ENTRY)
        first = p.read_text()
        self.FMT.upsert(p, "hackrf-sdr", self.ENTRY)
        assert p.read_text() == first
        assert len(json.loads(first)["mcpServers"]) == 1

    def test_empty_file_ok(self, tmp_path: Path) -> None:
        p = tmp_path / "c.json"
        p.write_text("  \n", encoding="utf-8")
        self.FMT.upsert(p, "hackrf-sdr", self.ENTRY)
        assert "hackrf-sdr" in json.loads(p.read_text())["mcpServers"]

    @pytest.mark.parametrize("bad", ["{not json", "[1, 2]", '"just a string"', '{"mcpServers": ["x"]}'])
    def test_invalid_input_raises_and_leaves_file(self, tmp_path: Path, bad: str) -> None:
        p = tmp_path / "c.json"
        p.write_text(bad, encoding="utf-8")
        with pytest.raises(ValueError):
            self.FMT.upsert(p, "hackrf-sdr", self.ENTRY)
        assert p.read_text(encoding="utf-8") == bad
