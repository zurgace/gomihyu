import os as _os; REPO, TMP = _os.environ["GOMI_REPO"], _os.environ["GOMI_TMP"]  # set by tests/run_all.sh
# At start she leaves AI-Melee her settings (melee.write_handshake); on Windows the tray stops her by closing
# her stdin (GOMI_STOP_ON_EOF), and she writes her diary first, as on Ctrl+C.
import json, os, subprocess, sys
from pathlib import Path

CHILD = r'''
import asyncio, os, signal, sys
if os.environ.get("GOMI_STOP_ON_EOF"): del signal.SIGHUP  # standing in for Windows, which has none
sys.path.insert(0, sys.argv[1])
from gomi import bot
class Client:  # Discord, never reached: she just stays "connected" until stopped
    async def __aenter__(self): return self
    async def __aexit__(self, *_): pass
    async def start(self, token): print("connected", flush=True); await asyncio.Event().wait()
async def diary(why): print("diary:", why, flush=True)
bot.client, bot.write_diary = Client(), diary
asyncio.run(bot.main())
print("stopped", flush=True)
'''
share = Path(TMP) / "share"
env = dict(os.environ, DISCORD_BOT_TOKEN="fake", XDG_DATA_HOME=str(share), OLLAMA_URL="http://127.0.0.1:1/api/chat",
           OLLAMA_MODEL="gomi-w3", OLLAMA_NUM_CTX="8192", MELEE_OUTBOX=str(Path(TMP) / "outbox"),
           GOMI_STOP_ON_EOF="1")
def connected(child):
    """Her log lines until she's "connected"."""
    lines = []
    while (line := child.stdout.readline()) and line.strip() != "connected":
        lines.append(line)
    assert line, "".join(lines)
child = subprocess.Popen([sys.executable, "-c", CHILD, REPO], env=env, cwd=TMP, stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
connected(child)
handshake = json.loads((share / "gomihyu" / "gomi.json").read_text())
assert handshake == {"ollama_url": "http://127.0.0.1:1/api/chat", "model": "gomi-w3", "num_ctx": 8192,
                     "outbox": str(Path(TMP) / "outbox")}, handshake
out, _ = child.communicate(timeout=60)  # closes her stdin, as tray.py does on Windows
assert child.returncode == 0 and "diary: shutting down" in out and out.rstrip().endswith("stopped"), out

# Without GOMI_STOP_ON_EOF a closed stdin means nothing (a console run, or the tray on Linux, which uses SIGTERM).
env.pop("GOMI_STOP_ON_EOF")
child = subprocess.Popen([sys.executable, "-c", CHILD, REPO], env=env, cwd=TMP, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
connected(child)
try:
    child.wait(timeout=3)
    raise AssertionError("she stopped on a closed stdin without GOMI_STOP_ON_EOF")
except subprocess.TimeoutExpired:
    pass
child.terminate()  # SIGTERM: the Linux stop, diary first
out, _ = child.communicate(timeout=60)
assert "diary: shutting down" in out, out

print("test_start_stop: all passed")
