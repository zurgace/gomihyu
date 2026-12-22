import os as _os; REPO, TMP = _os.environ["GOMI_REPO"], _os.environ["GOMI_TMP"]  # set by tests/run_all.sh
"""finetuning/weekly.py end to end, in a copy of the repo, with a fake Kaggle CLI, a fake ollama command and a
fake Ollama server."""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(REPO)
sys.path.insert(0, str(REPO))
from gomi.chatlog import ChatLog  # noqa: E402

work = Path(tempfile.mkdtemp())
repo, fake, bin_dir = work / "repo", work / "fake", work / "bin"
shutil.copytree(REPO, repo, ignore=shutil.ignore_patterns(".git", "venv", "chatlogs", "runs", "*.jsonl.tmp", ".env"))
fake.mkdir()
bin_dir.mkdir()

KAGGLE = r'''#!/usr/bin/env python3
import json, os, re, shutil, sys
from pathlib import Path
D = Path(os.environ["FAKE_DIR"]); S = D / "kaggle.json"
st = json.loads(S.read_text()) if S.exists() else {"datasets": {}, "log": [], "status": [], "pushed": None}
a = sys.argv[1:]
st["log"].append(a)
if any(k.startswith("KAGGLE_") and not v for k, v in os.environ.items()): print("blank KAGGLE_ setting", file=sys.stderr); sys.exit(1)
def save(): S.write_text(json.dumps(st))
def die(msg): save(); print(msg, file=sys.stderr); sys.exit(1)
if a[:2] == ["config", "view"]: save(); print("- username: None"); sys.exit(0)
if a[:2] == ["datasets", "status"]:
    if a[2] not in st["datasets"]: die("404 Client Error: Not Found")
    save(); print("ready"); sys.exit(0)
if a[:2] == ["datasets", "metadata"]:
    meta_file = Path(a[a.index("-p") + 1]) / "dataset-metadata.json"
    meta_file.write_text(json.dumps({"info": {"isPrivate": not bool(os.environ.get("FAKE_PUBLIC"))}}))
    save(); sys.exit(0)
if a[:2] in (["datasets", "create"], ["datasets", "version"]):
    folder = Path(a[a.index("-p") + 1]); meta = json.loads((folder / "dataset-metadata.json").read_text())
    if a[1] == "version" and meta["id"] not in st["datasets"]: die("404 not found")
    if a[1] == "create" and meta["id"] in st["datasets"]: die("409 already exists")
    dest = D / "kaggle_data" / meta["id"].replace("/", "__"); shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(folder, dest); st["datasets"][meta["id"]] = str(dest); save(); print("Upload successful"); sys.exit(0)
if a[:2] == ["datasets", "delete"]:
    st["datasets"].pop(a[2], None); save(); print("deleted"); sys.exit(0)
if a[:2] == ["kernels", "push"]:
    folder = Path(a[a.index("-p") + 1]); meta = json.loads((folder / "kernel-metadata.json").read_text())
    script = (folder / meta["code_file"]).read_text()
    run = int(re.search(r"^RUN = (\d+)$", script, re.M).group(1))
    src = meta["dataset_sources"][0]
    if src not in st["datasets"]: die(f"no dataset {src}")
    data = Path(st["datasets"][src])
    config = json.loads((data / "run.json").read_text())
    assert f'BUILD_ID = "{config["build_id"]}"' in script
    st["pushed"] = {"run": run, "data_run": config["run"], "build_id": config["build_id"], "meta": meta,
                    "accelerator": a[a.index("--accelerator") + 1], "rows": len((data / "train.jsonl").read_text().splitlines())}
    st["status"] = ["queued", "running", os.environ.get("FAKE_KAGGLE_END", "complete")]
    save(); print("Kernel version 1 successfully pushed."); sys.exit(0)
if a[:2] == ["kernels", "status"]:
    if os.environ.get("FAKE_KAGGLE_FLAKY") and not st.get("flaked"):
        st["flaked"] = True; die("ConnectionError: Max retries exceeded")
    s = st["status"].pop(0) if len(st["status"]) > 1 else (st["status"][0] if st["status"] else "complete")
    save(); print(f'{a[2]} has status "KernelWorkerStatus.{s.upper()}"'); sys.exit(0)
if a[:2] == ["kernels", "output"]:
    out = Path(a[a.index("-p") + 1]); out.mkdir(parents=True, exist_ok=True)
    p = st["pushed"]; run = p["run"] - int(os.environ.get("FAKE_KAGGLE_STALE", "0"))
    result = {"run": run, "build_id": "older" if os.environ.get("FAKE_OLD_BUILD") else p["build_id"],
              "examples": p["rows"], "loss": 1.5, "minutes": 40, "gpu": "Tesla T4"}
    if os.environ.get("FAKE_KAGGLE_END") == "error":
        result["error"] = "pip install unsloth failed"
    else:
        result["gguf"] = f"gomi-w{run}.Q4_K_M.gguf"; (out / result["gguf"]).write_bytes(b"GGUF" * 10)
        result["gguf_bytes"] = 41 if os.environ.get("FAKE_TRUNCATED") else 40
        if os.environ.get("FAKE_BAD_PATH"): result["gguf"] = "../Modelfile"
    if not os.environ.get("FAKE_KAGGLE_NO_RESULT"): (out / "result.json").write_text(json.dumps(result))
    (out / "gomi-meld.log").write_text("[log]")
    save(); sys.exit(0)
die(f"fake kaggle: unknown {a}")
'''
OLLAMA = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
f = Path(os.environ["FAKE_DIR"]) / "ollama_models.json"
models = json.loads(f.read_text()) if f.exists() else {}
a = sys.argv[1:]
if a[0] == "create":
    mf = Path(a[a.index("-f") + 1]).read_text()
    source = mf.splitlines()[0].removeprefix("FROM ")
    if not Path(source).is_file(): print(f"no such file {source}", file=sys.stderr); sys.exit(1)
    models[a[1]] = mf; f.write_text(json.dumps(models)); print("success"); sys.exit(0)
