import os as _os; REPO, TMP = _os.environ["GOMI_REPO"], _os.environ["GOMI_TMP"]  # set by tests/run_all.sh
# tray.py with a fake bot (gomi/__main__.py): Shut down sends SIGTERM (again: skip the diary), or on Windows closes
# her input (again: kills her, which isn't a crash), the tray quits when she exits (later after a crash), Settings…
# then Restart her shuts her down and starts her again, her output lands in data/gomi.log, a second tray won't
# start, killing the tray stops her, a crash before she got onto Discord (her token refused, ...) opens the setup
# window (whose Start starts her again), Discord refusing her posts shows a notice, and a first run (no .env) opens the settings window and starts her from it.
import os, shutil, signal, subprocess, sys, time, types
from pathlib import Path
os.environ["QT_QPA_PLATFORM"] = "offscreen"
T = Path(TMP); G = T / "gomi"; G.mkdir()
for name in ["tray.py", "icon.png", "settings_window.py", "gpu.py", "melee.py", "censor.py", "slurs.txt"]:
    shutil.copy(f"{REPO}/gomi/{name}", G)
(G / "__init__.py").touch()
example = Path(REPO, ".env.example").read_text()
assert "http://localhost:11434" in example  # the settings window asks a closed port, never the real Ollama
(T / ".env.example").write_text(example.replace("http://localhost:11434", "http://127.0.0.1:9"))
(T / ".env").write_text("DISCORD_BOT_TOKEN=fake-token\nOLLAMA_URL=http://127.0.0.1:9/api/chat\n")
(G / "__main__.py").write_text("""import os, signal, sys, time
print("Logged in as Gomihyu 🔥", os.getpid(), file=sys.stderr, flush=True)  # stderr, as her logging does
if os.environ.get("FAKE_CRASH"): sys.exit(3)
if os.environ.get("GOMI_STOP_ON_EOF"):  # Windows: her input closing is her Ctrl+C
    sys.stdin.read(); open("marker", "a").write("diary\\n"); time.sleep(2); sys.exit(0)
terms = []
def term(*_):
    terms.append(1); open("marker", "a").write("diary\\n" if len(terms) == 1 else "skip\\n")
    if len(terms) == 2: sys.exit(0)
signal.signal(signal.SIGTERM, term)
while not terms: time.sleep(0.05)
time.sleep(2)  # "writing her diary": a second SIGTERM in here skips it
""")
sys.path.insert(0, TMP)
from gomi import gpu, tray, settings_window
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
gpu.cards = lambda: []
app = QApplication([])
def fake(**env): return subprocess.Popen([sys.executable, "-m", "gomi"], cwd=T, env=dict(os.environ, **env))
def wait_for(cond, secs=10):
    end = time.time() + secs
    while not cond() and time.time() < end: time.sleep(0.05)
    return cond()
def action(icon, text): return [a for a in icon.contextMenu().actions() if a.text() == text][0]
def shown(): return [w for w in app.topLevelWidgets() if isinstance(w, settings_window.SettingsWindow) and w.isVisible()]
marker = T / "marker"

bot = fake(); time.sleep(0.5)
icon = tray.tray(app, bot, fake)
assert not icon.icon().isNull()                                       # icon.png, her app image
assert [a.text() for a in icon.contextMenu().actions()] == ["Settings…", "Open log", "Shut down"]
(T / "xdg-open").write_text(f'#!/bin/sh\necho "$@" > "{T}/opened"\n'); (T / "xdg-open").chmod(0o755)
os.environ["PATH"] = f"{T}:{os.environ['PATH']}"                       # Open log: xdg-open on gomi.log, no portal
action(icon, "Open log").trigger()
assert wait_for(lambda: (T / "opened").exists() and (T / "opened").read_text().strip() == str(tray.LOG))
stop = action(icon, "Shut down")
texts = []
QTimer.singleShot(100, lambda: (stop.trigger(), texts.append(stop.text())))
QTimer.singleShot(600, stop.trigger)
start = time.time(); app.exec()
assert bot.returncode == 0 and marker.read_text() == "diary\nskip\n", marker.read_text()
assert texts == ["Skip her diary and shut down"] and time.time() - start < 4
icon.hide(); marker.unlink()

