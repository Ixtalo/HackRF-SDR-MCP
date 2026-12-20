"""sdr-mcp command line: doctor, provision and serve."""

from pathlib import Path
from typing import Annotated

import typer

from sdr_mcp.cli.doctor import render, run_doctor
from sdr_mcp.clients.checks import provision as provision_client
from sdr_mcp.clients.registry import ClientSelection, resolve_clients

app = typer.Typer(no_args_is_help=True, help="HackRF-SDR-MCP: diagnostics, provisioning and server.")

_CONFIG_NOTE = {"claude": ".mcp.json", "opencode": "opencode.jsonc"}


@app.command("doctor")
def doctor_command(
    client: Annotated[ClientSelection, typer.Option(help="Client(s) to verify.")] = "opencode",
    opencode_config: Annotated[Path | None, typer.Option(help="Path to opencode.jsonc.")] = None,
    agy_config: Annotated[Path | None, typer.Option(help="Path to Antigravity mcp_config.json.")] = None,
    claude_config: Annotated[Path | None, typer.Option(help="Path to Claude Code .mcp.json.")] = None,
    strict_hw: Annotated[bool, typer.Option(help="Fail instead of warn without HackRF.")] = False,
    skip_mcp: Annotated[bool, typer.Option(help="Skip live MCP stdio handshake.")] = False,
    verify_cli: Annotated[
        bool, typer.Option(help="Ask each client CLI whether it loaded the server.")
    ] = False,
    json_output: Annotated[bool, typer.Option("--json", help="Emit JSON array.")] = False,
) -> None:
    """Verify client configs, CLI tools, HackRF hardware and the MCP server."""
    given = {"opencode": opencode_config, "agy": agy_config, "claude": claude_config}
    results = run_doctor(
        client,
        config_paths={name: path for name, path in given.items() if path is not None},
        strict_hw=strict_hw,
        skip_mcp=skip_mcp,
        verify_cli=verify_cli,
    )
    render(results, json_output)
    raise typer.Exit(1 if any(r.status == "fail" for r in results) else 0)


@app.command("provision")
def provision_command(
    client: Annotated[ClientSelection, typer.Option(help="Client(s) to provision.")] = "agy",
    repo_root: Annotated[Path | None, typer.Option(help="Repository root (default: cwd).")] = None,
    config: Annotated[Path | None, typer.Option(help="Target config file (default: client default).")] = None,
    runs_root: Annotated[Path | None, typer.Option(help="SDR_RUNS_ROOT for the server.")] = None,
    max_disk_gib: Annotated[str, typer.Option(help="SDR_MAX_DISK_GIB for the server.")] = "5.0",
) -> None:
    """Write the hackrf-sdr MCP server entry into client configs that need provisioning."""
    root = repo_root if repo_root is not None else Path.cwd()
    for spec in resolve_clients(client):
        try:
            written = provision_client(spec, root, config, runs_root=runs_root, max_disk_gib=max_disk_gib)
        except (OSError, ValueError) as exc:
            typer.echo(f"ERROR: {exc}", err=True)
            raise typer.Exit(1) from exc
        if written is not None:
            typer.echo(f"Provisioned hackrf-sdr MCP server in {written}")
        else:
            note = _CONFIG_NOTE.get(spec.name, spec.check_name)
            typer.echo(f"{spec.name}: uses the repo config file {note}; nothing to provision.")


@app.command()
def serve() -> None:
    """Run the stdio MCP server."""
    from sdr_mcp.server import main

    main()
