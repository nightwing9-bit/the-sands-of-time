#!/bin/bash
# Interpreter-independent prerequisite discovery and bounded OS package preparation.
set -eu
operation="${1:-}"
application="${2:-}"
component="${3:-}"
permission="${4:-}"
case "$application" in ghostlap|revenant) ;; *) echo 'Choose ghostlap or revenant.' >&2; exit 2 ;; esac
case "$operation" in host-check|host-prepare) ;; *) exit 2 ;; esac
os="$(uname -s)"
arch="$(uname -m)"
if [ "$os" = Darwin ] && command -v sysctl >/dev/null 2>&1 &&
    [ "$(sysctl -n hw.optional.arm64 2>/dev/null || true)" = 1 ]; then arch=arm64; fi
directory="$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
present() { command -v "$1" >/dev/null 2>&1; }
kiro_ready() { present kiro-cli || [ -x "$HOME/.local/bin/kiro-cli" ]; }
node_version=24.21.0
node_root="$HOME/.local/share/marrow-local/node-$node_version"
node_archive() {
    case "$os:$arch" in
        Darwin:arm64) node_file=darwin-arm64.tar.gz; node_sha=bed7eea5325e1108f32ce5228ddd6a5f0f08a499ee42aa7442aea583702f6057 ;;
        Darwin:x86_64) node_file=darwin-x64.tar.gz; node_sha=1462cb3b3046b815cf8ea436d3da450ec1a9f11dac7e5a46b0ada5305d7e8097 ;;
        Linux:aarch64|Linux:arm64) node_file=linux-arm64.tar.gz; node_sha=724282c3b43aec998aa9527380465b45d229e021b58035f5f4f63095eabfe5d5 ;;
        Linux:x86_64) node_file=linux-x64.tar.gz; node_sha=6e1db87ef58b8819e5d5402eff1536491b18edd8eb7bee5ef7897876e88dc5ff ;;
        *) return 1 ;;
    esac
    present curl && present tar && (present sha256sum || present shasum)
}
installed_archive() {
    [ -L "$node_root" ] || return 1
    linked="$(readlink "$node_root")" || return 1
    case "$linked" in "$parent"/.node-stage.*/node) ;; *) return 1 ;; esac
    [ -x "$node_root/bin/node" ] && [ -x "$node_root/bin/npm" ] &&
        [ "$("$node_root/bin/node" --version)" = "v$node_version" ]
}
install_node_archive() (
    umask 077
    parent="${node_root%/*}"
    mkdir -p "$parent"
    [ ! -L "$parent" ] || return 1
    if [ -e "$node_root" ] || [ -L "$node_root" ]; then
        installed_archive
        return $?
    fi
    storage="$(LC_ALL=C df -Pk "$parent" | awk 'NR==2 {print $4}')"
    [ "${storage:-0}" -ge 262144 ] || { echo 'Node preparation requires 256 MiB free.' >&2; return 1; }
    scratch="$(mktemp -d "$parent/.node-stage.XXXXXXXX")" || return 1
    trap 'if [ "$(readlink "$node_root" 2>/dev/null)" != "$scratch/node" ]; then rm -rf -- "$scratch"; fi' EXIT
    archive="$scratch/node.tar.gz"
    curl --fail --silent --show-error --proto '=https' --max-time 90 \
        --output "$archive" "https://nodejs.org/dist/v$node_version/node-v$node_version-$node_file" || return 1
    if present sha256sum; then sum="$(sha256sum "$archive")"; else sum="$(shasum -a 256 "$archive")"; fi
    [ "${sum%% *}" = "$node_sha" ] || { echo 'Node archive checksum mismatch.' >&2; return 1; }
    mkdir "$scratch/node"
    tar -xzf "$archive" -C "$scratch/node" --strip-components 1 || return 1
    [ "$("$scratch/node/bin/node" --version)" = "v$node_version" ] || return 1
    rm -- "$archive"
    # One publication wins; a concurrent loser removes only its own staging tree.
    ln -s -n "$scratch/node" "$node_root" 2>/dev/null || installed_archive
)
python_ready() { present python3 && python3 -I -c 'import sys; sys.exit(sys.version_info < (3,10))' >/dev/null 2>&1; }
node_ready() {
    present node && node -e 'const n=process.versions.node.split(".").map(Number); process.exit(n[0]>=20?0:1)' >/dev/null 2>&1 && present npm
}
docker_ready() {
    present docker && docker compose version >/dev/null 2>&1
}
browser_ready() {
    if [ -n "${MARROW_BROWSER_EXECUTABLE:-}" ] && [ -x "$MARROW_BROWSER_EXECUTABLE" ]; then return 0; fi
    if [ "$os" = Darwin ]; then
        [ -x '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' ] ||
        [ -x '/Applications/Chromium.app/Contents/MacOS/Chromium' ] ||
        [ -x '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge' ]
    else
        present google-chrome || present google-chrome-stable || present chromium ||
        present chromium-browser || present microsoft-edge
    fi
}
bit() { if "$@"; then printf true; else printf false; fi; }

