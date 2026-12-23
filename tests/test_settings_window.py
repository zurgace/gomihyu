import os as _os; REPO, TMP = _os.environ["GOMI_REPO"], _os.environ["GOMI_TMP"]  # set by tests/run_all.sh
# settings_window.py (her setup window) on a copy of the repo, Discord and Ollama faked: the token Check, Ollama's
# status and how she loads, the .env round trip (comments, extra keys, token kept), the blocked words and
# censor.py reading data/slurs.txt, the AI-Melee line.
import json, os, re, shutil, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from dotenv import dotenv_values
os.environ["QT_QPA_PLATFORM"] = "offscreen"
T = Path(TMP); G = T / "gomi"; G.mkdir()
for name in ["__init__.py", "settings_window.py", "gpu.py", "melee.py", "censor.py", "slurs.txt", "icon.png"]:
    shutil.copy(f"{REPO}/gomi/{name}", G)

APP = {"id": "1234", "name": "My app", "flags": 1 << 19, "bot": {"username": "Gomihyu"}}
TAGS = {"models": [{"name": "gemma4:e4b"}]}
PS = {"models": [{"name": "gemma4:e4b", "model": "gemma4:e4b", "size": 4000, "size_vram": 4000}]}
asked = []
class Fake(BaseHTTPRequestHandler):  # Discord and Ollama
    def log_message(self, *_): pass
    def reply(self, body, status=200):
        data = json.dumps(body).encode()
        self.send_response(status); self.send_header("Content-Length", str(len(data))); self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        asked.append((self.path, self.headers["Authorization"]))
        if self.path == "/api/v10/applications/@me":
            if self.headers["Authorization"] != "Bot good-token": return self.reply({"message": "401: Unauthorized"}, 401)
            return self.reply(APP)
        self.reply(TAGS if self.path == "/api/tags" else PS)
    def do_POST(self):
        asked.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        self.reply({"done": True})
server = HTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{server.server_port}"
example = Path(REPO, ".env.example").read_text()
assert "OLLAMA_URL=http://localhost:11434/api/chat\n" in example  # never the real Ollama from here
(T / ".env.example").write_text(example.replace("http://localhost:11434", URL))

sys.path.insert(0, TMP)
from gomi import gpu, settings_window as sw
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel
gpu.cards = lambda: [("Fake GeForce", 4.0)]
sw.DISCORD_APP = URL + "/api/v10/applications/@me"
opened = []
sw.open_externally = opened.append
app = QApplication([])
def wait_for(cond, secs=10):
    end = time.time() + secs
    while not cond() and time.time() < end: app.processEvents(); time.sleep(0.02)
    return cond()
def labels(window): return [label.text() for label in window.findChildren(QLabel)]

# The token Check: her name, the intent (either flag), a bad token, Discord unreachable. The token goes to Discord.
assert sw.check_token("good-token") == (True, "That's Gomihyu: ready.", "1234")
assert asked[-1] == ("/api/v10/applications/@me", "Bot good-token")
APP["flags"] = 1 << 18
assert sw.check_token("good-token")[0] is True
APP["flags"] = 1 << 7
ready, message, app_id = sw.check_token("good-token")
assert not ready and "Message Content Intent is off" in message and "Bot tab" in message and app_id == "1234", message
ready, message, app_id = sw.check_token("bad-token")
assert not ready and "Reset Token" in message and app_id is None, message
sw.DISCORD_APP = "http://127.0.0.1:9/api/v10/applications/@me"
assert sw.check_token("good-token")[1] == "Couldn't reach Discord: check the internet connection."
sw.DISCORD_APP = URL + "/api/v10/applications/@me"

