"""
Her setup and settings window (user, 2026-12-11: installing her should be as easy as it gets, on Linux and
Windows, for people who aren't technical, don't read guides and want to play with her right away). One window,
essentials first: whether the graphics card and Ollama are ready, connecting her to Discord, how much she joins
in, her blocked words;
every other setting under Advanced.

tray.py opens it instead of starting her while .env has no usable token (a first install: she starts from its
Start button), and from its "Settings…". She reads her settings when she starts, so saving offers to restart her.
The token only goes to discord.com (the Check) and .env, and is never logged.
"""

import json
import os
import re
import shutil
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import dotenv_values
from PySide6.QtCore import QObject, QProcess, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from . import gpu
from .censor import DEFAULT, EDITED
from .melee import default_outbox, load_channel

ROOT = Path(__file__).resolve().parent.parent
ENV, EXAMPLE = ROOT / ".env", ROOT / ".env.example"
TOKEN, PLACEHOLDER = "DISCORD_BOT_TOKEN", "your-bot-token-here"  # .env.example's stand-in
PORTAL = "https://discord.com/developers/applications"
DISCORD_APP = "https://discord.com/api/v10/applications/@me"
# View Channels, Send Messages, Read Message History, Add Reactions (README, "Setup")
INVITE = "https://discord.com/oauth2/authorize?client_id={}&scope=bot&permissions=68672"
MESSAGE_CONTENT = 1 << 18 | 1 << 19  # the app's flag for Message Content Intent: verified bots, other bots
STYLE = "CHIME_STYLE"
STYLES = {"shy": "Shy: mostly reads along", "regular": "Regular: joins in now and then", "loud": "Loud: joins in a lot"}
GREEN, ORANGE, RED = "#2e7d32", "#b26a00", "#c62828"


def example() -> list[tuple[str, str, str]]:
    """(key, default, help) for each setting in .env.example; help is the comment just above the key, if any."""
    found, notes = [], []
    for line in EXAMPLE.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            notes.append(line.lstrip("# "))
        elif "=" in line:
            key, _, default = line.partition("=")
            found.append((key, default, " ".join(notes)))
            notes = []
    return found


def number_type(key: str, default: str) -> type | None:
    """int or float for a setting bot.py turns into a number at start (text there stops her), None for the rest."""
    if key.endswith(("_HOURS", "_MINUTES")) or re.fullmatch(r"\d+\.\d+", default):
        return float
    return int if default.isdigit() or key.endswith("_ID") else None


def env_values() -> dict[str, str]:
    return {key: value or "" for key, value in dotenv_values(ENV).items()} if ENV.exists() else {}


def token_ok() -> bool:
    """Whether .env has a token to start her with: not missing, not .env.example's placeholder."""
    return env_values().get(TOKEN, "").strip() not in ("", PLACEHOLDER)


def env_text(value: str) -> str:
    """A value as .env text that python-dotenv reads back as is (bar ${NAME}, which it fills in, as for her):
    bare if plain, else single-quoted."""
    if re.fullmatch(r"[\w.:/@,+-]*", value):
        return value
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def save_env(values: dict[str, str]) -> None:
    """Rewrites .env in .env.example's order, with its comments; keys it doesn't list (the user's own) follow."""
    lines, listed = [], set()
    for line in EXAMPLE.read_text(encoding="utf-8").splitlines():
        key, equals, default = line.partition("=")
        if equals and not line.startswith("#"):
            listed.add(key)
            line = f"{key}={env_text(values.get(key, default))}"
        lines.append(line)
    lines += [f"{key}={env_text(value)}" for key, value in values.items() if key not in listed]
    ENV.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if sys.platform != "win32":
        ENV.chmod(0o600)  # her Discord token: only this user reads it