if [ "$operation" = host-check ]; then
    docker=null
    if [ "$application" = ghostlap ]; then docker="$(bit docker_ready)"; fi
    free_kib="$(LC_ALL=C df -Pk "$directory" | awk 'NR==2 {print $4}')"
    printf '{"schemaVersion":1,"application":"%s","os":"%s","architecture":"%s","freeKiB":%s,"git":%s,"kiro":%s,"python310":%s,"node20AndNpm":%s,"dockerCompose":%s,"systemBrowserCandidate":%s,"checkpoint":"HOST_DISCOVERED","next":"host-prepare APP COMPONENT or retry workflow discovery"}\n' \
      "$application" "$os" "$arch" "${free_kib:-null}" "$(bit present git)" "$(bit kiro_ready)" \
      "$(bit python_ready)" "$(bit node_ready)" "$docker" "$(bit browser_ready)"
    exit 0
fi

case "$component" in
    python) check=python_ready; docs=https://www.python.org/downloads/ ;;
    node) check=node_ready; docs=https://nodejs.org/en/download ;;
    docker)
        [ "$application" = ghostlap ] || { echo 'Prepared Revenant has no Docker installation step.' >&2; exit 2; }
        check=docker_ready
        docs=https://docs.docker.com/engine/install/
        if [ "$os" = Darwin ]; then docs=https://docs.docker.com/desktop/setup/install/mac-install/; fi ;;
    browser) check=browser_ready; docs=https://www.google.com/chrome/ ;;
    mcp) check=mcp_ready; docs=docs/marrow-local/mcp.md ;;
    *) echo 'Choose python, node, docker, browser or mcp.' >&2; exit 2 ;;
esac
mcp_ready() {
    node_ready && (cd "$directory/../.." &&
        node --input-type=module -e 'import {missingPackages} from "./tools/marrow-runtime-mcp/dependencies.mjs"; process.exit(missingPackages().length ? 1 : 0)') >/dev/null 2>&1
}
report() {
    printf '{"application":"%s","component":"%s","checkpoint":"%s","method":"%s","documentation":"%s","authorization":"--allow-install","next":"%s","completionEvidence":"host-check and post-install version or pinned package check"}\n' \
        "$application" "$component" "$1" "$2" "$docs" "$3"
}
if "$check"; then report VERIFIED existing 'Continue launch discovery or retry the blocked step'; exit 0; fi

method=official-installer
if [ "$component" = mcp ]; then
    node_ready || { report PREREQUISITE_REQUIRED npm 'Prepare Node and npm first'; exit 3; }
    method=npm
elif [ "$component" = node ] && node_archive; then
    method=node-official-archive
    docs=https://nodejs.org/en/blog/release/v24.21.0
elif [ "$os" = Darwin ] && present brew; then
    method=homebrew
elif [ "$os" = Linux ] && [ "$component" = python ] && present apt-get; then
    method=apt
elif [ "$os" = Linux ] && [ "$component" = python ] && present dnf; then
    method=dnf
fi
if [ "$method" = official-installer ]; then
    report MANUAL_ACTION_REQUIRED "$method" 'Follow official installation for this OS and CPU, finish approvals and any reboot, then retry host-check'
    exit 3
fi
if [ "$permission" != --allow-install ]; then
    report AUTHORIZATION_REQUIRED "$method" 'Rerun host-prepare APP COMPONENT --allow-install'
    exit 4
fi
report INSTALL_STARTED "$method" 'If interrupted, rerun this exact host-prepare command'
elevate() {
    if [ "$(id -u)" = 0 ]; then "$@"; else sudo "$@"; fi
}
install_selected() {
    case "$method:$component" in
        node-official-archive:node) install_node_archive ;;
        homebrew:python) brew install python@3.13 ;;
        homebrew:node) brew install node@24 ;;
        homebrew:docker) brew install --cask docker-desktop ;;
        homebrew:browser) brew install --cask google-chrome ;;
        apt:python) elevate apt-get install python3 ;;
        dnf:python) elevate dnf install python3 ;;
        npm:mcp) npm --prefix "$directory/../marrow-runtime-mcp" run prepare-local ;;
    esac
}
if ! install_selected >&2; then
    report INSTALL_INTERRUPTED "$method" 'Resolve the installer error, then retry the same command'
    exit 7
fi
if ! "$check"; then
    if [ "$method" = node-official-archive ]; then
        report RECHECK_REQUIRED "$method" 'Prepend $HOME/.local/share/marrow-local/node-24.21.0/bin to PATH and rerun host-check'
        exit 3
    fi
    report RECHECK_REQUIRED "$method" 'Use the installer-reported PATH, start a new shell or finish OS setup, then retry'
    exit 3
fi
report VERIFIED "$method" 'Continue launch discovery or retry the blocked step'
