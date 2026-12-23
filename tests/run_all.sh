#!/bin/bash
# Runs the test suites against a throwaway copy of the repo: your .env, chat logs, people.json and
# training data are never read or touched. Ollama, Discord and Kaggle are all faked, so nothing but
# the bot's requirements is needed. Each suite gets its own temp folder for the bot's files.
#
#   tests/run_all.sh                       every suite
#   tests/run_all.sh test_reactions.py     just these
#   PYTHON=python3 tests/run_all.sh        another interpreter (default: venv/bin/python)
#   GOMI_AVATAR_PNG=~/gomi.png tests/run_all.sh test_avatar.py   also check her real avatar
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PYTHON:-$ROOT/venv/bin/python}"
PY="$(command -v "$PY")" || { echo "Python interpreter not found" >&2; exit 1; }
[[ $PY = /* ]] || PY="$PWD/$PY"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
export GOMI_REPO="$WORK/repo"
mkdir "$GOMI_REPO"
cd "$ROOT"
cp --parents -t "$GOMI_REPO" .env.example install.{sh,ps1} gomi/*.py gomi/{icon.png,slurs.txt} examples/*.txt tools/*.py tests/test_*.py \
  finetuning/*.py finetuning/{gomihyu_seed,check_chats}.jsonl archive/discord-pipeline/*.py
# A developer's exported settings can point at live services or private files, even without .env.
while IFS='=' read -r key _; do
  if [[ $key =~ ^[A-Z][A-Z0-9_]*$ ]]; then unset "$key"; fi
done < .env.example
unset PYTHONOPTIMIZE  # the suites use assert
cd "$GOMI_REPO/tests"
if (( $# == 0 )); then set -- test_*.py; fi
fail=0
for t in "$@"; do
  if [[ ! $t =~ ^test_[[:alnum:]_]+\.py$ || ! -f $GOMI_REPO/tests/$t ]]; then
    echo "Unknown test suite: $t" >&2; exit 1
  fi
  T="$(mktemp -d "$WORK/suite.XXXXXX")"
  cd "$T"
  if GOMI_TMP="$T" TMPDIR="$T" XDG_DATA_HOME="$T/share" PEOPLE_FILE="$T/people.json" \
      CHAT_LOG_DIR="$T/chatlogs" DIARY_FILE="$T/diary.json" EARNED_FILE="$T/earned.jsonl" \
      timeout 300 "$PY" "$GOMI_REPO/tests/$t" >"$WORK/$t.log" 2>&1; then
    echo "PASS $t"
  else
    echo "FAIL $t"; tail -8 "$WORK/$t.log"; fail=1
  fi
done
exit $fail