sys.exit(1)
'''
for name, text in (("kaggle", KAGGLE), ("ollama", OLLAMA)):
    (bin_dir / name).write_text(text)
    (bin_dir / name).chmod(0o755)

STOCK_MODELFILE = '''# Modelfile generated by "ollama show"
# To build a new Modelfile based on this one, replace the FROM line with:
# FROM gemma4:e4b

FROM /root/.ollama/models/blobs/sha256-abc
TEMPLATE """{{ .System }}
FROM here is part of the template
# so is this
{{ .Prompt }}"""
PARAMETER stop "<turn|>"
PARAMETER temperature 1
LICENSE """Gemma terms"""
'''
server = {"requests": [], "fit": True, "sees": set(), "loaded": [], "ambiguous": False, "empty": False}


def colour(image_b64: str) -> str:
    png = base64.b64decode(image_b64)
    data, i = b"", 8
    while i < len(png):
        length = int.from_bytes(png[i:i + 4], "big")
        if png[i + 4:i + 8] == b"IDAT":
            data += png[i + 8:i + 8 + length]
        i += 12 + length
    r, g, b = zlib.decompress(data)[1:4]
    return "red" if r > 200 and g < 100 else "blue" if b > 200 else "green" if g > 150 and r < 100 else "yellow"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def known(self, model):
        created = json.loads((fake / "ollama_models.json").read_text()) if (fake / "ollama_models.json").exists() else {}
        return model.split(":latest")[0] in created or model == "gemma4:e4b"

    def do_GET(self):
        if self.path == "/api/ps":
            size = 3_200_000_000
            return self.reply(200, {"models": [{"name": m if ":" in m else m + ":latest", "size": size,
                                                "size_vram": size if server["fit"] else size // 2}
                                               for m in server["loaded"][-2:]]})
        self.reply(404, {"error": "no"})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/show":
            if body["model"] != "gemma4:e4b":
                return self.reply(404, {"error": f"model '{body['model']}' not found"})
            return self.reply(200, {"modelfile": STOCK_MODELFILE})
        model = body["model"]
        if not self.known(model):
            return self.reply(404, {"error": f"model '{model}' not found"})
        server["requests"].append(body)
        server["loaded"] = [m for m in server["loaded"] if m != model] + [model]
        assert body["options"]["num_ctx"] == 8192 and body["think"] is False
        images = [img for m in body["messages"] for img in m.get("images", [])]
        if images:
            if model.startswith("gomi-w") and model not in server["sees"]:
                return self.reply(400, {"error": "model does not support images"})
            answer = "red or blue" if server["ambiguous"] else colour(images[0]).capitalize()
            return self.reply(200, {"message": {"content": answer}})
        props = (body.get("format") or {}).get("properties", {})
        if "interest" in props:
            content = json.dumps({"read": "kaz0 venting about the patch", "interest": 4, "react": 2,
                                  "emoji": props["emoji"]["enum"][0]})
        elif "recap" in props:
            content = json.dumps({"recap": "norimaki got a bakery job and sleepyfox started guitar.",
                                  "notes": [{"who": "norimaki", "note": "norimaki starts a bakery job",
                                             "quote": "new job at the bakery"}]})
        else:
            content = "" if server["empty"] else f"<think>hmm</think>[{model}] says hi to {body['messages'][-1]['content'][-12:]!r}"
        self.reply(200, {"message": {"content": content}})


httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
PORT = httpd.server_address[1]

ENV_TEXT = (f"# my settings\nDISCORD_BOT_TOKEN=abc\nOLLAMA_URL=http://127.0.0.1:{PORT}/api/chat\nOLLAMA_MODEL=gemma4:e4b\n"
            "FEW_SHOT_EXAMPLES=8\nVISION_MODEL=\nCHAT_LOG_DIR=logs_here\nEARNED_FILE=earned_here.jsonl\n"
            "DIARY_FILE=diary_here.json\nWEEKLY_KAGGLE_USER=tester\nKAGGLE_KEY=\nOTHER=keep me\n")
(repo / ".env").write_text(ENV_TEXT)
cl = ChatLog(repo / "logs_here")
t0 = time.time() - 86400
for n in range(600):
    cl.add(10 + n % 3, "#c", n, 6 if n % 2 else 5, "kaz0" if n % 2 else "vexwave", f"server message number {n} here",
           when=t0 + n)
(repo / "earned_here.jsonl").write_text("".join(json.dumps({"id": n, "history": [["kaz0", "hi"]],
                                                            "history_meta": [{"id": 1, "text": "hi", "addressed": False, "bot": False}],
                                                            "answered_requests": [],
                                                            "reply": f"landed {n} yes", "real": True}) + "\n"
                                                for n in range(10)))


def weekly(*args, **env_extra):
    env = {k: v for k, v in os.environ.items() if k not in ("CHAT_LOG_DIR", "EARNED_FILE", "DIARY_FILE", "MELD_ANCHOR")}
    env.update(PATH=f"{bin_dir}:{env['PATH']}", FAKE_DIR=str(fake))
    env.update(env_extra)
    # weekly.kaggle prefers the CLI beside sys.executable over PATH. Point that lookup at our fake
    # directory, even when the developer's actual venv has Kaggle installed.
    runner = "import runpy, sys; sys.executable = sys.argv.pop(1); sys.argv.pop(0); runpy.run_path(sys.argv[0], run_name='__main__')"
    fake_python = (work / "no_cli" if "PATH" in env_extra else bin_dir) / "python"
    out = subprocess.run([sys.executable, "-c", runner, str(fake_python),
                          str(repo / "finetuning" / "weekly.py"), *args], capture_output=True,
                         text=True, env=env, cwd=work, timeout=120)
    return out.returncode, out.stdout + out.stderr


def state():
    return json.loads((repo / "finetuning" / "runs" / "runs.json").read_text())


def kaggle_state():
    return json.loads((fake / "kaggle.json").read_text())


def env_now():
    return (repo / ".env").read_text()


FAST = ["--poll", "0.02"]

# --- nothing yet
code, out = weekly("status")
assert code == 0 and "No runs yet" in out and "Next: run 1, 70% Satania" in out and "wants 50" in out, out
assert "OLLAMA_MODEL=gemma4:e4b" in out and "TASK_MODEL=(unset)" in out, out

# --- too little new: skipped
code, out = weekly("build", "--min-new", "100000")
assert code == 0 and "Skipping this week" in out and not (repo / "finetuning" / "runs" / "runs.json").exists(), out

# --- run 1, step by step
code, out = weekly("build")
assert code == 0 and "Built run 1" in out and "persona (aimed for 70%)" in out, out
upload = repo / "finetuning" / "runs" / "w1" / "upload"
rows = [json.loads(l) for l in (upload / "train.jsonl").read_text().splitlines()]
assert len(rows) == 384 + 165 and all(r["messages"][-1]["role"] == "assistant" for r in rows)
config = json.loads((upload / "run.json").read_text())
assert len(config.pop("build_id")) == 32
assert config == {"run": 1, "base": "unsloth/gemma-4-E4B-it", "epochs": 1,
                                                          "rank": 16, "lr": 2e-4, "max_len": 2048, "quant": "Q4_K_M"}
assert state()["runs"][0]["stage"] == "built" and state()["runs"][0]["landed"] == 10

code, out = weekly("switch")
assert code == 1 and "No run has got as far as 'checked'" in out, out
code, out = weekly("switch", "--force", "--run", "1")
assert code == 1 and "isn't installed" in out and "Traceback" not in out and env_now() == ENV_TEXT, out

code, out = weekly("upload", *FAST)
assert code == 0 and "tester/gomi-meld-w1" in out and "kaggle.com/code/tester/gomi-meld" in out, out
k = kaggle_state()
assert ["datasets", "create", "-p", str(upload)] in k["log"] and "tester/gomi-meld-w1" in k["datasets"]
p = k["pushed"]
assert p["run"] == 1 and p["data_run"] == 1 and p["accelerator"] == "NvidiaTeslaT4" and p["rows"] == 384 + 165
assert p["meta"]["is_private"] and p["meta"]["enable_gpu"] and p["meta"]["enable_internet"]
assert p["meta"]["dataset_sources"] == ["tester/gomi-meld-w1"] and p["meta"]["id"] == "tester/gomi-meld"
assert state()["runs"][0]["stage"] == "training"

code, out = weekly("fetch", *FAST, FAKE_KAGGLE_FLAKY="1")
assert "Kaggle: unknown (ConnectionError" in out, out
assert code == 0 and "Kaggle: running" in out and "Kaggle: complete" in out and "Deleted tester/gomi-meld-w1" in out, out
assert kaggle_state()["datasets"] == {}                                         # the chat isn't left on Kaggle
out_dir = repo / "finetuning" / "runs" / "w1" / "out"
assert (out_dir / "gomi-w1.Q4_K_M.gguf").exists() and state()["runs"][0]["stage"] == "fetched"

code, out = weekly("install")
assert code == 0 and "gomi-w1 answers:" in out and "[gomi-w1] says hi" in out and "Deleted the downloaded" in out, out
mf = json.loads((fake / "ollama_models.json").read_text())["gomi-w1"]
lines = mf.splitlines()
assert lines[0] == f"FROM {out_dir / 'gomi-w1.Q4_K_M.gguf'}" and "blobs" not in mf and "generated" not in mf, mf
assert "FROM here is part of the template" in mf and "# so is this" in mf and 'PARAMETER stop "<turn|>"' in mf, mf
assert 'LICENSE """Gemma terms"""' in mf
assert not (out_dir / "gomi-w1.Q4_K_M.gguf").exists() and state()["runs"][0]["model"] == "gomi-w1"

code, out = weekly("switch")
assert code == 1 and "hasn't been checked" in out.replace("No run has got as far as 'checked' yet", "hasn't been checked"), out

server["requests"].clear()
code, out = weekly("check")
assert code == 0, out
assert "gomi-w1 next to gemma4:e4b" in out and out.count("## ") == 12, out
assert "Reading the room, gomi-w1: ok: 'kaz0 venting about the patch', interest 4" in out, out
assert "Diary, gomi-w1: ok:" in out and "1 note(s) that check out" in out, out
assert "gomi-w1 sees pictures: no" in out and "on the GPU together: yes" in out, out
assert "- **gomi-w1:** [gomi-w1] says hi" in out and "<think>" not in out, out
assert "OLLAMA_MODEL=gomi-w1, FEW_SHOT_EXAMPLES=0, VISION_MODEL=gemma4:e4b, TASK_MODEL=gemma4:e4b" in out, out
replies = [r for r in server["requests"] if not r.get("format") and r["messages"][0]["role"] == "system"]
stock = [r for r in replies if r["model"] == "gemma4:e4b"]
mine = [r for r in replies if r["model"] == "gomi-w1"]
assert len(stock) == 12 and len(mine) >= 12
assert all("Some real chats" in r["messages"][0]["content"] for r in stock)     # the stock model gets her landed replies
assert not any("made-up" in r["messages"][0]["content"] for r in stock)        # and no seed, like the bot (SEED_EXAMPLES)
assert not any("Some real chats" in r["messages"][0]["content"] for r in mine)  # hers gets none, as it'll run
assert all(r["options"]["num_predict"] == 200 for r in stock + mine[:12])
check = state()["runs"][0]["check"]
assert check == {"against": "gemma4:e4b", "sees": False, "tasks_ok": True, "both_fit": True}, check
assert (repo / "finetuning" / "runs" / "w1" / "check.md").read_text().startswith("# gomi-w1 next to gemma4:e4b")

code, out = weekly("switch")
assert code == 0 and "Her voice is gomi-w1 now" in out and "Restart the bot" in out, out
env = env_now()
for line in ("OLLAMA_MODEL=gomi-w1", "FEW_SHOT_EXAMPLES=0", "VISION_MODEL=gemma4:e4b", "TASK_MODEL=gemma4:e4b",
             "# my settings", "OTHER=keep me", "DISCORD_BOT_TOKEN=abc"):
    assert line in env.splitlines(), (line, env)
code, out = weekly("status")
assert "1  built" in out and "checked" in out and "gomi-w1" in out and "sees no, tasks ok" in out, out
assert "Next: run 2, 66% Satania; 0 new examples" in out, out

code, out = weekly("rollback")
assert code == 0 and "Back to: OLLAMA_MODEL=gemma4:e4b, FEW_SHOT_EXAMPLES=8, VISION_MODEL=, TASK_MODEL=(unset)" in out, out
assert env_now() == ENV_TEXT, env_now()                                          # exactly as it was
code, out = weekly("rollback")
assert code == 1 and "No switch to roll back" in out

# --- old totals predate provenance filtering: don't claim a negative count or silently build
state_path = repo / "finetuning" / "runs" / "runs.json"
current_state = state_path.read_bytes()
legacy = state()
legacy["runs"][0].pop("count_policy", None)
legacy["runs"][0].update(landed=1000, voice=10000)
state_path.write_text(json.dumps(legacy))
legacy_state = state_path.read_bytes()
code, out = weekly("status")
assert code == 0 and "new example count unknown" in out and "provenance" in out and "--force" in out, out
code, out = weekly("build", "--min-new", "0")
assert code == 0 and "new example count unknown" in out and "Review" in out and "--force" in out, out
assert state_path.read_bytes() == legacy_state and "Built run" not in out
code, out = weekly("build", "--force")
assert code == 0 and "Built run 2" in out and "new example count unknown" in out, out
migrated = state()
assert migrated["runs"][-1]["count_policy"] == 1
assert migrated["runs"][-1]["landed"] == 10
migrated["runs"][-1].update(stage="installed", model="gomi-w2")
state_path.write_text(json.dumps(migrated))
code, out = weekly("status")
assert code == 0 and "Next: run 3" in out and "0 new examples" in out, out
code, out = weekly("build")
assert code == 0 and "Only 0 new examples" in out and len(state()["runs"]) == 2, out
state_path.write_bytes(current_state)

# --- a week with nothing new: skipped; then new chat comes in
code, out = weekly("build")
assert "Only 0 new examples from the server since run 1" in out and len(state()["runs"]) == 1, out
for n in range(600, 700):
    cl.add(10, "#c", n, 6 if n % 2 else 5, "kaz0" if n % 2 else "vexwave", f"server message number {n} here",
           when=t0 + 600 + n)
code, out = weekly("build")
assert "Built run 2 (99 new from the server since run 1)" in out and "aimed for 66%" in out, out

# --- it fails on Kaggle: says so, keeps the run, uploads again as a new version
code, out = weekly("upload", *FAST, FAKE_KAGGLE_END="error")
code, out = weekly("fetch", *FAST, FAKE_KAGGLE_END="error")
assert code == 1 and "Run 2 failed on Kaggle: pip install unsloth failed" in out and "gomi-meld.log" in out, out
assert state()["runs"][1]["stage"] == "training" and state()["runs"][1]["error"]
code, out = weekly("status")
assert "ERROR: pip install unsloth failed" in out, out
# --- killed on Kaggle with no result.json: says so and where the log is, not "fetch again"
code, out = weekly("fetch", *FAST, FAKE_KAGGLE_END="error", FAKE_KAGGLE_NO_RESULT="1")
assert code == 1 and "Run 2 failed on Kaggle without saying why" in out and "gomi-meld.log" in out, out
assert state()["runs"][1]["stage"] == "training" and "result.json" in state()["runs"][1]["error"]
code, out = weekly("upload", *FAST, FAKE_PUBLIC="1")
assert code == 1 and "private" in out and ["datasets", "version"] not in [cmd[:2] for cmd in kaggle_state()["log"]], out
code, out = weekly("upload", *FAST)
assert code == 0 and "again" in out, out
assert ["datasets", "version", "-p", str(repo / "finetuning" / "runs" / "w2" / "upload"), "-m", "run 2", "-d"] \
    in kaggle_state()["log"]
assert "error" not in state()["runs"][1]
# --- Kaggle still has last run's output: waits for the right one
code, out = weekly("fetch", *FAST, FAKE_KAGGLE_STALE="1")
assert code == 0 and "isn't run 2's yet (it says run 1)" in out and state()["runs"][1]["stage"] == "training", out
code, out = weekly("fetch", *FAST, FAKE_OLD_BUILD="1")
assert "different build" in out and state()["runs"][1]["stage"] == "training", out
code, out = weekly("fetch", *FAST, FAKE_TRUNCATED="1")
assert code == 1 and "incomplete" in out and state()["runs"][1]["stage"] == "training", out
code, out = weekly("fetch", *FAST, FAKE_BAD_PATH="1")
assert code == 1 and "invalid model filename" in out and state()["runs"][1]["stage"] == "training", out
code, out = weekly("fetch", *FAST)
assert code == 0 and state()["runs"][1]["stage"] == "fetched", out
code, out = weekly("install", "--keep-gguf")
assert code == 0 and (repo / "finetuning" / "runs" / "w2" / "out" / "gomi-w2.Q4_K_M.gguf").exists(), out

# --- run 3 with `all`; this one sees, but the two don't fit together
for n in range(700, 800):
    cl.add(10, "#c", n, 6 if n % 2 else 5, "kaz0" if n % 2 else "vexwave", f"server message number {n} here",
           when=t0 + 600 + n)
code, out = weekly("check")  # run 2 first, so run 3 builds on an installed run
server["sees"].add("gomi-w3")
server["fit"] = False
code, out = weekly("all", *FAST)
assert code == 0 and "Built run 3" in out and "gomi-w3 answers" in out and "gomi-w3 next to gemma4:e4b" in out, out
assert "gomi-w3 sees pictures: yes" in out and "together: no" in out and "50% on the GPU" in out, out
assert state()["runs"][2]["stage"] == "checked" and "OLLAMA_MODEL=gomi-w3" not in env_now()   # all never switches
code, out = weekly("switch")
assert code == 0 and "don't fit on the GPU together" in out, out
env = env_now().splitlines()
assert "OLLAMA_MODEL=gomi-w3" in env and "VISION_MODEL=" in env and "TASK_MODEL=" in env, env
code, out = weekly("switch", "--run", "2", "--tasks", "stock")
assert code == 0 and "OLLAMA_MODEL=gomi-w2" in env_now() and "TASK_MODEL=gemma4:e4b" in env_now(), out
assert "VISION_MODEL=gemma4:e4b" in env_now()                                    # run 2 couldn't see
code, out = weekly("check")  # she runs on gomi-w2 (no examples); gomi-w3 is the newest
assert "gomi-w3 next to gomi-w2" in out, out
code, out = weekly("rollback")
assert "OLLAMA_MODEL=gomi-w3" in env_now()
code, out = weekly("rollback")
assert env_now() == ENV_TEXT, env_now()
server["ambiguous"] = server["empty"] = True
code, out = weekly("check")
assert code == 1 and "gomi-w3 sees pictures: no" in out and "comparison is incomplete" in out
assert "check" not in state()["runs"][-1] and state()["runs"][-1]["stage"] == "installed"
server["ambiguous"] = server["empty"] = False
assert weekly("check")[0] == 0

# --- a redo of run 3 while she runs on it: warned, same number
code, out = weekly("switch")
code, out = weekly("build", "--redo", "--force")
assert "She runs on gomi-w3 now" in out and "Built run 3" in out and len(state()["runs"]) == 3, out
assert state()["runs"][2]["stage"] == "built"

# --- no Kaggle CLI, no username
code, out = weekly("upload", PATH="/usr/bin:/bin")
assert code == 1 and ("pip install kaggle" in out), out
(repo / ".env").write_text(ENV_TEXT.replace("WEEKLY_KAGGLE_USER=tester\n", ""))
code, out = weekly("upload", *FAST)
assert code == 1 and "WEEKLY_KAGGLE_USER" in out, out

httpd.shutdown()
shutil.rmtree(work)
print("WEEKLY TESTS PASSED")
