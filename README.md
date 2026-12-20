# HackRF-SDR-MCP (RX-Only)

Local stdio Model Context Protocol (MCP) server for passive, strictly receive-only sweeps and IQ captures with a **HackRF One** SDR (1-6000 MHz). Tools: `get_sdr_status`, `run_sweep`, `capture_iq`, `list_runs`, `get_run`.

## Features

- **Zero TX capability:** Only `hackrf_info`, `hackrf_sweep`, and `hackrf_transfer -r` are invoked. No transmit flags, binaries, or MCP tools exist.
- **Hardened subprocess execution:** `shell=False`, explicit argument lists, strict timeouts.
- **Strict input validation (Pydantic):** frequencies (1-6000 MHz), durations, sample rates, gain modes (`safe`, `medium`), `run_id` and date patterns.
- **Path & SQLite safety:** directory traversal blocked; parameterized queries only.
- **Local storage & hard quota:** runs under `./sdr_runs/YYYY-MM-DD` with a 5 GiB quota (`SDR_MAX_DISK_GIB`), metadata in central `./sdr_runs/runs.db`. No automatic deletion.
- **Configuration:** every setting is also readable as an `SDR_*` env var (e.g. `SDR_MAX_FREQ_MHZ`, `SDR_RUNS_ROOT`, `SDR_MAX_DISK_GIB`).
- **Exclusive device access:** concurrent sweeps/captures are rejected with `HackRF device busy`.

## Demo



https://github.com/user-attachments/assets/84567ad3-c2d6-44e5-a99f-a74c071e978b



Passive 2.4 GHz Wi-Fi channel occupancy scan (`2400-2485 MHz`, 8 s, `bin_mhz=2.0`, `snr_threshold_db=8.0`) run via `agy` inside rootless Podman against a live HackRF One:

![HackRF-SDR-MCP 2.4 GHz Wi-Fi scan result](docs/assets/wifi-recommendation.png)

Summary infographic generated directly from the stored sweep (`docs/assets/wifi-infographic.svg`):

![HackRF-SDR-MCP 2.4 GHz Wi-Fi spectrum infographic](docs/assets/wifi-infographic.svg)

## Getting Started (Linux, Bash)

Tested on Ubuntu/Debian. No DevContainer or VS Code required.

```bash
# 1. System packages
sudo apt update && sudo apt install -y hackrf usbutils python3 poetry curl
sudo usermod -aG plugdev "$USER"   # re-login afterwards

# 2. Check the device is visible
lsusb | grep -i hackrf && hackrf_info

# 3. Install, test, and configure the MCP client (idempotent, no sudo)
./scripts/setup.sh --client agy        # or: opencode | claude | all
```

`setup.sh` checks the HackRF tools, runs `poetry install`, installs and configures the selected client (`agy`, `claude`, and/or `opencode`) with the `hackrf-sdr` server, then runs `pytest` and `sdr-mcp doctor`.

### Start a client

```bash
agy        # Sign in with Google, then /mcp to confirm hackrf-sdr
opencode   # /connect to pick an LLM provider, then /mcp to confirm hackrf-sdr
claude     # Sign in with Anthropic, approve .mcp.json, then /mcp to confirm hackrf-sdr
```

First prompt:

```text
Check HackRF status with get_sdr_status and run a 2-second FM band sweep (88-108 MHz).
```

## Alternative: DevContainer

Open the repo in VS Code, run **Dev Containers: Reopen in Container**. `post-create.sh` runs `./scripts/setup.sh --client all --skip-tests` automatically; USB is passed through via `/dev/bus/usb`. Host prerequisites (udev rule, `plugdev`) are the same as above. Problems: see [docs/troubleshooting.md](docs/troubleshooting.md).

## Alternative: Podman Container

`podman-run.sh` builds and runs two rootless Podman images from one `Containerfile`. **All-in-one (`full`) is the default**; `--server` selects the hardened server-only image.

```bash
./podman-run.sh --server --build-only   # Build the server image (localhost/hackrf-sdr-mcp:latest)
./podman-run.sh --server --check        # Verify HackRF USB visibility via hackrf_info
./podman-run.sh --server                # Start stdio MCP server (auto-builds if missing or older than sources; opt out: --no-rebuild)
```

`./podman-run.sh --server` can be used directly as the MCP server `command` in `opencode.jsonc`, `.mcp.json`, or `~/.gemini/config/mcp_config.json`. It keeps stdout clean for MCP JSON-RPC, runs with `--network=none`, `--read-only`, `--cap-drop=ALL`, and persists runs in `./sdr_runs` (override with `--runs-dir` or `SDR_RUNS_ROOT`). Host prerequisites (`plugdev`, `53-hackrf.rules`) are the same as above; on SELinux-enforcing hosts pass `--selinux-disable` (or set `PODMAN_SELINUX_DISABLE=1`).

### All-in-one image (default: server + claude + agy + opencode)

```bash
./podman-run.sh                 # Build if needed, open a shell in localhost/hackrf-sdr-mcp-full:latest
./podman-run.sh -- claude       # Start a client directly (or agy / opencode)
```

Unlike the server image, the all-in-one image has network access (the clients need it) and a writable root. Sign-ins and history persist in `./.sdr_home` (`--home-dir` / `SDR_FULL_HOME`), runs in `./sdr_runs`. The clients are preconfigured to launch the server via `python -m sdr_mcp.server` (see `container/`).

## Prompt Examples

[docs/examples.md](docs/examples.md) (EN) | [docs/examples.de.md](docs/examples.de.md) (DE)

> [!WARNING]
> **Never swap antennas while the HackRF One is powered.** Unplug USB first and touch a grounded surface (ESD). Details in the examples.
