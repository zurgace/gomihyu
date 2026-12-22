#!/bin/sh
# Gomi for Linux (64-bit PCs), in one line:
#
#   curl -fsSL https://raw.githubusercontent.com/zurgace/gomihyu/main/install.sh | sh
#
# Puts Gomi and a Python of her own into ~/.local/share/gomihyu, so Gomi needs no password. Ollama, which
# runs her model, does: if it isn't installed yet, its own installer asks for it. Adds her to the app menu
# and the desktop, then opens her. Run the same line again to update: her Discord token (app/.env) and
# everything in app/data (her memory, diary, logs, your blocked words) are kept.
set -eu

PBS="https://github.com/astral-sh/python-build-standalone/releases/download/20261210"
PBS_TGZ="cpython-3.12.16+20261210-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"
PBS_SHA="05c0406598a6c779949accd76e08e45a324791d461a3770c6966c07030b5718d"  # AI-Melee pins the same one
ARCHIVE="${GOMI_ARCHIVE:-https://github.com/zurgace/gomihyu/archive/refs/heads/main.tar.gz}"  # override: for testing
MODEL="gemma4:e4b"
DIR="${XDG_DATA_HOME:-$HOME/.local/share}/gomihyu"  # AI-Melee shares this folder (melee-outbox/): touch only ours
APP="$DIR/app"
PY="$DIR/python/bin/python3"

say() { printf '\033[1m%s\033[0m\n' "$*"; }
die() { printf '\nGomi: %s\n' "$*" >&2; exit 1; }
ask() {  # curl | sh has no stdin, so the answer comes from the terminal; with none, the answer is yes
    printf '%s [y/N] ' "$1" 2>/dev/null >/dev/tty || return 0
    read -r reply 2>/dev/null </dev/tty || return 0
    case $reply in [yY]*) return 0 ;; *) return 1 ;; esac
}

[ "$(uname -m)" = x86_64 ] || die "this installer is for 64-bit Intel/AMD PCs (x86_64) only."
# Replacing her files under a running Gomi would leave two of her answering everything twice.
if pgrep -f "$PY " >/dev/null 2>&1; then
    die "she's already running. Right-click her icon in the system tray, choose Shut down, then run the same line again."
fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$DIR"

if [ "$(cat "$DIR/python/.gomi-build" 2>/dev/null)" != "$PBS_TGZ" ]; then
    say "Downloading Gomi's own Python ..."
    curl -fL --progress-bar "$PBS/$PBS_TGZ" -o "$tmp/python.tar.gz" ||
        die "the download failed. Check your internet connection, then run the same line again."
    echo "$PBS_SHA  $tmp/python.tar.gz" | sha256sum -c --quiet - >/dev/null 2>&1 ||
        die "the Python download came out damaged (its checksum doesn't match). Run the same line again."
    rm -rf "$DIR/python"
    tar -xzf "$tmp/python.tar.gz" -C "$DIR"  # makes python/
    echo "$PBS_TGZ" >"$DIR/python/.gomi-build"
fi

say "Downloading Gomi into $APP ..."
{ curl -fL --progress-bar "$ARCHIVE" -o "$tmp/gomi.tar.gz" && tar -tzf "$tmp/gomi.tar.gz" >/dev/null; } ||
    die "the download failed. Check your internet connection, then run the same line again."
mkdir -p "$APP"
# An update replaces her code (files the new version dropped go too), never .env or data/.
find "$APP" -mindepth 1 -maxdepth 1 ! -name .env ! -name data -exec rm -rf {} +
tar -xzf "$tmp/gomi.tar.gz" -C "$APP" --strip-components=1

# Before the big downloads (her Python's packages, Ollama, her model): does she fit the graphics card?
if ! (cd "$APP" && "$PY" -m gomi.gpu); then
    ask "Install anyway?" || die "stopped. To remove what was downloaded: rm -rf \"$APP\" \"$DIR/python\""
fi

