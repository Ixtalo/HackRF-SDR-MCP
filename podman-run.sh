#!/usr/bin/env bash
set -euo pipefail

# The whole script is one compound command so bash parses it completely before running:
# editing this file during a long build must not corrupt the running instance.
{

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

PODMAN_BIN="${PODMAN_BIN:-podman}"
IMAGE_NAME="${IMAGE_NAME:-}"
RUNS_DIR="${SDR_RUNS_ROOT:-${SCRIPT_DIR}/sdr_runs}"
MAX_DISK_GIB="${SDR_MAX_DISK_GIB:-5.0}"
HOME_DIR="${SDR_FULL_HOME:-${SCRIPT_DIR}/.sdr_home}"
USB_BUS_DIR="${HACKRF_USB_BUS_DIR:-/dev/bus/usb}"
SELINUX_DISABLE="${PODMAN_SELINUX_DISABLE:-0}"
AUTO_REBUILD="${PODMAN_AUTO_REBUILD:-1}"

FORCE_BUILD=0
BUILD_ONLY=0
RUN_CHECK=0
NO_USB=0
FULL=1
USE_TTY=0
cmd_args=()

usage() {
    cat <<'EOF'
Usage: ./podman-run.sh [options] [-- <command...>]

Build (if missing or older than local sources) and run HackRF-SDR-MCP in a
rootless Podman container. Two images are available:

  default   all-in-one (--full): server + claude, agy and opencode CLIs; interactive
            shell with network access (the clients need it). Run a client directly
            with e.g. './podman-run.sh -- claude'.
  --server  MCP server only: stdio, --network=none, read-only (hardened). Use this
            as the MCP server command of a client.

Options:
  --build                Force rebuilding the container image before running
  --build-only           Build the container image and exit without running
  --full                 All-in-one image (server + claude + agy + opencode); the default
  --server               MCP server only image (stdio, no network, read-only)
  --home-dir <path>      --full only: host dir mounted as /home/sdr for sign-ins (env: SDR_FULL_HOME)
  --no-rebuild           Do not rebuild when sources are newer than the image
  --check                Run hackrf_info inside the container instead of the MCP server
  --no-usb               Do not mount /dev/bus/usb (suppresses missing USB warning)
  --tty                  Allocate a pseudo-TTY (-t) for interactive debugging
  --selinux-disable      Pass --security-opt=label=disable (SELinux-enforcing hosts)
  --image <name>         Override container image tag (env: IMAGE_NAME)
  --runs-dir <path>      Host directory mounted at /data/sdr_runs (env: SDR_RUNS_ROOT)
  --max-disk-gib <num>   Storage quota in GiB (env: SDR_MAX_DISK_GIB)
  -h, --help             Show this help message

Environment variables:
  PODMAN_BIN             Podman executable (default: podman)
  HACKRF_USB_BUS_DIR     Host USB bus directory (default: /dev/bus/usb)
  PODMAN_SELINUX_DISABLE Set to 1 to pass --security-opt=label=disable
  PODMAN_AUTO_REBUILD    Set to 0 to behave like --no-rebuild
  SDR_RUN_DATE           Optional YYYY-MM-DD override forwarded to the container
  AGY_CLI_HIDE_ACCOUNT_INFO Optional flag forwarded to hide account info in agy
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --build)
            FORCE_BUILD=1
            shift
            ;;
        --build-only)
            BUILD_ONLY=1
            FORCE_BUILD=1
            shift
            ;;
        --full)
            FULL=1
            shift
            ;;
        --server)
            FULL=0
            shift
            ;;
        --home-dir)
            if [[ $# -lt 2 ]]; then
                echo "ERROR: --home-dir requires a value" >&2
                exit 2
            fi
            HOME_DIR="$2"
            shift 2
            ;;
        --no-rebuild)
            AUTO_REBUILD=0
            shift
            ;;
        --check)
            RUN_CHECK=1
            shift
            ;;
        --no-usb)
            NO_USB=1
            shift
            ;;
        --tty)
            USE_TTY=1
            shift
            ;;
        --selinux-disable)
            SELINUX_DISABLE=1
            shift
            ;;
        --image)
            if [[ $# -lt 2 ]]; then
                echo "ERROR: --image requires a value" >&2
                exit 2
            fi
            IMAGE_NAME="$2"
            shift 2
            ;;
        --runs-dir)
            if [[ $# -lt 2 ]]; then
                echo "ERROR: --runs-dir requires a value" >&2
                exit 2
            fi
            RUNS_DIR="$2"
            shift 2
            ;;
        --max-disk-gib)
            if [[ $# -lt 2 ]]; then
                echo "ERROR: --max-disk-gib requires a value" >&2
                exit 2
            fi
            MAX_DISK_GIB="$2"
            shift 2
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        --)
            shift
            cmd_args=("$@")
            break
            ;;
        *)
            echo "ERROR: Unknown option: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

if [[ ${FULL} -eq 1 ]]; then
    BUILD_TARGET="full"
    : "${IMAGE_NAME:=localhost/hackrf-sdr-mcp-full:latest}"
else
    BUILD_TARGET="runtime"
    : "${IMAGE_NAME:=localhost/hackrf-sdr-mcp:latest}"
fi

if [[ "${PODMAN_BIN}" == */* ]]; then
    if [[ ! -x "${PODMAN_BIN}" ]]; then
        echo "ERROR: Podman binary not executable: ${PODMAN_BIN}" >&2
        exit 1
    fi
elif ! command -v "${PODMAN_BIN}" >/dev/null 2>&1; then
    echo "ERROR: Podman binary not found in PATH: ${PODMAN_BIN}" >&2
    exit 1
fi

image_is_stale() {
    local created
    created="$("${PODMAN_BIN}" image inspect --format '{{.Created.Unix}}' "${IMAGE_NAME}" 2>/dev/null)" || return 1
    [[ "${created}" =~ ^[0-9]+$ ]] || return 1
    [[ -n "$(find "${SCRIPT_DIR}/Containerfile" "${SCRIPT_DIR}/pyproject.toml" "${SCRIPT_DIR}/poetry.lock" \
        "${SCRIPT_DIR}/sdr_mcp" -type f -not -path '*/__pycache__/*' -newermt "@${created}" \
        -print -quit 2>/dev/null)" ]]
}

if ! "${PODMAN_BIN}" image exists "${IMAGE_NAME}" >/dev/null 2>&1; then
    FORCE_BUILD=1
elif [[ ${FORCE_BUILD} -eq 0 && "${AUTO_REBUILD}" == "1" ]] && image_is_stale; then
    echo "INFO: Image ${IMAGE_NAME} is older than local sources, rebuilding (disable with --no-rebuild)" >&2
    FORCE_BUILD=1
fi

if [[ ${FORCE_BUILD} -eq 1 ]]; then
    "${PODMAN_BIN}" build --target "${BUILD_TARGET}" -f "${SCRIPT_DIR}/Containerfile" -t "${IMAGE_NAME}" "${SCRIPT_DIR}" >&2
fi

if [[ ${BUILD_ONLY} -eq 1 ]]; then
    exit 0
fi

mkdir -p "${RUNS_DIR}"
RUNS_DIR="$(cd "${RUNS_DIR}" && pwd)"

run_args=(
    --rm
    -i
    --init
    --cap-drop=ALL
    --security-opt=no-new-privileges
)

if [[ ${FULL} -eq 1 ]]; then
    mkdir -p "${HOME_DIR}"
    HOME_DIR="$(cd "${HOME_DIR}" && pwd)"
    run_args+=(-t "--volume=${HOME_DIR}:/home/sdr:rw")
else
    run_args+=(--network=none --read-only "--tmpfs=/tmp:rw,noexec,nosuid,size=64m")
fi

if [[ ${USE_TTY} -eq 1 && ${FULL} -eq 0 ]]; then
    run_args+=(-t)
fi

if [[ "${SELINUX_DISABLE}" == "1" ]]; then
    run_args+=(--security-opt=label=disable)
fi

if [[ "$(id -u)" -ne 0 ]]; then
    run_args+=("--userns=keep-id:uid=1000,gid=1000" --group-add=keep-groups)
fi

if [[ ${NO_USB} -eq 0 ]]; then
    if [[ -d "${USB_BUS_DIR}" ]]; then
        run_args+=(--volume="${USB_BUS_DIR}:/dev/bus/usb:rw,dev,rslave")
    else
        echo "WARNING: USB bus directory not found: ${USB_BUS_DIR} (continuing without USB mount)" >&2
    fi
fi

run_args+=(
    --volume="${RUNS_DIR}:/data/sdr_runs:rw"
    -e "SDR_RUNS_ROOT=/data/sdr_runs"
    -e "SDR_MAX_DISK_GIB=${MAX_DISK_GIB}"
)

if [[ -n "${SDR_RUN_DATE:-}" ]]; then
    run_args+=(-e "SDR_RUN_DATE=${SDR_RUN_DATE}")
fi

if [[ -n "${AGY_CLI_HIDE_ACCOUNT_INFO:-}" ]]; then
    run_args+=(-e "AGY_CLI_HIDE_ACCOUNT_INFO=${AGY_CLI_HIDE_ACCOUNT_INFO}")
fi

if [[ ${RUN_CHECK} -eq 1 && ${#cmd_args[@]} -eq 0 ]]; then
    cmd_args=(hackrf_info)
fi

exec "${PODMAN_BIN}" run "${run_args[@]}" "${IMAGE_NAME}" "${cmd_args[@]+"${cmd_args[@]}"}"
}
