# Troubleshooting

Back to [README](../README.md).

## DevContainer & USB

- **USB hotplug (swapping antennas / replugging HackRF One):** `.devcontainer/devcontainer.json` uses `--volume=/dev/bus/usb:/dev/bus/usb:rw,dev,rslave` + `--group-add=keep-groups`, so replugging works live without restarting the container (verify with `hackrf_info` or `get_sdr_status`). After pulling this config change, run **Dev Containers: Rebuild Container** once. On SELinux-enforcing hosts (Fedora/RHEL), also add `"--security-opt=label=disable"` to `runArgs` or run `sudo setsebool -P container_use_devices on` on the host.
- **USB permission errors:** Confirm on the host that your user is in `plugdev` and `53-hackrf.rules` is loaded, re-login if you just added the group, then reopen the container.
- **udev rule missing (host):** create `/etc/udev/rules.d/53-hackrf.rules`:
  ```text
  ATTR{idVendor}=="1d50", ATTR{idProduct}=="6089", SYMLINK+="hackrf-one-%k", MODE="0660", GROUP="plugdev"
  ```
  then `sudo udevadm control --reload-rules && sudo udevadm trigger`.
- **Rootless Podman + VS Code:** set `"dev.containers.dockerPath": "podman"` in your VS Code user settings.
- **`EACCES: permission denied, mkdir '~/.cache/opencode'`:** Handled by `./scripts/setup.sh` (`XDG_CACHE_HOME="$HOME/.local/cache"`), and permanently by `.devcontainer/Dockerfile` after a rebuild.

## Diagnostics

```bash
poetry run sdr-mcp doctor --client all --strict-hw   # add --json for JSON output
poetry run pytest -v
```
