# Security Policy

## Supported Versions

| Version | Supported |
| --- | --- |
| `1.0.x` (`main` branch) | Yes |

## Security Model (RX-Only)

HackRF-SDR-MCP is designed as a strictly passive, receive-only local stdio MCP server:

- **No transmit capability:** Only `hackrf_info`, `hackrf_sweep`, and `hackrf_transfer -r` are invoked. No transmit flags, binaries, or MCP tools exist. The RF amplifier (`-a 0`) and antenna port bias-tee are never enabled.
- **Hardened subprocess execution:** All external commands run with `shell=False`, explicit argument lists, and strict timeouts (`SDR_SUBPROCESS_TIMEOUT_S`).
- **Strict input validation:** Pydantic models enforce frequency bounds (1-6000 MHz), bounded capture/sweep durations, allowed gain modes (`safe`, `medium`), and regex-validated `run_id` and `YYYY-MM-DD` values.
- **Storage safety:** Directory traversal is blocked by resolving paths inside `runs_root`. SQLite access uses parameterized queries only. A hard disk quota (`SDR_MAX_DISK_GIB`, default `5.0` GiB) blocks new writes without automatic deletion. Exclusive device locking rejects concurrent hardware access.
- **Container isolation:** `./podman-run.sh --server` runs rootless (UID `1000`) with `--network=none`, `--read-only`, `--cap-drop=ALL`, and `--security-opt=no-new-privileges`.

## Out of Scope / Operator Notes

- **Local USB access:** Passing `/dev/bus/usb` (or adding a user to `plugdev`) grants raw HackRF One access to that host or container user. A shell or process running outside the MCP server can invoke `hackrf_*` binaries directly.
- **All-in-one container (`--full`):** The default `./podman-run.sh` mode intentionally enables network access and a writable `/home/sdr` bind mount because the bundled AI CLI clients require them.
- **Physical and regulatory safety:** ESD precautions (always disconnect USB before swapping antennas) and compliance with local radio regulations remain the responsibility of the operator.
