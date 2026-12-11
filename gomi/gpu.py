"""
Whether her model fits this PC's graphics card (user, 2026-12-11: people installing her "are likely to know
which gpu they run, but probably dont know how much vram they have"). So it's read from the driver, never
asked, and never guessed from the card's name (a 3060 has 8 or 12 GB).

Measured Dec 11 on the RTX 2070 (8 GB, Ollama 0.34.2, gemma4:e4b at 8192 context): `ollama ps` says 3.2 GB,
but the card's used memory rose 4.3 GiB when she loaded, beside the 1.2 GiB the desktop already had. Hence
NEED_GB. A card short of it still runs her, partly on the processor, much slower.

Two checks:
  verdict()        before her 10 GB download: the card's total memory (Linux: nvidia-smi, AMD's sysfs;
                   Windows: the display driver's registry entry, any vendor)
  loaded_verdict() once she's loaded: whether Ollama put all of her on the GPU, the check that counts

    python -m gomi.gpu      prints the verdict; exit code 1 if she won't fit (the installers ask first)
"""

import json
import subprocess
import sys
import urllib.request
from pathlib import Path

NEED_GB = 6  # 4.3 GiB measured, plus about 1 GiB a desktop keeps on the card
SLOW = "She still works, but partly on the processor, so each reply takes much longer."


def cards() -> list[tuple[str, float]]:
    """(name, GiB of video memory) for each graphics card found; [] if none could be read."""
    if sys.platform == "win32":
        return windows_cards()
    found = []
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=15).stdout
        for line in out.splitlines():
            name, _, mib = line.rpartition(",")
            if name and mib.strip().isdigit():
                found.append((name.strip(), int(mib) / 1024))
    except (OSError, subprocess.SubprocessError):
        pass  # no NVIDIA driver
    for card in Path("/sys/class/drm").glob("card[0-9]*"):  # AMD (amdgpu); cardN-DP-1 and the like are outputs
        try:
            total = int((card / "device" / "mem_info_vram_total").read_text())
            named = card / "device" / "product_name"
            name = named.read_text().strip() if named.exists() else ""
        except (OSError, ValueError):
            continue
        found.append((name or "AMD graphics card", total / 2**30))
    return found


def windows_cards() -> list[tuple[str, float]]:
    """Every display adapter's memory, as its driver recorded it (Task Manager's "dedicated GPU memory")."""
    import winreg
    # shortcut: only qwMemorySize (drivers since about 2018); the older MemorySize caps at 4 GB anyway.
    cls = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    found = []
    try:
        adapters = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, cls)
    except OSError:
        return []
    with adapters:
        index = 0
        while True:
            try:
                sub = winreg.EnumKey(adapters, index)
            except OSError:
                break
            index += 1
            if not sub.isdigit():
                continue  # "Properties", "Configuration": not adapters
            try:
                with winreg.OpenKey(adapters, sub) as key:
                    size = winreg.QueryValueEx(key, "HardwareInformation.qwMemorySize")[0]
                    name = winreg.QueryValueEx(key, "DriverDesc")[0]
                found.append((str(name), int(size) / 2**30))
            except (OSError, ValueError, TypeError):
                continue
    return found


def verdict(found: list[tuple[str, float]] | None = None) -> tuple[bool | None, str]:
    """(fits, a sentence for the person installing her): True, False, or None when no card could be read."""
    found = cards() if found is None else found
    if not found:
        return None, ("Couldn't find a graphics card's memory (Gomi uses NVIDIA or AMD cards). Without one she "
                      "runs on the processor: replies can take a minute or more.")
    name, gb = max(found, key=lambda card: card[1])
    if gb >= NEED_GB - 0.3:  # a "6 GB" card reads a little under 6
        return True, f"{name}, {gb:.0f} GB of video memory: Gomi fits."
    return False, f"{name} has {gb:.1f} GB of video memory, and Gomi needs about {NEED_GB} GB. {SLOW}"


def loaded_verdict(ollama_url: str, model: str, num_ctx: int) -> tuple[bool | None, str]:
    """Loads her (at her own num_ctx, or Ollama would reload her later) and reads `ollama ps`: True when all
    of her is on the GPU. None if Ollama didn't answer. Takes a few seconds; call it off the UI thread."""
    base = ollama_url.split("/api/")[0]
    try:
        body = json.dumps({"model": model, "prompt": "", "options": {"num_ctx": num_ctx}}).encode()
        urllib.request.urlopen(urllib.request.Request(base + "/api/generate", body), timeout=180).read()
        with urllib.request.urlopen(base + "/api/ps", timeout=10) as response:
            models = json.load(response).get("models", [])
    except (OSError, ValueError) as e:
        return None, f"Couldn't ask Ollama how she loaded ({e})."
    for loaded in models:
        if {model, f"{model}:latest"} & {loaded.get("name"), loaded.get("model")} and loaded.get("size"):
            gpu = loaded.get("size_vram", 0) / loaded["size"]
            if gpu >= 0.99:
                return True, "She's loaded entirely on the graphics card."
            return False, f"Only {gpu:.0%} of her fit on the graphics card. {SLOW}"
    return None, f"Ollama didn't list {model} as loaded."


if __name__ == "__main__":
    fits, message = verdict()
    print(message)
    sys.exit(1 if fits is False else 0)