# Ollama: answering with her model (an untagged name is :latest), without it, not answering.
ollama = lambda url, model: sw.ollama_status(url + "/api/chat", model, "gemma4:e4b")
assert ollama(URL, "gemma4:e4b") == (True, "Ollama is running and has her model (gemma4:e4b).")
TAGS["models"].append({"name": "gomi-bolt:latest"})
assert ollama(URL, "gomi-bolt")[0] is True
assert ollama(URL, "llama9") == (False, "Ollama doesn't have llama9. Gomi is made for gemma4:e4b: put that in "
                                        "OLLAMA_MODEL under Advanced settings.")
assert ollama("http://127.0.0.1:9", "gemma4:e4b") == (False, "Ollama isn't running: open Ollama.")

# Numbers are checked the way bot.py reads them at start: stricter would refuse a good value, looser save one that
# stops her.
kinds = {key: kind.__name__ for key, default, _ in sw.example() if (kind := sw.number_type(key, default))}
bot_source = Path(REPO, "gomi", "bot.py").read_text()
reads = {key: kind for kind, key in re.findall(r'\b(int|float)\(os\.environ\.get\("(\w+)"', bot_source)}
assert kinds == reads | {"MELD_RUNS": "int", "WEEKLY_MIN_NEW": "int"}, kinds  # these two: finetuning/weekly.py

# First run: no .env, so it's made from .env.example; she starts once a token passes the Check.
env = T / ".env"
assert not sw.token_ok()
env.write_text("DISCORD_BOT_TOKEN=your-bot-token-here\n"); assert not sw.token_ok()
env.write_text("OLLAMA_MODEL=x\n"); assert not sw.token_ok()
env.unlink()
first = sw.SettingsWindow(first_run=True); first.show()
went = []; first.go.connect(lambda: went.append("start"))
assert env.read_text() == (T / ".env.example").read_text()
assert first.save_button.text() == "Start Gomi" and not first.save_button.isEnabled() and first.token.text() == ""
assert wait_for(lambda: "Fake GeForce has 4.0 GB" in first.card.text()) and "processor" in first.card.text()
assert wait_for(lambda: first.loaded.text() == "She's loaded entirely on the graphics card."), first.loaded.text()
assert first.ollama.text() == "Ollama is running and has her model (gemma4:e4b)." and first.recheck.isHidden()
assert ("/api/generate", {"model": "gemma4:e4b", "prompt": "", "options": {"num_ctx": 8192}}) in asked
[b for b in first.findChildren(type(first.check)) if b.text() == "Open the Discord Developer Portal"][0].click()
assert opened == [sw.PORTAL]
first.check.click()
assert first.checked.text() == "Paste her token first." and not first.save_button.isEnabled()
first.token.setText("bad-token"); first.check.click()
assert wait_for(lambda: "Reset Token" in first.checked.text()) and not first.save_button.isEnabled()
first.token.setText("good-token"); first.check.click()                # intent off: can't start her yet
assert wait_for(lambda: "Message Content Intent is off" in first.checked.text()) and not first.save_button.isEnabled()
assert first.invite.isVisible()
APP["flags"] = 1 << 19; first.check.click()
assert wait_for(lambda: first.checked.text() == "That's Gomihyu: ready.") and first.save_button.isEnabled()
first.invite.click()
assert opened[-1] == "https://discord.com/oauth2/authorize?client_id=1234&scope=bot&permissions=68672"
QTest.keyClicks(first.token, "x")                                    # a changed token is checked again
assert not first.save_button.isEnabled() and not first.invite.isVisible()
first.token.setText("good-token"); first.check.click()
assert wait_for(lambda: first.save_button.isEnabled())
assert not any("AI-Melee is installed" in text for text in labels(first))
first.fields["OLLAMA_NUM_CTX"].setText("8k"); first.save_button.click()  # she'd crash at start: refused, field shown
assert first.status.text() == "Not saved: OLLAMA_NUM_CTX needs a whole number, not “8k”.", first.status.text()
assert went == [] and first.isVisible() and not sw.token_ok()
assert wait_for(lambda: not first.fields["OLLAMA_NUM_CTX"].visibleRegion().isEmpty())
first.fields["OLLAMA_NUM_CTX"].setText("8192")
first.save_button.click()
assert went == ["start"] and not first.isVisible() and sw.token_ok()
assert dotenv_values(env)["DISCORD_BOT_TOKEN"] == "good-token" and env.read_text().startswith("DISCORD_BOT_TOKEN=good-token\n")
assert not (T / "data" / "slurs.txt").exists()                       # unedited: the shipped list, updates reach her

