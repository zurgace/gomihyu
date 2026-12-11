"""Spot slurs in Gomihyu's replies (bot.py then posts SLUR_STANDIN instead). Words: slurs.txt, the shipped default,
unless data/slurs.txt exists: the settings window (settings_window.py) saves edits there, so updates, which replace
the code, keep them."""

import re
from pathlib import Path

DEFAULT = Path(__file__).resolve().with_name("slurs.txt")
EDITED = DEFAULT.parent.parent / "data" / "slurs.txt"

with (EDITED if EDITED.exists() else DEFAULT).open(encoding="utf-8") as file:
    WORDS = [word for line in file if (word := line.strip()) and not word.startswith("#")]
SLUR = re.compile(r"\b(?:" + "|".join(map(re.escape, WORDS)) + r")s?\b", re.IGNORECASE) if WORDS else None


def has_slur(text: str) -> bool:
    return bool(SLUR and SLUR.search(text))