bot = fake(); time.sleep(0.5)                                         # one click: she writes the diary, then quits
icon = tray.tray(app, bot, fake); QTimer.singleShot(100, action(icon, "Shut down").trigger)
app.exec()
assert bot.returncode == 0 and marker.read_text() == "diary\n"
icon.hide(); marker.unlink()

tray.LOG.parent.mkdir(); tray.LOG.write_text("Logged in as Gomihyu\n")  # (the fakes print elsewhere)
bot = fake(FAKE_CRASH="1")                                            # crash once on Discord: notification, quits 5s later
icon = tray.tray(app, bot, fake); start = time.time(); app.exec()
assert bot.returncode == 3 and 5 <= time.time() - start < 9 and not shown()
icon.hide()

# A crash before she got onto Discord: the setup window, saying why, not a quit; its Start starts her again, and
# Shut down while it's up quits. A refused token (reset) is named; the rest (intent off, no internet), the Check says.
for output, why, press in [("discord.errors.LoginFailure: Improper token has been passed.\n", "Discord didn't take her token", "Start"),
                           ("discord.errors.PrivilegedIntentsRequired: Shard ID None is requesting privileged intents\n",
                            "She couldn't get onto Discord. Press Check", "Start"),
                           ("Traceback (most recent call last):\n", "She couldn't get onto Discord", "Shut down")]:
    tray.LOG.write_text(output)
    bot = fake(FAKE_CRASH="1"); started = []
    icon = tray.tray(app, bot, lambda: started.append(fake()) or started[-1])
    def refused():
        if not shown(): return QTimer.singleShot(200, refused)
        window, = shown()
        assert window.first_run and window.token.text() == "fake-token" and window.status.text().startswith(why)
        if press == "Shut down": return action(icon, "Shut down").trigger()
        window.save_button.setEnabled(True); window.save_button.click()  # as once the Check passes (tested below)
    QTimer.singleShot(200, refused)
    def back():
        if started and icon.toolTip() == "Gomi":
            poll.stop(); QTimer.singleShot(500, action(icon, "Shut down").trigger)
    poll = QTimer(interval=200, timeout=back); poll.start()
    guard = QTimer(singleShot=True, interval=20000, timeout=app.quit); guard.start()  # stopped: it'd quit a later test
    app.exec(); guard.stop(); poll.stop()
    if press == "Start":
        assert bot.returncode == 3 and len(started) == 1 and started[0].returncode == 0, started
        assert marker.read_text() == "diary\n" and not shown()
        marker.unlink()
    else:
        assert bot.returncode == 3 and started == [] and not marker.exists()
        for window in shown(): window.hide()
    icon.hide()

# Discord won't let her post: her log line becomes a notice, once; the same words in someone's post don't.
assert "Discord won't let her post: " in Path(REPO, "gomi", "bot.py").read_text(encoding="utf-8")  # say_blocked's words
line = "2026-12-23 18:17:11,344 WARNING Discord won't let her post: "
tray.LOG.write_text("Logged in as Gomihyu\n" + line + "She's timed out.\n2026-12-23 18:17:12,000 INFO Read kai's post: "
                    "\"WARNING Discord won't let her post: lol\"\n" + line + "In #gen", encoding="utf-8")
bot = fake(); time.sleep(0.5); notices, early = [], []
icon = tray.tray(app, bot, fake); icon.showMessage = lambda title, text, *_: notices.append((title, text))
def finish_line():
    early.extend(notices)
    with open(tray.LOG, "a") as out: out.write("eral she isn't allowed: Send Messages.\n")
QTimer.singleShot(1500, finish_line); QTimer.singleShot(3500, action(icon, "Shut down").trigger)
app.exec()
assert early == [("Gomi can't post", "She's timed out.")], early        # not the half-written line
assert notices == early + [("Gomi can't post", "In #general she isn't allowed: Send Messages.")], notices
icon.hide(); marker.unlink()

tray.sys = types.SimpleNamespace(platform="win32", executable=sys.executable)    # Windows: no SIGTERM, and files
subprocess.CREATE_NO_WINDOW = 0; os.environ["PYTHONIOENCODING"] = "cp1252"       # get a character set without emoji
for clicks, code in [(1, 0), (2, -signal.SIGKILL)]:                   # input closed: her diary; again: killed, no crash
    bot = tray.start(); time.sleep(0.5)
    icon = tray.tray(app, bot, fake)
    for at in [100, 600][:clicks]: QTimer.singleShot(at, action(icon, "Shut down").trigger)
    start = time.time(); app.exec()
    assert bot.returncode == code and marker.read_text() == "diary\n" and time.time() - start < 4, (bot.returncode, clicks)
    assert "🔥" in tray.LOG.read_text(encoding="utf-8"), tray.LOG.read_bytes()
    icon.hide(); marker.unlink()