# Settings: every .env.example key under Advanced (the token stays in Discord), its comment as help; Save
# rewrites .env in .env.example's order with its comments, keeps the user's own keys and the token; values
# python-dotenv would misread are quoted.
env.write_text("# my note\nOLLAMA_MODEL=gomi-bolt\nDISCORD_BOT_TOKEN=good-token\nMY_OWN=kept it\nOLLAMA_THINK=true\n")
window = sw.SettingsWindow(); window.show()
restarted = []; window.go.connect(lambda: restarted.append(1))
keys = [line.partition("=")[0] for line in example.splitlines() if "=" in line and not line.startswith("#")]
assert list(window.fields) == [key for key in keys if key not in ("DISCORD_BOT_TOKEN", "CHIME_STYLE")]
assert window.style.currentData() == "regular"                        # not in .env: the default
assert window.token.text() == "good-token" and window.token.echoMode() == window.token.EchoMode.Password
assert window.fields["OLLAMA_MODEL"].text() == "gomi-bolt" and window.fields["OLLAMA_THINK"].text() == "true"
assert window.fields["CHIME_IN_THRESHOLD"].text() == "6"                # not in .env: the default
assert any("a bot talking to her (Doumi)" in text for text in labels(window))
assert window.save_button.isEnabled() and window.restart.isHidden()
unsaved = env.read_text()
for key, bad in [("HISTORY_LENGTH", "1.5"), ("MELD_ANCHOR", "0,3"), ("MELEE_CHANNEL_ID", "#melee")]:
    was = window.fields[key].text(); window.fields[key].setText(bad); window.save_button.click()
    assert window.status.text().startswith(f"Not saved: {key} needs a "), window.status.text()
    assert env.read_text() == unsaved and window.restart.isHidden()
    window.fields[key].setText(was)
window.fields["MUTE_MINUTES"].setText("1.5")                           # minutes and hours can have a fraction
odd = "it's \"fun\" #1 \\ $5 "
window.fields["AVATAR_DESCRIPTION"].setText(odd)
window.fields["BOT_REPLIES"].setText("3")
window.style.setCurrentIndex(window.style.findData("shy"))
window.fields["HISTORY_LENGTH"].setText(" ")                          # emptied: its default, not HISTORY_LENGTH=
window.token.setText("")                                             # blank: the saved token stays
window.words.setPlainText(window.words.toPlainText() + "zorp\n")
window.save_button.click()
saved = dotenv_values(env)
assert saved["DISCORD_BOT_TOKEN"] == "good-token" and saved["MY_OWN"] == "kept it" and saved["BOT_REPLIES"] == "3"
assert saved["CHIME_STYLE"] == "shy"
assert saved["HISTORY_LENGTH"] == "12" and saved["MUTE_MINUTES"] == "1.5"
assert saved["AVATAR_DESCRIPTION"] == odd.strip() and saved["OLLAMA_MODEL"] == "gomi-bolt", saved
assert list(saved) == keys + ["MY_OWN"], list(saved)
text = env.read_text()
assert [l for l in text.splitlines() if l.startswith("#")] == [l for l in example.splitlines() if l.startswith("#")]
assert "# my note" not in text and text.endswith("MY_OWN='kept it'\n")
assert (T / "data" / "slurs.txt").read_text().endswith("zorp\n")
assert window.restart.isVisible() and "Saved" in window.status.text() and restarted == []
window.restart.click()
assert restarted == [1] and not window.isVisible()
again = sw.SettingsWindow()                                          # reopened: the edited list
assert again.words.toPlainText().endswith("zorp\n") and again.fields["BOT_REPLIES"].text() == "3" and again.style.currentData() == "shy"
again.save_button.click(); assert dotenv_values(env) == saved          # saving changes nothing more

