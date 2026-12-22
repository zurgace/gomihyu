import os as _os; REPO, TMP = _os.environ["GOMI_REPO"], _os.environ["GOMI_TMP"]  # set by tests/run_all.sh
# install.sh with every outside command faked (PATH has nothing else, so never the real Ollama): without an ollama
# command, as when it runs in Docker, her model comes through Ollama's web API, whose own reason is shown if it fails.
import os, re, shutil, subprocess, tarfile
from pathlib import Path
T = Path(TMP); BIN, ASKED, ARCHIVE = T / "bin", T / "asked.txt", T / "gomi.tar.gz"; BIN.mkdir()
sh, ps1 = (Path(REPO, name).read_text() for name in ("install.sh", "install.ps1"))
model = re.search(r"^OLLAMA_MODEL=(.+)$", Path(REPO, ".env.example").read_text(), re.M)[1]
assert f'MODEL="{model}"\n' in sh and f"$Model = '{model}'\n" in ps1    # they download the one she's set to, and made for

def fake(path, script): path.write_text("#!/bin/sh\n" + script); path.chmod(0o755)
for tool in "sh pgrep mktemp mkdir rm cp cat tar gzip find grep sleep chmod".split():
    (BIN / tool).symlink_to(shutil.which(tool, path=os.defpath))     # the system's own: a wrapper would need PATH itself
fake(BIN / "uname", "echo x86_64\n")
fake(BIN / "curl", r'''echo "$*" >>"$ASKED"
case "$*" in
    *" -o "*) for file; do :; done; cp "$GOMI" "$file" ;;
    */api/tags*) echo "$TAGS" ;;
    */api/pull*) echo "$PULL" ;;
esac
''')
python = T / "a home" / ".local/share/gomihyu/python"; (python / "bin").mkdir(parents=True)
(python / ".gomi-build").write_text(re.search(r'^PBS_TGZ="(.+)"$', sh, re.M)[1])   # her Python is already there
fake(python / "bin/python3", "exit 0\n")
with tarfile.open(ARCHIVE, "w:gz") as tar: tar.add(Path(REPO, "gomi"), "gomihyu-main/gomi")

def install(pull="", tags='{"models":[{"name":"%s-other"}]}' % model):    # tags: what Ollama has; not her model yet
    ASKED.unlink(missing_ok=True)
    env = {"HOME": str(T / "a home"), "PATH": str(BIN), "ASKED": str(ASKED), "GOMI": str(ARCHIVE), "PULL": pull,
           "TAGS": tags}
    done = subprocess.run(["sh", f"{REPO}/install.sh"], env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          timeout=60)
    return done.returncode, done.stdout + done.stderr, ASKED.read_text()

code, out, asked = install('{"status":"success"}')
assert code == 0 and "Gomi is installed" in out and f'/api/pull -d {{"model": "{model}", "stream": false}}' in asked, out + asked
code, out, asked = install('{"error":"this model requires a newer version of Ollama"}')
assert code == 1 and "requires a newer version of Ollama" in out and "download failed (see above)" in out, out
fake(BIN / "ollama", 'echo "ollama $*" >>"$ASKED"\n')                    # the usual install: the command, with its progress
code, out, asked = install()
assert code == 0 and f"ollama pull {model}\n" in asked and "/api/pull" not in asked, out + asked
code, out, asked = install(tags='{"models":[{"name":"%s"}]}' % model)    # an update: she has it already
assert code == 0 and "Gomi is installed" in out and "pull" not in asked, out + asked
print("INSTALL TESTS PASSED")