say "Installing what she needs (about 100 MB) ..."
"$PY" -m pip install -q --disable-pip-version-check --no-warn-script-location -r "$APP/requirements.txt" ||
    die "installing her Python packages failed (see above). Check your internet connection, then run the same line again."

# Qt's X11 support needs libxcb-cursor0, which Ubuntu, Mint and Debian don't always have: without it her tray
# icon and window never open (and the launch below hides why).
if [ "${XDG_SESSION_TYPE:-}" = x11 ] && ! "$PY" -c 'import ctypes; ctypes.CDLL("libxcb-cursor.so.0")' 2>/dev/null; then
    if command -v apt-get >/dev/null 2>&1; then
        say "Installing libxcb-cursor0, which her window needs. This asks for your password."
        sudo apt-get install -y libxcb-cursor0 || die "installing libxcb-cursor0 failed (see above). Run the same line again to retry."
    else
        die "her window needs the xcb-util-cursor package: install it with your package manager, then run the same line again."
    fi
fi

up() { curl -fs -m 3 http://localhost:11434 >/dev/null 2>&1; }
if ! up && ! command -v ollama >/dev/null 2>&1; then
    say "Installing Ollama, which runs her model. Its installer asks for your password: Ollama is installed for the whole PC, so it starts with it."
    curl -fsSL https://ollama.com/install.sh | sh || die "Ollama's installer failed (see above). Run the same line again to retry."
fi
tries=0
until up; do
    [ $tries -lt 30 ] || die "Ollama is installed but isn't running. Start it (or restart the PC), then run the same line again."
    tries=$((tries + 1))
    sleep 1
done
if ! curl -fs http://localhost:11434/api/tags | grep -q "\"$MODEL\""; then
    say "Downloading her model, $MODEL. It's big, so this takes a while ..."
    if command -v ollama >/dev/null 2>&1; then
        ollama pull "$MODEL"
    else  # Ollama in Docker has no command here, only its web API
        say "(No progress shows until it's done: Ollama runs without its command here, as in Docker.)"
        said=$(curl -sS http://localhost:11434/api/pull -d "{\"model\": \"$MODEL\", \"stream\": false}" 2>&1)
        case $said in *'"success"'*) ;; *) echo "$said" >&2; false ;; esac
    fi || die "her model's download failed (see above). Check your internet connection, then run the same line again."
fi

menu="${XDG_DATA_HOME:-$HOME/.local/share}/applications/gomihyu.desktop"
desk="$(xdg-user-dir DESKTOP 2>/dev/null || :)"
{ [ -d "$desk" ] && [ "$desk" != "$HOME" ]; } || desk="$HOME/Desktop"
desk="$desk/gomihyu.desktop"
mkdir -p "${menu%/*}"
for f in "$menu" "$desk"; do
    [ -d "${f%/*}" ] || continue  # no desktop folder: the app menu is enough
    cat >"$f" <<EOF
[Desktop Entry]
Type=Application
Name=Gomi
Comment=Gomihyu, the Discord bot, in the system tray
Exec="$PY" -m gomi.tray
Path=$APP
Icon=$APP/gomi/icon.png
Terminal=false
Categories=Network;Chat;
EOF
    chmod 755 "$f"  # Plasma and GNOME only run desktop-folder shortcuts marked executable
done
[ ! -f "$desk" ] || gio set "$desk" metadata::trusted true >/dev/null 2>&1 || :
update-desktop-database "${menu%/*}" >/dev/null 2>&1 || :

say "Gomi is installed: open her from your app menu or the desktop."
if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
    say "Opening her now: her icon is in the system tray, and the first time she asks for her Discord bot token."
    (cd "$APP" && nohup "$PY" -m gomi.tray >/dev/null 2>&1 &)
fi
gone="\"$APP\" \"$DIR/python\" \"$menu\""
[ ! -f "$desk" ] || gone="$gone \"$desk\""
printf 'Gomi lives in %s. To remove her: rm -rf %s (and her model: ollama rm %s)\n' "$APP" "$gone" "$MODEL"