# censor.py: data/slurs.txt over the shipped list; an empty list blocks nothing.
def blocked(text):  # censor.py reads its words once, so a fresh Python each time
    run = subprocess.run([sys.executable, "-c", f"from gomi.censor import has_slur; print(has_slur({text!r}))"],
                         cwd=T, capture_output=True, text=True, timeout=30)
    assert run.returncode == 0, run.stderr
    return run.stdout.strip() == "True"
assert blocked("zorps") and blocked("ok bitch")
(T / "data" / "slurs.txt").write_text("zorp\n")
assert blocked("ZORP") and not blocked("ok bitch")
(T / "data" / "slurs.txt").write_text("# none\n\n")
assert not blocked("zorp") and not blocked("ok bitch")
(T / "data" / "slurs.txt").unlink()
assert blocked("ok bitch") and not blocked("zorp")

# The AI-Melee line: AI-Melee installed (or her Melee outbox has lines) and no channel picked yet.
share = Path(os.environ["XDG_DATA_HOME"]); env_now = sw.env_values()
assert not sw.melee_hint(env_now)
(share / "ai-melee").mkdir(parents=True)
assert sw.melee_hint(env_now)
line = "AI-Melee is installed: say “gomi post melee here” in the channel where her Melee posts should go."
assert line in labels(sw.SettingsWindow())
assert not sw.melee_hint({**env_now, "MELEE_CHANNEL_ID": "42"}) and sw.melee_hint({**env_now, "MELEE_CHANNEL_ID": " "})
(T / "data" / "melee_channel.json").write_text('{"channel_id": 7}')
assert not sw.melee_hint(env_now) and line not in labels(sw.SettingsWindow())
(T / "data" / "melee_channel.json").unlink(); (share / "ai-melee").rmdir()
outbox = share / "gomihyu" / "melee-outbox"; outbox.mkdir(parents=True)
assert not sw.melee_hint(env_now)
(outbox / "match.json").write_text("{}")
assert sw.melee_hint(env_now) and not sw.melee_hint({**env_now, "MELEE_OUTBOX": str(T / "elsewhere")})

# Ollama off, or without her model: a red line with the fix and Check again; no load.
env.write_text(env.read_text().replace("OLLAMA_MODEL=gomi-bolt", "OLLAMA_MODEL=gemma4:e4b"))
TAGS["models"] = []
missing = sw.SettingsWindow(); missing.show()
assert wait_for(lambda: missing.ollama.text() == "Her model isn't downloaded: run the installer again.")
assert missing.recheck.isVisible() and missing.loaded.isHidden() and "c62828" in missing.ollama.styleSheet()
TAGS["models"] = [{"name": "gemma4:e4b"}]
missing.recheck.click()
assert wait_for(lambda: missing.loaded.text() == "She's loaded entirely on the graphics card.")
assert missing.recheck.isHidden()
# another model: steered back to hers; put back and saved, Check again asks about that one
env.write_text(env.read_text().replace("OLLAMA_MODEL=gemma4:e4b", "OLLAMA_MODEL=llama9"))
custom = sw.SettingsWindow(); custom.show()
assert wait_for(lambda: "doesn't have llama9" in custom.ollama.text()), custom.ollama.text()
custom.fields["OLLAMA_MODEL"].setText("gemma4:e4b"); custom.save_button.click(); custom.recheck.click()
assert wait_for(lambda: custom.ollama.text() == "Ollama is running and has her model (gemma4:e4b)."), custom.ollama.text()
print("SETTINGS WINDOW TESTS PASSED")
