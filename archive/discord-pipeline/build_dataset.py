"""
Parked Discord-export experiment. The weekly fine-tune uses a separate input dataset.

Step 3 of 3: render examples into chat-format training data, using the prompt format bot.py sends.

    python3 archive/discord-pipeline/build_dataset.py                      # data/examples.jsonl -> data/train.jsonl
    python3 archive/discord-pipeline/build_dataset.py archive/discord-pipeline/data/examples.jsonl finetuning/gomihyu_seed.jsonl

Each input line is {"history": [[handle, text], ...], "reply": "..."}, optionally with "facts"
and "nicknames": the format backtranslate.py writes and finetuning/gomihyu_seed.jsonl uses. The last
history line is the message being answered. The active dataset renderer supplies the runtime prompt.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))  # the repo root, for the gomi package

from finetuning.build_dataset import render  # noqa: E402

EXAMPLES = HERE / "data" / "examples.jsonl"
OUT = HERE / "data" / "train.jsonl"


def main():
    sources = [Path(arg) for arg in sys.argv[1:]] or [EXAMPLES]
    rows = []
    for source in sources:
        with source.open(encoding="utf-8") as lines:
            rendered = [row for line in lines if line.strip() and (row := render(json.loads(line))) is not None]
        rows.extend(rendered)
        print(f"{len(rendered)} examples from {source}")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    print(f"Wrote {len(rows)} examples to {OUT}")


if __name__ == "__main__":
    main()
