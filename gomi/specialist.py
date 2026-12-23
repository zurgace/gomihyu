"""
The specialist channel (the user, 2026-12-23: "Gomi can still be this same Satania style self in most channels", but in
one she "becomes the encyclopedia"). What she's a specialist in is up to whoever runs her ("users don't have to be forced
to have the same America 1700s esque historian as I do"; calligraphy, say): it's whatever notes are in data/notes/.
An owner's "gomi specialist here" picks the channel; everywhere else nothing changes. There she gets, in code:
  - her own system prompt (system_prompt), not the persona's: with it she closed right answers with Archdemon quips;
  - the notes that match what she's answering, from every .txt in data/notes/. Her model alone (Dec 23, 10 history
    questions) dated inventions right and made up the folklore and religion (4 of 4 wrong). A live Wikipedia lookup picked
    odd articles ("matches in 1750: yes") and got rate-limited. Given notes: 5 of 5 right. Not a fine-tune (the user
    asked): that teaches a model this small how to talk, not facts, and it can't show a source;
  - data/notes/about.txt, if there is one: what the channel is for, and any rules. Anyone in the channel can ask about it;
  - a last line under her post (footnote) with her sources, or that it's from memory: told to say so herself, she
    didn't ("the first lighthouse": wrong, and sure of it).
examples/ has notes to start from; none count until they're copied. The channel's chat has a log of its own (bot.log_of),
which the diary and the training never read: talk about muskets would make her a lecturer everywhere. When she speaks is
the same as anywhere (chime.py).
"""

import logging
import re
import unicodedata
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote

from .persona import BOT_NAME, BOT_NICKNAME
from .reactions import ADDRESSED, words
from .shape import ROOM_SENTENCES

log = logging.getLogger("gomihyu")
NOTES_DIR = Path(__file__).resolve().parent.parent / "data" / "notes"
# A dictated ramble holds many ideas: with 6 notes and 6 sentences the train in one got no note, and she called it
# "probably fine" (Dec 23). 14 notes are under 1,000 tokens.
MAX_NOTES = 14
MAX_BEFORE_NOTES = 4  # from the talk before the post: enough for a follow-up
RAMBLE_WORDS = 60  # a post longer than this gets RAMBLE_SENTENCES, not shape.ROOM_SENTENCES
RAMBLE_SENTENCES = 12
# Her 8192-token context also holds the thinking. Posts here run long (dictated ideas), so the chat gets this much.
CHAT_CHARS = 6000
ABOUT_CHARS = 3000
NOTE_CHARS = 500  # a longer fact is skipped: a prompt can hold 18, and she'd lose the chat to a pasted article
YEAR = re.compile(r"\b(\d{4})(s?)\b")
# Words that name no topic: a question of only these ("so what did they use before that?") is about the last one.
FILLER = set("""a about actually after again also an and any anything are as at be been before but by can could did do
    does don't else even ever exactly fit for from get go good had happen happened has have he her him his how i if in
    instead into is it it's its just know like made make makes maybe me mean more much my no not of ok okay on one or
    other out people real really right say sense she should so some source still sure tell than that that's the their
    them then there these they thing think this those time to too up use used very was way we well were what what's when
    where which who why will with work works would yeah yes you your""".split())


class Note(NamedTuple):
    keys: tuple[str, ...]  # what a post says when it's about this, as plain() writes it
    fact: str
    source: str


def plain(text: str) -> str:
    """text as lowercase words without plurals or accents, a space around each: " machine gun in 1760 "."""
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()
    return " " + " ".join(re.sub(r"(ch|sh|x|ss)es$|([^s])s$", r"\1\2", word) for word in re.findall(r"\w+", text)) + " "


def note_files(about: bool = False) -> list[Path]:
    """The files in NOTES_DIR with notes in them, or (about) the one that says what the channel is for."""
    return sorted(path for path in NOTES_DIR.glob("*.txt") if path.name.lower().startswith("about.") == about)


def load_notes() -> list[Note]:
    """Every note in NOTES_DIR, read again for each reply, so an edit or a new file counts right away."""
    notes = []
    for path in note_files():
        for number, line in enumerate(path.read_text(encoding="utf-8-sig", errors="replace").splitlines(), 1):
            if not line.strip() or line.startswith("#"):
                continue
            keys, fact, source = [part.strip() for part in [*line.split("|", 2), "", ""][:3]]
            keys = tuple(plain(key) for key in keys.split(",") if key.strip())
            if keys and fact and len(fact) <= NOTE_CHARS:
                notes.append(Note(keys, fact, source))
            else:
                log.warning(f"Skipping line {number} of {path}: not a note (words | fact | source), or a fact over "
                            f"{NOTE_CHARS} characters")
    return notes


