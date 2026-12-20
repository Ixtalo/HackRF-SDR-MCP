#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

CLIENT=""
SKIP_OPENCODE=0
SKIP_AGY=0
SKIP_CLAUDE=0
SKIP_TESTS=0
STRICT_HW=0

usage() {
    cat <<'EOF'
Usage: ./scripts/setup.sh [options]

Idempotent DevContainer / Linux setup and verification for OpenCode / Antigravity / Claude Code CLI + HackRF-SDR-MCP.

Options:
  --client <opencode|agy|claude|all>  AI CLI client(s) to install and configure (prompted if omitted in a TTY; 'both' = opencode + agy)
  --skip-opencode                     Skip installing OpenCode CLI if missing
  --skip-agy                          Skip installing Antigravity CLI (agy) if missing
  --skip-claude                       Skip installing Claude Code CLI (claude) if missing
  --skip-tests                        Skip running pytest
  --strict-hw                         Fail if HackRF One hardware is not detected by hackrf_info
  -h, --help                          Show this help message
EOF
}

client_includes() {
    local target="$1"
    case "${CLIENT}" in
        all)
            return 0
            ;;
        both)
            [[ "${target}" == "opencode" || "${target}" == "agy" ]]
            ;;
        *)
            [[ "${CLIENT}" == "${target}" ]]
            ;;
    esac
}

select_client() {
    if [[ -z "${CLIENT}" ]]; then
        if [[ -t 0 ]]; then
            echo "Select AI CLI client to provision:"
            echo "  1) agy      - Antigravity CLI (Google AI Pro / Ultra / Workspace)"
            echo "  2) opencode - OpenCode CLI (API key / Vertex AI / Ollama / multi-provider)"
            echo "  3) claude   - Claude Code CLI (Claude Pro / Max / Team / Enterprise / API)"
            echo "  4) all      - Install & configure all three [default]"
            while true; do
                read -r -p "Choice [1-4, default 4]: " choice
                case "${choice}" in
                    1|agy)
                        CLIENT="agy"
                        break
                        ;;
                    2|opencode)
                        CLIENT="opencode"
                        break
                        ;;
                    3|claude)
                        CLIENT="claude"
                        break
                        ;;
                    4|all|"")
                        CLIENT="all"
                        break
                        ;;
                    both)
                        CLIENT="both"
                        break
                        ;;
                    *)
                        echo "Invalid selection '${choice}'. Enter 1 (agy), 2 (opencode), 3 (claude), or 4 (all)." >&2
                        ;;
                esac
            done
        else
            CLIENT="all"
            echo "Non-interactive shell detected; defaulting to --client all."
        fi
    fi
    echo "Selected AI CLI client: ${CLIENT}"
}

# Prepend existing candidate dirs to PATH (args: dirs).
prepend_existing_dirs() {
    local dir
    for dir in "$@"; do
        if [[ -d "${dir}" && ":${PATH}:" != *":${dir}:"* ]]; then
            export PATH="${dir}:${PATH}"
        fi
    done
    hash -r
}

ensure_agy_path() {
    prepend_existing_dirs "${HOME}/.local/bin" "${HOME}/.antigravity/bin" "${HOME}/.gemini/antigravity-cli/bin"
}

ensure_claude_path() {
    prepend_existing_dirs "${HOME}/.local/bin" "${HOME}/.claude/local"
}

ensure_writable_xdg_cache() {
    if [[ -z "${XDG_CACHE_HOME:-}" && ! -w "${HOME}/.cache" ]]; then
        export XDG_CACHE_HOME="${HOME}/.local/cache"
        mkdir -p "${XDG_CACHE_HOME}"
    fi
}

install_opencode_wrapper_and_rc() {
    local real_bin="${HOME}/.opencode/bin/opencode"
    local wrapper_bin="${HOME}/.local/bin/opencode"
    if [[ ! -x "${real_bin}" ]]; then
        return 0
    fi

    mkdir -p "${HOME}/.local/bin"
    rm -f "${wrapper_bin}"
    cat > "${wrapper_bin}" <<'EOF'
#!/usr/bin/env bash
if [[ -z "${XDG_CACHE_HOME:-}" && ! -w "${HOME}/.cache" ]]; then
    export XDG_CACHE_HOME="${HOME}/.local/cache"
    mkdir -p "${XDG_CACHE_HOME}"
fi
exec "${HOME}/.opencode/bin/opencode" "$@"
EOF
    chmod +x "${wrapper_bin}"

    if [[ ! -w "${HOME}/.cache" && -f "${HOME}/.bashrc" ]]; then
        if ! grep -Fq '# HackRF-SDR-MCP XDG_CACHE_HOME fallback' "${HOME}/.bashrc"; then
            cat >> "${HOME}/.bashrc" <<'EOF'

# HackRF-SDR-MCP XDG_CACHE_HOME fallback
if [[ -z "${XDG_CACHE_HOME:-}" && ! -w "${HOME}/.cache" ]]; then
    export XDG_CACHE_HOME="${HOME}/.local/cache"
    mkdir -p "${XDG_CACHE_HOME}"
fi
EOF
        fi
    fi
}

ensure_opencode_path() {
    install_opencode_wrapper_and_rc
    export PATH="${HOME}/.local/bin:${PATH}"
    hash -r
}

