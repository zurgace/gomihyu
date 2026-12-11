import os as _os; REPO, TMP = _os.environ["GOMI_REPO"], _os.environ["GOMI_TMP"]  # set by tests/run_all.sh
import json, sys, threading, types
from http.server import BaseHTTPRequestHandler, HTTPServer
sys.path.insert(0, REPO)
from gomi import gpu

# The verdict: the biggest card decides; a "6 GB" card reads a little under 6 and fits.
assert gpu.verdict([("NVIDIA GeForce RTX 2070", 8.0)])[0] is True
assert gpu.verdict([("NVIDIA GeForce RTX 2060", 5.8)])[0] is True
fits, message = gpu.verdict([("Intel UHD Graphics", 0.1), ("NVIDIA GeForce GTX 1650", 4.0)])
assert fits is False and "GTX 1650 has 4.0 GB" in message and "processor" in message, message
fits, message = gpu.verdict([])
assert fits is None and "processor" in message, message

# Windows: every adapter in the display class key, any vendor; subkeys that aren't adapters are skipped.
ADAPTERS = {"0000": {"HardwareInformation.qwMemorySize": 8 * 2**30, "DriverDesc": "NVIDIA GeForce RTX 2070"},
            "0001": {"DriverDesc": "Microsoft Basic Display Adapter"},  # no memory size: skipped
            "Properties": {}}
class Key:
    def __init__(self, name): self.name = name
    def __enter__(self): return self
    def __exit__(self, *_): pass
def open_key(parent, name):
    if parent is Key and name.endswith("{4d36e968-e325-11ce-bfc1-08002be10318}"): return Key(None)
    if name not in ADAPTERS: raise OSError("access denied")
    return Key(name)
def enum_key(key, index):
    if index >= len(ADAPTERS): raise OSError("no more")
    return list(ADAPTERS)[index]
def query(key, value):
    if value not in ADAPTERS[key.name]: raise FileNotFoundError(value)
    return ADAPTERS[key.name][value], 0
sys.modules["winreg"] = types.SimpleNamespace(HKEY_LOCAL_MACHINE=Key, OpenKey=open_key, EnumKey=enum_key,
                                              QueryValueEx=query)
assert gpu.windows_cards() == [("NVIDIA GeForce RTX 2070", 8.0)], gpu.windows_cards()

# Once loaded: Ollama's own split, asked at her num_ctx.
PS = {"models": []}
asked = []
class Ollama(BaseHTTPRequestHandler):
    def log_message(self, *_): pass
    def reply(self, body):
        data = json.dumps(body).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers()
        self.wfile.write(data)
    def do_POST(self):
        asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.reply({"done": True})
    def do_GET(self): self.reply(PS)
server = HTTPServer(("127.0.0.1", 0), Ollama)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{server.server_port}/api/chat"

PS["models"] = [{"name": "gemma4:e4b", "model": "gemma4:e4b", "size": 3230536825, "size_vram": 3230536825}]
assert gpu.loaded_verdict(URL, "gemma4:e4b", 8192)[0] is True
assert asked[-1] == {"model": "gemma4:e4b", "prompt": "", "options": {"num_ctx": 8192}}, asked
PS["models"] = [{"name": "gemma4:e4b", "model": "gemma4:e4b", "size": 4000, "size_vram": 1800}]
fits, message = gpu.loaded_verdict(URL, "gemma4:e4b", 8192)
assert fits is False and "45%" in message, message
PS["models"] = []
assert gpu.loaded_verdict(URL, "gemma4:e4b", 8192)[0] is None
server.shutdown(); server.server_close()
assert gpu.loaded_verdict(URL, "gemma4:e4b", 8192)[0] is None  # Ollama not running

print("test_gpu: all passed")