def load_about() -> str:
    """What the channel is for, in the owner's words; without that, the names of the note files say it."""
    about = "\n".join(path.read_text(encoding="utf-8-sig", errors="replace") for path in note_files(about=True)).strip()
    if about:
        return about[:ABOUT_CHARS]
    topics = ", ".join(re.sub(r"[_-]+", " ", path.stem) for path in note_files())
    return f"You're the specialist on: {topics}." if topics else "(nobody has given you any notes yet)"


def matching(notes: list[Note], text: str) -> list[Note]:
    """The notes text is about, the most specific match first."""
    text = plain(text)
    # Japanese and Chinese put no spaces between words, so a key in them counts anywhere in the text.
    found = [(max((len(key) for key in note.keys if (key if key.isascii() else key.strip()) in text), default=0), note)
             for note in notes]
    return [note for size, note in sorted(found, key=lambda pair: -pair[0]) if size]


def newest_lines(lines: list[str], chars: int = CHAT_CHARS) -> list[str]:
    """The newest lines that fit in chars characters, at least one, oldest first."""
    kept, size = [], 0
    for line in reversed(lines):
        size += len(line) + 1
        if kept and size > chars:
            break
        kept.append(line)
    return kept[::-1]


def cite(source: str) -> str:
    """A note's source in small print: a link as its page's name, anything else (a book) as it is."""
    if not source.startswith("http"):
        return source or "one without a source"
    return f"[{unquote(source).rstrip('/').rsplit('/', 1)[-1].replace('_', ' ')}](<{source}>)"


class Brief:
    """What she has to go on for one reply. asked: the words of who she's answering; shown: those posts as she sees
    them, with the post they quote and pictures; before: the chat's last lines, for a follow-up."""

    def __init__(self, asked: str, shown: str, before: list[str]):
        notes = load_notes()
        direct = matching(notes, shown)
        topic = [word for word in words(ADDRESSED.sub(" ", asked)) if word.lower() not in FILLER and not word.isdigit()]
        self.on_topic = bool(direct)  # the post itself is about a note, not only the talk before it
        self.covered = self.on_topic or not topic
        earlier = [note for note in matching(notes, "\n".join(before)) if note not in direct]
        self.notes = [*direct[:MAX_NOTES], *earlier[:MAX_BEFORE_NOTES]]
        self.sentences = RAMBLE_SENTENCES if len(asked.split()) > RAMBLE_WORDS else ROOM_SENTENCES
        self.about = load_about()
        self.years = {year for year, _ in YEAR.findall("\n".join([shown, self.about, *(n.fact for n in self.notes)]))}

    def system_prompt(self) -> str:
        notes = "\n".join(f"- {note.fact}" for note in self.notes) or "- (none on this)"
        return (
            f"You are {BOT_NAME}, {BOT_NICKNAME} for short, one of the friends in a small Discord server: dry, direct and a "
            "little smug. In this channel you're the specialist people bring their questions and ideas to.\n\n"
            f"What this channel is for:\n{self.about}\n\n"
            "How you answer here:\n"
            "- Answer first, plainly. Say yes or no only to a yes-or-no question; to who, what, when or how, start with the "
            "answer itself.\n"
            "- An idea someone runs past you: check it against your notes. Say what holds up, and for what doesn't, what's "
            "wrong with it and what would be right instead. The idea is theirs and so is the last word: point it out, "
            "don't forbid it, and don't pitch ideas of your own unless they ask for some.\n"
            "- If a post has several ideas in it, take them one by one, one line each.\n"
            "- Your facts, names and dates come from the notes below. Never change one, and never make up a fact, a date, a "
            "name or a source. If the notes don't cover something, say so, and say what you do know without exact dates.\n"
            "- Talk like a person texting, not an article. One dry remark at most, and none is fine. No speeches, and "
            "nothing about being an Archdemon.\n"
            "You can't browse the web or open links.\n\n"
            f"Your notes, all checked:\n{notes}"
        )

    def footnote(self, reply: str, answering: bool) -> str:
        """Discord small print under her reply: the sources of the notes it used, and what isn't from them.
        answering: someone asked her for more than a one-line comeback."""
        lines = []
        if cited := matching(self.notes, reply)[:self.sentences // 2]:
            lines.append("-# from my notes: " + ", ".join(dict.fromkeys(cite(note.source) for note in cited)))
        decades = {year[:3] for year in self.years}
        loose = [year + s for year, s in YEAR.findall(reply)
                 if year not in self.years and not (s and (year[:3] in decades or year.endswith("00")))]
        if answering and not self.covered:
            lines.append("-# not in my notes, that's from memory: check it before you build on it")
        elif loose:
            lines.append(f"-# {', '.join(dict.fromkeys(loose))}: not in my notes, check that")
        return "\n".join(lines)