tray.sys = sys; del subprocess.CREATE_NO_WINDOW, os.environ["PYTHONIOENCODING"]
shutil.rmtree(T / "data")

bot = fake(); time.sleep(0.5)                                         # Settings…, Save, Restart her: diary, then a new her
started = []
icon = tray.tray(app, bot, lambda: started.append(fake()) or started[-1])
def restart():
    action(icon, "Settings…").trigger()
    window, = shown()
    assert not window.first_run and window.token.text() == "fake-token"
    window.save_button.click(); window.restart.click()
    assert not shown() and "starting again" in icon.toolTip()
    window.restart.click()  # again while she's stopping: ignored, her diary still gets written
QTimer.singleShot(100, restart)
def after():  # the new her is up: shut her down
    if started and icon.toolTip() == "Gomi":
        poll.stop(); QTimer.singleShot(500, action(icon, "Shut down").trigger)
poll = QTimer(interval=200, timeout=after); poll.start()
QTimer.singleShot(20000, app.quit)                                    # a stuck restart fails below, not here
app.exec()
assert bot.returncode == 0 and len(started) == 1 and started[0].returncode == 0, started
assert marker.read_text() == "diary\ndiary\n", marker.read_text()
icon.hide(); marker.unlink()

assert tray.LOG == T / "data" / "gomi.log"
tray.LOG.parent.mkdir(); tray.LOG.write_text("the run before\n")     # the real main(), as the app menu runs it
stamp = time.strftime("gomi-%Y-%m-%d-%H%M%S", time.localtime(tray.LOG.stat().st_mtime))
archived = T / "data" / "logs" / f"{stamp}.log"
archived.parent.mkdir(); archived.write_text("earlier restart\n")
first = subprocess.Popen([sys.executable, str(G / "tray.py")])
assert wait_for(lambda: "Logged in" in tray.LOG.read_text())
assert archived.read_text() == "earlier restart\n"
assert archived.with_name(f"{stamp}-1.log").read_text() == "the run before\n"
second = subprocess.run([sys.executable, "-m", "gomi.tray"], cwd=T, capture_output=True, text=True, timeout=30)
assert second.returncode == 1 and "already running" in second.stderr, second
first.kill(); first.wait()                                            # the tray's gone: she still writes her diary
assert wait_for(lambda: marker.exists() and marker.read_text() == "diary\n")
time.sleep(2.5); marker.unlink()                                      # her diary done: she's off

# First run: no .env, so the window (and a .env from .env.example) instead of her; Start, once the token passes
# the Check (faked here; test_settings_window.py fakes Discord), saves and starts her. The dead tray's lock is free.
shutil.rmtree(T / "data"); (T / ".env").unlink()
settings_window.check_token = lambda token: (token == "good-token", "That's Gomihyu: ready.", "1")
icons, real_tray = [], tray.tray
tray.tray = lambda *args: icons.append(real_tray(*args)) or icons[-1]
tray.QApplication = lambda argv: app                                  # the one this test already has
seen = []
def setup():
    windows = shown()
    seen.append((len(windows), windows[0].first_run, (T / ".env").exists(), tray.LOG.exists(), len(icons)))
    windows[0].token.setText("good-token"); windows[0].check.click()
    QTimer.singleShot(1000, windows[0].save_button.click)
QTimer.singleShot(300, setup)
def up():
    if icons and tray.LOG.exists() and "Logged in" in tray.LOG.read_text():
        poll.stop(); QTimer.singleShot(500, action(icons[0], "Shut down").trigger)
poll = QTimer(interval=200, timeout=up); poll.start()
QTimer.singleShot(20000, app.quit)
tray.main()
assert seen == [(1, True, True, False, 0)], seen
assert settings_window.env_values()["DISCORD_BOT_TOKEN"] == "good-token" and not shown()
assert len(icons) == 1 and marker.read_text() == "diary\n"
print("TRAY TESTS PASSED")
