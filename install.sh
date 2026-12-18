#!/usr/bin/env bash
set -euo pipefail

DEST="${QPICK_INSTALL_DIR:-$HOME/.local/bin}"
SRC="$(cd "$(dirname "$0")" && pwd)"
OS="$(uname -s)"

echo "Installing QPick Agentic Ticketing ($OS) to $DEST"

install_deps_macos() {
    if command -v brew >/dev/null 2>&1; then
        command -v python3 >/dev/null 2>&1 || brew install python
        command -v git >/dev/null 2>&1 || brew install git
        command -v tmux >/dev/null 2>&1 || brew install tmux || true
    fi
}

install_deps_linux() {
    if command -v apt-get >/dev/null 2>&1; then
        sudo apt-get update -qq || true
        sudo apt-get install -y python3 python3-pip git tmux xclip wl-clipboard libsecret-tools || true
    elif command -v dnf >/dev/null 2>&1; then
        sudo dnf install -y python3 python3-pip git tmux xclip wl-clipboard libsecret || true
    elif command -v pacman >/dev/null 2>&1; then
        sudo pacman -Sy --noconfirm python python-pip git tmux xclip wl-clipboard libsecret || true
    elif command -v zypper >/dev/null 2>&1; then
        sudo zypper install -y python3 python3-pip git tmux xclip wl-clipboard libsecret-tools || true
    fi
}

if [ "${QPICK_SKIP_DEPS:-0}" != "1" ]; then
    if [ "$OS" = "Darwin" ]; then
        install_deps_macos
    elif [ "$OS" = "Linux" ]; then
        install_deps_linux
    fi
fi

command -v python3 >/dev/null 2>&1 || { echo "Error: python3 (3.10+) is required." >&2; exit 1; }
command -v git >/dev/null 2>&1 || { echo "Error: git is required." >&2; exit 1; }

if [ -f "$SRC/requirements.txt" ] && command -v pip3 >/dev/null 2>&1; then
    pip3 install --user -r "$SRC/requirements.txt" >/dev/null 2>&1 || true
fi

mkdir -p "$DEST"
for f in qpick qcode qdeadline qdemo qexec qfan3060 qkill qmerge qsend qstream qtick qtrace qtunnel qwork claude-statusline *.py; do
    if [ -e "$SRC/$f" ]; then
        cp -f "$SRC/$f" "$DEST/$f"
    fi
done
chmod +x "$DEST"/qpick "$DEST"/qcode "$DEST"/qdeadline "$DEST"/qdemo "$DEST"/qexec "$DEST"/qfan3060 "$DEST"/qkill "$DEST"/qmerge "$DEST"/qsend "$DEST"/qstream "$DEST"/qtick "$DEST"/qtrace "$DEST"/qtunnel "$DEST"/qwork 2>/dev/null || true

if [[ ":$PATH:" != *":$DEST:"* ]]; then
    echo ""
    echo "Add $DEST to your PATH if it is not there already:"
    echo "  export PATH=\"$DEST:\$PATH\""
fi

echo ""
echo "Done. Run 'qpick' (or '$DEST/qpick --setup') to get started."
echo "You can set custom paths to agy, claude, codex, or copilot under Configuration (#) -> Agent CLI paths."