# install_client <label> <name> <installer_url> <path_hook_fn> <skip_flag>
# Skips, reuses an existing binary, or installs via curl; exits 1 on failure.
install_client() {
    local label="$1" name="$2" url="$3" path_hook="$4" skip="$5" ver
    "${path_hook}"
    if [[ "${skip}" -eq 1 ]]; then
        echo "  ${label}: skipped (--skip-${name})."
    elif command -v "${name}" >/dev/null 2>&1; then
        ver="$("${name}" --version 2>&1 | head -n 1 || true)"
        echo "  Found existing ${name}: ${ver:-available}"
    elif command -v curl >/dev/null 2>&1; then
        echo "  Installing ${label} via official installer..."
        curl -fsSL "${url}" | bash
        "${path_hook}"
        if ! command -v "${name}" >/dev/null 2>&1; then
            echo "ERROR: ${label} installer completed, but '${name}' is still not in PATH." >&2
            exit 1
        fi
        ver="$("${name}" --version 2>&1 | head -n 1 || true)"
        echo "  Installed ${name}: ${ver:-available}"
    else
        echo "ERROR: Neither '${name}' nor 'curl' was found." >&2
        echo "Install ${label} manually with: curl -fsSL ${url} | bash" >&2
        exit 1
    fi
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --client)
            if [[ $# -lt 2 ]]; then
                echo "ERROR: --client requires a value (opencode|agy|claude|both|all)" >&2
                usage >&2
                exit 2
            fi
            case "$2" in
                opencode|agy|claude|both|all)
                    CLIENT="$2"
                    ;;
                *)
                    echo "ERROR: Invalid --client value '$2' (expected opencode, agy, claude, both, or all)" >&2
                    usage >&2
                    exit 2
                    ;;
            esac
            shift 2
            ;;
        --skip-opencode)
            SKIP_OPENCODE=1
            shift
            ;;
        --skip-agy)
            SKIP_AGY=1
            shift
            ;;
        --skip-claude)
            SKIP_CLAUDE=1
            shift
            ;;
        --skip-tests)
            SKIP_TESTS=1
            shift
            ;;
        --strict-hw)
            STRICT_HW=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

select_client

echo "[1/5] Checking system prerequisites..."
missing_bins=()
for bin in poetry python3 hackrf_info hackrf_sweep hackrf_transfer; do
    if ! command -v "${bin}" >/dev/null 2>&1; then
        missing_bins+=("${bin}")
    fi
done

if [[ ${#missing_bins[@]} -gt 0 ]]; then
    echo "ERROR: Missing required binaries in PATH: ${missing_bins[*]}" >&2
    echo "In VS Code DevContainer: run 'Dev Containers: Rebuild Container'." >&2
    echo "On native Ubuntu/Debian: install 'hackrf usbutils python3 poetry' via apt." >&2
    exit 1
fi
echo "  Found: poetry ($(poetry --version)), python3 ($(python3 --version)), hackrf CLI tools"

echo "[2/5] Installing Python dependencies with Poetry..."
poetry install --no-interaction

echo "[3/5] Provisioning AI CLI client(s) (${CLIENT})..."
if client_includes opencode; then
    ensure_writable_xdg_cache
    install_client "OpenCode CLI" opencode "https://opencode.ai/v2/install" ensure_opencode_path "${SKIP_OPENCODE}"
fi
if client_includes agy; then
    install_client "Antigravity CLI (agy)" agy "https://antigravity.google/cli/install.sh" ensure_agy_path "${SKIP_AGY}"
fi
if client_includes claude; then
    install_client "Claude Code CLI" claude "https://claude.ai/install.sh" ensure_claude_path "${SKIP_CLAUDE}"
fi

echo "  Provisioning MCP client config(s)..."
poetry run sdr-mcp provision --client "${CLIENT}" --repo-root "${REPO_ROOT}"

echo "[4/5] Running unit tests..."
if [[ ${SKIP_TESTS} -eq 1 ]]; then
    echo "  Skipped (--skip-tests)."
else
    poetry run pytest -q
fi

echo "[5/5] Running stack diagnostics (config, CLI, HackRF, MCP stdio)..."
doctor_args=(--client "${CLIENT}" --verify-cli)
if [[ ${STRICT_HW} -eq 1 ]]; then
    doctor_args+=(--strict-hw)
fi
poetry run sdr-mcp doctor "${doctor_args[@]}"

echo ""
echo "Ready! Next steps:"
if client_includes agy; then
    cat <<'EOF'
  Antigravity CLI (agy - Google AI Pro / Ultra / Workspace):
    1. Start agy from the repository root:
         agy
    2. Sign in via 'Continue with Google' (your Google AI Pro account).
    3. Verify MCP server & quota inside agy:
         /mcp
         /usage
EOF
fi
if client_includes opencode; then
    cat <<'EOF'
  OpenCode CLI:
    1. Start OpenCode from the repository root:
         opencode
    2. Configure your LLM provider inside OpenCode:
         /connect
    3. Verify the MCP server is connected:
         /mcp
EOF
fi
if client_includes claude; then
    cat <<'EOF'
  Claude Code CLI:
    1. Start Claude Code from the repository root:
         claude
    2. Sign in with your Claude account (or ANTHROPIC_API_KEY) and approve the project MCP server (.mcp.json).
    3. Verify the MCP server is connected:
         /mcp
EOF
fi
cat <<'EOF'
  Try a first passive RX prompt:
    "Check HackRF status with get_sdr_status and run a 2-second FM band sweep (88-108 MHz)."
EOF