def check_token(token: str) -> tuple[bool, str, str | None]:
    """Asks Discord about the bot with this token: (ready to start her, what to tell the person, its app id)."""
    request = urllib.request.Request(DISCORD_APP, headers={
        "Authorization": f"Bot {token}", "User-Agent": "DiscordBot (https://github.com/zurgace/gomihyu, 1)"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            app = json.load(response)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            return False, "Discord didn't take that token: on the Bot tab, press Reset Token and copy the new one.", None
        return False, f"Discord answered with an error ({e.code}): try again in a minute.", None
    except (OSError, ValueError):
        return False, "Couldn't reach Discord: check the internet connection.", None
    name = (app.get("bot") or {}).get("username") or app.get("name")
    if not app.get("flags", 0) & MESSAGE_CONTENT:
        return False, (f"That's {name}, but Message Content Intent is off. In the Developer Portal, on her Bot tab, "
                       "switch on Message Content Intent, press Save Changes, then Check again."), app.get("id")
    return True, f"That's {name}: ready.", app.get("id")


def ollama_status(url: str, model: str, made_for: str) -> tuple[bool, str]:
    """Whether Ollama answers and has her model. made_for: the one the installer downloads, the only one recommended
    (the user, Dec 22: steer people to it; whoever picks another figures that out themselves)."""
    try:
        with urllib.request.urlopen(url.split("/api/")[0] + "/api/tags", timeout=5) as response:
            names = {listed.get("name") for listed in json.load(response).get("models", [])}
    except (OSError, ValueError):
        return False, "Ollama isn't running: open Ollama."
    if model in names or f"{model}:latest" in names:
        return True, f"Ollama is running and has her model ({model})."
    if model != made_for:
        return False, (f"Ollama doesn't have {model}. Gomi is made for {made_for}: put that in OLLAMA_MODEL under "
                       "Advanced settings.")
    return False, "Her model isn't downloaded: run the installer again."


def melee_hint(env: dict[str, str]) -> bool:
    """AI-Melee is on this PC (or has left her Melee lines) and no channel gets her Melee posts yet."""
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    outbox = Path(env.get("MELEE_OUTBOX", "").strip() or default_outbox()).expanduser()
    installed = (data / "ai-melee").exists() or any(outbox.glob("*.json"))
    channel = load_channel(ROOT / "data" / "melee_channel.json") or env.get("MELEE_CHANNEL_ID", "").strip() not in ("", "0")
    return installed and not channel


def open_externally(target: str) -> None:
    """Opens a file or web page the way the desktop would."""
    if sys.platform == "win32":
        os.startfile(target)
    else:
        # xdg-open with her own environment, not QDesktopServices: pip Qt asks the desktop portal, and one woken
        # by a boot service before login has no display, so the editor it starts crashes (Nov 18, Nov 22).
        QProcess.startDetached("xdg-open", [target])


class Later(QObject):
    """Runs a slow call (loading her, asking Discord) off the UI thread, then shows its result on it."""
    done = Signal(object, object)

    def __init__(self, parent: QObject):
        super().__init__(parent)
        self.done.connect(self.show)

    def run(self, work, then) -> None:
        threading.Thread(target=lambda: self.done.emit(then, work()), daemon=True).start()

    def show(self, then, result) -> None:
        then(result)


def say(label: QLabel, text: str, colour: str = "") -> None:
    label.setText(text)
    label.setStyleSheet(f"color: {colour}" if colour else "")
    label.show()


def wrapped(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    return label


def box(title: str, *widgets: QWidget) -> QGroupBox:
    group = QGroupBox(title)
    layout = QVBoxLayout(group)
    for widget in widgets:
        layout.addWidget(widget)
    return group


class SettingsWindow(QWidget):
    go = Signal()      # Start (first run) or Restart her
    closed = Signal()  # closed by the person, not by Start

    def __init__(self, first_run: bool = False):
        super().__init__()
        if not ENV.exists():
            shutil.copyfile(EXAMPLE, ENV)
        self.first_run, self.env, self.later = first_run, env_values(), Later(self)
        self.settings = example()
        defaults = {key: default for key, default, _ in self.settings}
        setting = lambda key: self.env.get(key) or defaults.get(key, "")
        self.setWindowTitle("Gomi: setup" if first_run else "Gomi: settings")
        self.setWindowIcon(QIcon(str(Path(__file__).with_name("icon.png"))))
        self.resize(620, 760)
        page = QWidget()
        layout = QVBoxLayout(page)

        self.card, self.loaded = wrapped("Looking at the graphics card…"), wrapped()
        self.loaded.hide()
        layout.addWidget(box("Graphics card", self.card, self.loaded))
        self.later.run(gpu.verdict, lambda found: say(self.card, found[1], GREEN if found[0] else ORANGE))

        self.ollama, self.recheck = wrapped("Asking Ollama…"), QPushButton("Check again")
        self.recheck.hide()
        layout.addWidget(box("Ollama", self.ollama, self.recheck))
        ollama = lambda: (setting("OLLAMA_URL"), setting("OLLAMA_MODEL"))  # as last saved, so Check again sees a change

        def ask_ollama():
            self.recheck.hide()
            self.later.run(lambda: ollama_status(*ollama(), defaults["OLLAMA_MODEL"]), answered)

        def answered(status):
            say(self.ollama, status[1], GREEN if status[0] else RED)
            self.recheck.setVisible(not status[0])
            if status[0]:  # loading her takes a few seconds
                say(self.loaded, "Loading her to see how she fits on the graphics card…")
                self.later.run(lambda: gpu.loaded_verdict(*ollama(), int(setting("OLLAMA_NUM_CTX"))),
                               lambda fit: say(self.loaded, fit[1], GREEN if fit[0] else ORANGE))

        self.recheck.clicked.connect(ask_ollama)
        ask_ollama()

        steps = wrapped("1. Press <b>Open the Discord Developer Portal</b>, sign in, and click <b>New Application</b>.<br>"
                        "2. Open the <b>Bot</b> tab, press <b>Reset Token</b>, and copy the token.<br>"
                        "3. On the same tab, switch on <b>Message Content Intent</b> and press <b>Save Changes</b>.<br>"
                        "4. Paste the token here and press <b>Check</b>.")
        portal = QPushButton("Open the Discord Developer Portal")
        portal.clicked.connect(lambda: open_externally(PORTAL))
        token = setting(TOKEN)
        self.token = QLineEdit("" if token == PLACEHOLDER else token)
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.token.setPlaceholderText("Paste her token here")
        self.check = QPushButton("Check")
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(self.token)
        line.addWidget(self.check)
        self.checked, self.invite, self.app_id = wrapped(), QPushButton("Invite her to your server"), None
        self.checked.hide()
        self.invite.hide()
        self.check.clicked.connect(self.check_token)
        self.token.textEdited.connect(self.token_changed)
        self.invite.clicked.connect(lambda: open_externally(INVITE.format(self.app_id)))
        layout.addWidget(box("Discord", steps, portal, row, self.checked, self.invite))

        self.style = QComboBox()
        for style, text in STYLES.items():
            self.style.addItem(text, style)
        known = self.style.findData(setting(STYLE).strip().lower())
        self.style.setCurrentIndex(known if known >= 0 else self.style.findData("regular"))  # as bot.py takes a typo
        layout.addWidget(box("How much she joins in", wrapped(
            "In talk that isn't aimed at her. Anyone who says her name, @s her or replies to her gets an answer."),
            self.style))

        self.words = QPlainTextEdit((EDITED if EDITED.exists() else DEFAULT).read_text(encoding="utf-8"))
        self.words.setMinimumHeight(160)
        layout.addWidget(box("Blocked words", wrapped(
            "If a reply of hers has one of these words, she posts an emoji instead. One word per line (a plural "
            "“s” is caught too); lines starting with # are notes."), self.words))

        self.advanced = advanced = QPushButton("Advanced settings ▸")
        advanced.setFlat(True)
        advanced.setCheckable(True)
        more = QWidget()
        form = QFormLayout(more)
        self.fields = {}
        for key, default, notes in self.settings:
            if key in (TOKEN, STYLE):
                continue  # they're above
            self.fields[key] = QLineEdit(self.env.get(key, default))
            form.addRow(key, self.fields[key])
            if notes:
                form.addRow("", wrapped(f"<small>{notes}</small>"))
        more.hide()
        advanced.toggled.connect(lambda shown: (more.setVisible(shown),
                                                advanced.setText(f"Advanced settings {'▾' if shown else '▸'}")))
        layout.addWidget(advanced)
        layout.addWidget(more)
        if melee_hint(self.env):
            layout.addWidget(wrapped("AI-Melee is installed: say “gomi post melee here” in the channel where her "
                                     "Melee posts should go."))
        layout.addStretch()

        self.scroll = scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        self.status = wrapped()
        self.restart = QPushButton("Restart her")
        self.restart.hide()
        self.restart.clicked.connect(lambda: (self.go.emit(), self.hide()))
        self.save_button = QPushButton("Start Gomi" if first_run else "Save")
        self.save_button.setDefault(True)
        self.save_button.setEnabled(not first_run)  # she starts once a token passes the Check
        self.save_button.clicked.connect(self.save)
        bottom = QHBoxLayout()
        bottom.addWidget(self.status, 1)
        bottom.addWidget(self.restart)
        bottom.addWidget(self.save_button)
        outer = QVBoxLayout(self)
        outer.addWidget(scroll)
        outer.addLayout(bottom)

    def check_token(self) -> None:
        token = self.token.text().strip()
        if not token:
            say(self.checked, "Paste her token first.", RED)
            return
        self.check.setEnabled(False)
        say(self.checked, "Asking Discord…")
        self.later.run(lambda: check_token(token), self.token_checked)

    def token_checked(self, result) -> None:
        ready, text, self.app_id = result
        say(self.checked, text, GREEN if ready else RED)
        self.check.setEnabled(True)
        self.invite.setVisible(bool(self.app_id))
        if self.first_run:
            self.save_button.setEnabled(ready)

    def token_changed(self) -> None:
        self.invite.hide()
        if self.first_run:
            self.save_button.setEnabled(False)

    def save(self) -> None:
        # An emptied field goes back to its default: bot.py can't start on HISTORY_LENGTH=
        values = {**self.env, **{key: self.fields[key].text().strip() or default
                                 for key, default, _ in self.settings if key in self.fields}}
        for key, default, _ in self.settings:
            kind = number_type(key, default)
            try:
                if kind and values[key]:
                    kind(values[key])
            except ValueError:
                say(self.status, f"Not saved: {key} needs a {'whole ' if kind is int else ''}number, not "
                                 f"“{values[key]}”.", RED)
                self.advanced.setChecked(True)
                self.fields[key].setFocus()
                QTimer.singleShot(0, lambda: self.scroll.ensureWidgetVisible(self.fields[key]))  # once it's laid out
                return
        values[STYLE] = self.style.currentData()
        values[TOKEN] = self.token.text().strip() or self.env.get(TOKEN) or PLACEHOLDER  # never drop the token
        save_env(values)
        self.env = values
        words = self.words.toPlainText()
        if EDITED.exists() or words != DEFAULT.read_text(encoding="utf-8"):  # unedited, updates still reach her
            EDITED.parent.mkdir(exist_ok=True)
            EDITED.write_text(words, encoding="utf-8")
        if self.first_run:
            self.hide()
            self.go.emit()
            return
        say(self.status, "Saved. She reads her settings when she starts.")
        self.restart.show()

    def closeEvent(self, event) -> None:
        self.closed.emit()
        super().closeEvent(event)
