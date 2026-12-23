"""
Gomi as a desktop app: an icon in the system tray instead of a console window (user, 2026-10-23: "have
gomi be an app (or as a notification icon on my task bar) on my 2070box so I dont need to keep a console
open just for gomi ... be able to shut down gomi by the app too").

    venv/bin/python -m gomi.tray     (README, "Run"; the app-menu entry, gomihyu.desktop, runs this file)
    pythonw.exe -m gomi.tray         (Windows, from the installer's shortcut: no console window)

Runs her (python -m gomi) as is, her console output going to data/gomi.log (earlier runs in data/logs/,
named by when they ended). Right-click the icon: "Settings…" (settings_window.py; saving there offers to
restart her: her normal shutdown, then a start), "Open log" (the read lines for tuning the thresholds are
there now), "Shut down" (Ctrl+C: she writes her diary first; clicking again skips it). The icon goes once
she's stopped, however she stopped ("gomi goodnight" too), with a notification if she crashed; and she stops
if the tray goes. When Discord won't let her post (timed out, a permission off), a notification says why
(user, 2026-12-23: a day's timeout looked like she was ignoring them): bot.py's say_blocked logs it, and
check() reads it there. Without a token in .env (a first install), the settings window opens instead, and
she starts from its Start button (user, 2026-12-11); so it does when she stops with an error before getting
onto Discord (user, Dec 11: "open the settings window when she crashes at login"), whose Check then says
why.

Windows has no SIGTERM: she runs with GOMI_STOP_ON_EOF, and bot.py takes the end of her input like Ctrl+C.
"""

import ctypes
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

if not __package__:  # run as a file (gomihyu.desktop): the gomi package is the folder above
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gomi.settings_window import RED, SettingsWindow, open_externally, say, token_ok

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LOG = ROOT / "data" / "gomi.log"
BLOCKED = re.compile(r"^\S+ \S+ WARNING Discord won't let her post: (.+)$", re.MULTILINE)  # bot.py, say_blocked
PR_SET_PDEATHSIG = 1
# Looked up before any fork: once Qt's threads run (a first install, a restart), a lookup in the child could deadlock.
PRCTL = ctypes.CDLL(None).prctl if sys.platform == "linux" else None


def tray(app: QApplication, bot: subprocess.Popen, start) -> QSystemTrayIcon:
    """Her icon and its menu; quits the app once the bot has exited, unless "Restart her" asked for a new one
    from `start`."""
    icon = QSystemTrayIcon(QIcon(str(HERE / "icon.png")))
    icon.setToolTip("Gomi")
    menu = QMenu()
    settings = menu.addAction("Settings…")
    menu.addAction("Open log", lambda: open_externally(str(LOG)))
    stop = menu.addAction("Shut down")
    stopping = again = killed = False  # her shutdown has begun; she starts again once she's off; she was killed
    window = None
    heard = 0  # bytes of her log already looked through for notices

    def shut_down(restart=False):
        nonlocal stopping, again, killed
        if bot.poll() is not None:
            app.quit()  # she's already off (her setup window is up after a failed login)
            return
        if stopping and restart:
            return  # already on her way down
        again = restart
        if sys.platform != "win32":
            bot.terminate()  # SIGTERM, which bot.py takes like Ctrl+C: a second one skips the diary
        elif stopping:
            bot.kill()  # the second click: skip her diary
            killed = True  # exit code 1, not a crash
        else:
            bot.stdin.close()  # the end of her input: bot.py (GOMI_STOP_ON_EOF) takes it like Ctrl+C
        stopping = True
        stop.setText("Skip her diary and shut down")
        icon.setToolTip(f"Gomi: writing her diary, then {'starting again' if restart else 'shutting down'}")

    def open_settings():
        nonlocal window
        if not (window and window.isVisible()):
            window = SettingsWindow()
            window.go.connect(lambda: shut_down(restart=True))
        window.show()
        window.raise_()
        window.activateWindow()

    def tell_blocked():
        nonlocal heard
        if not LOG.exists():
            return
        with open(LOG, "rb") as log:
            log.seek(heard)
            new = log.read()
        new = new[:new.rfind(b"\n") + 1]  # a line she's still writing waits for the next look
        heard += len(new)
        for why in BLOCKED.findall(new.decode("utf-8", "replace")):
            icon.showMessage("Gomi can't post", why.strip(), QSystemTrayIcon.MessageIcon.Warning)

    def check():
        nonlocal bot, stopping, again, heard
        tell_blocked()
        if (code := bot.poll()) is None:
            return
        if again:
            bot, stopping, again, heard = start(), False, False, 0  # a new log
            stop.setText("Shut down")
            icon.setToolTip("Gomi")
            return
        timer.stop()
        if code == 0 or killed:
            app.quit()
            return
        output = LOG.read_text(encoding="utf-8", errors="replace") if LOG.exists() else ""
        if not stopping and "Logged in as" not in output:  # bot.py's line once she's on Discord
            # Else the next start, with a token in .env, would skip the window and crash again.
            not_on_discord("Discord didn't take her token: paste a new one." if "LoginFailure" in output else
                           "She couldn't get onto Discord. Press Check to see why; if it says she's ready, her log "
                           "says (right-click her icon, Open log).")
            return
        icon.showMessage("Gomi stopped", f"She crashed (exit code {code}): see {LOG}", QSystemTrayIcon.MessageIcon.Critical)
        QTimer.singleShot(5000, app.quit)  # time for the notification to go out

    def not_on_discord(why):
        """She stopped before getting onto Discord (her token reset, Message Content Intent off, no internet): the
        setup window, whose Check says which; its Start starts her again, closing it quits."""
        nonlocal window
        icon.showMessage("Gomi stopped", why, QSystemTrayIcon.MessageIcon.Warning)
        window = SettingsWindow(first_run=True)
        say(window.status, why, RED)
        window.go.connect(start_again)
        window.closed.connect(app.quit)
        window.show()

    def start_again():
        nonlocal again
        again = True  # check() starts her again, as after "Restart her"
        timer.start()

    settings.triggered.connect(open_settings)
    stop.triggered.connect(lambda: shut_down())
    icon.setContextMenu(menu)
    icon.show()
    timer = QTimer(icon, timeout=check, interval=1000)
    timer.start()
    return icon


def start() -> subprocess.Popen:
    """Starts her, her output going to a new data/gomi.log; the last run's moves to data/logs/."""
    if LOG.exists():
        # Every run's log is kept (Nov 24): one old copy held a day of room reads, too few to tune the thresholds.
        # shortcut: never pruned (~25KB a run), prune if data/logs/ ever gets big.
        stamp = time.strftime("gomi-%Y-%m-%d-%H%M%S", time.localtime(LOG.stat().st_mtime))
        old = LOG.parent / "logs" / f"{stamp}.log"
        old.parent.mkdir(exist_ok=True)
        suffix = 1
        while old.exists():
            old = old.with_name(f"{stamp}-{suffix}.log")
            suffix += 1
        LOG.replace(old)
    if sys.platform == "win32":  # her input closes when Shut down closes it, or when the tray goes
        how = dict(stdin=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW,
                   # her log in UTF-8: in Windows' own character set its emoji came out as codes
                   env=dict(os.environ, GOMI_STOP_ON_EOF="1", PYTHONIOENCODING="utf-8"))
    else:  # she gets SIGTERM (and writes her diary) if the tray dies or is killed
        how = dict(stdin=subprocess.DEVNULL, preexec_fn=lambda: PRCTL(PR_SET_PDEATHSIG, signal.SIGTERM))
    with open(LOG, "w") as out:
        return subprocess.Popen([sys.executable, "-u", "-m", "gomi"], cwd=ROOT, stdout=out, stderr=subprocess.STDOUT,
                                **how)


def main() -> None:
    LOG.parent.mkdir(exist_ok=True)
    lock = QLockFile(str(LOG.parent / "tray.lock"))
    lock.setStaleLockTime(0)  # held while the tray runs; a dead tray's lock is freed by its process id
    if not lock.tryLock(0):
        sys.exit("Gomi's already running (her icon's in the tray)")  # two would answer everything twice
    bot = start() if token_ok() else None  # before Qt's threads, when she can start right away
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    held = []  # her icon: unreferenced, Python would delete it
    if bot:
        held.append(tray(app, bot, start))
    else:
        window = SettingsWindow(first_run=True)
        window.go.connect(lambda: held.append(tray(app, start(), start)))
        window.closed.connect(app.quit)
        window.show()
    app.exec()


if __name__ == "__main__":
    main()
