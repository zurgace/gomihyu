import os as _os; REPO, TMP = _os.environ["GOMI_REPO"], _os.environ["GOMI_TMP"]  # set by tests/run_all.sh
# The specialist channel (specialist.py): whatever notes are in data/notes/ are in her prompt there and nowhere else,
# sources and "from memory" in small print, and its chat kept out of the log her diary and training read.
import asyncio, itertools, os, sys, types
from contextlib import asynccontextmanager
from pathlib import Path
SP = Path(TMP)
os.environ.update(DISCORD_BOT_TOKEN="fake", OLLAMA_THINK="false")
sys.path.insert(0, REPO); sys.path.insert(0, f"{REPO}/finetuning")
from gomi import bot, specialist
from gomi.commands import specialist_here_request as here, specialist_stop_request as stop
from gomi.persona import SYSTEM_PROMPT
import build_dataset
NS = types.SimpleNamespace

# Only the whole message is the command.
for text in ("gomi specialist here", "@Gomihyu be the specialist here", "Gomi, be our specialist in here please", "specialist here gomi"):
    assert here(text), text
for text in ("gomi we need a specialist here", "gomi specialist here?", "gomi don't be a specialist here", "specialist",
             "gomi stop specialist", "gomi my specialist here is great"):
    assert not here(text), text
assert stop("gomi stop specialist") and stop("gomi stop being a specialist") and stop("gomi no more specialist here pls")
assert not stop("gomi stop, the specialist is asleep") and not stop("gomi stop specialist?") and not stop("gomi specialist here")

# The example set: every line is a note, with a source to check it in. It isn't used until it's copied to data/notes/.
assert specialist.NOTES_DIR == Path(REPO) / "data" / "notes" and specialist.load_notes() == []
specialist.NOTES_DIR = Path(REPO) / "examples"
example = specialist.load_notes()
rows = [l for path in specialist.NOTES_DIR.glob("*.txt") for l in path.read_text(encoding="utf-8").splitlines()
        if l.strip() and not l.startswith("#")]
assert len(example) == len(rows) >= 100 and all(n.source.startswith("https://") for n in example)
assert all(len(set(n.keys)) == len(n.keys) for n in example)

# A long ramble gets a note for each of its ideas, and the room to answer them all.
brief = lambda asked, before=(), shown=None: specialist.Brief(asked, shown or asked, list(before))
ramble = brief("gomi " + "uh " * 50 + "gas lamps, steel swords, a train, paper talismans, hopping vampires, a christmas tree, "
               "santa, coffee, glasses and a lighthouse")
facts = " ".join(note.fact for note in ramble.notes)
assert all(word in facts for word in ("Gas lighting", "Bessemer", "1830", "Fulu", "jiangshi", "Hessian", "coffee", "spectacles"))
assert ramble.sentences == 12 and brief("gomi is a train ok in 1760?").sentences == 6

# A question that names no weapon still finds some (the user's first one in their channel, Dec 23, found none).
close = brief("GOMI what's a historical weapon that is close range?")
assert {"tomahawk", "Bowie knife"} <= {word for note in close.notes for word in ("tomahawk", "Bowie knife") if word in note.fact}

# Any topic: every .txt in the folder counts, at once. A bad line is skipped, not fatal.
specialist.NOTES_DIR = SP / "notes"
assert "any notes yet" in brief("gomi hi").system_prompt()               # no folder at all
specialist.NOTES_DIR.mkdir()
(specialist.NOTES_DIR / "old_guns.txt").write_text(
    "gun, musket | Flintlock muskets, 1722 on. | A book\n"
    "machine gun | Gatling gun: 1861. | https://en.wikipedia.org/wiki/Gatling_gun\n"
    "match | Matches: 1826. | https://en.wikipedia.org/wiki/Match\n"
    "\u00c1greda | Lady in Blue. | https://en.wikipedia.org/wiki/Mary_of_Jesus_of_%C3%81greda\n")
muskets, gatling, match, agreda = notes = specialist.load_notes()
assert "You're the specialist on: old guns." in brief("hi").system_prompt()
(specialist.NOTES_DIR / "shodo.txt").write_text(
    "\ufeff# mine\nshod\u014d, \u66f8\u9053 | Brush writing. | Old Book, p. 4\nno fact here\nquux | Quux was 1790.\nhuge | "
    + "x" * 501 + "\n", encoding="utf-8")
assert [(n.fact, n.source) for n in specialist.load_notes()[4:]] == [("Brush writing.", "Old Book, p. 4"), ("Quux was 1790.", "")]
assert specialist.cite("") == "one without a source"
for text in ("gomi what's shodo", "gomi SHOD\u014c?", "\u66f8\u9053\u3063\u3066\u4f55"):  # Japanese has no spaces to split on
    assert [n.fact for n in brief(text).notes] == ["Brush writing."], text
assert brief("\u5bff\u53f8").notes == []
assert "the specialist on: old guns, shodo." in brief("hi").system_prompt()
(specialist.NOTES_DIR / "About.txt").write_text("The game is set on Iron island, 1750 to 1850.")
assert "Iron island" in brief("hi").system_prompt() and "specialist on:" not in brief("hi").system_prompt()
assert len(specialist.load_notes()) == 6                                 # about.txt has no notes in it

# Matching: plurals, accents and whole words only; the most specific first.
assert specialist.matching(notes, "Machine guns in 1760?!") == [gatling, muskets]
assert specialist.matching(notes, "matches") == [match] and specialist.matching(notes, "matchmaking gunk") == []
assert specialist.matching(notes, "agreda") == [agreda]

# Covered: her source, once. A year that's in no note is called out; one from the post, or its decade, isn't.
b = brief("gomi machine guns in 1760?")
assert b.covered and b.footnote("No, machine guns came in 1861, not 1760.", True) == \
    "-# from my notes: [Gatling gun](<https://en.wikipedia.org/wiki/Gatling_gun>), A book"
assert b.footnote("Not in the 1860s sense, and not in the 1700s.", True) == ""
assert b.footnote("Nope, 1884.", True) == "-# 1884: not in my notes, check that"
assert "- Gatling gun: 1861." in b.system_prompt()
# Not covered: said so when someone asked, not on a comeback or when she joins in without being asked.
b = brief("gomi when was the first lighthouse built?")
assert not b.covered and "from memory" in b.footnote("1716, in Boston.", True) and "from memory" in b.footnote("early on", True)
assert b.footnote("lol", False) == ""
# A follow-up that names nothing is about the last topic; one that names something new isn't covered by it.
b = brief("gomi so what did they use before that?", ["Mira: gomi matches in 1750?", "Gomihyu: no"])
assert b.covered and b.notes == [match]
b = brief("gomi did they have lighthouses?", ["Mira: gomi matches in 1750?"])
assert not b.covered and b.notes == [match]
# "does this make sense?" on someone's post is about that post.
b = brief("gomi does this make sense?", shown='[reply to Mira: "machine guns on the wall"] gomi does this make sense?')
assert b.notes[0] == gatling

# Long posts: the newest that fit, never none.
assert specialist.newest_lines(["a" * 50, "b" * 50, "c" * 50], 110) == ["b" * 50, "c" * 50]
assert specialist.newest_lines(["d" * 99], 10) == ["d" * 99]

(specialist.NOTES_DIR / "mine.txt").write_text("zorptide, zorps | Zorptide struck in 1777. | Old Book, p. 4\n")

ids = itertools.count(1000)
ME = NS(id=1, name="Gomihyu", display_name="Gomihyu", bot=True); bot.client._connection.user = ME
MIRA, KAI = NS(id=5, name="mira", display_name="Mira", bot=False), NS(id=6, name="kai", display_name="Kai", bot=False)
bot.owner_ids.clear(); bot.owner_ids.add(MIRA.id)
bot.examples, bot.earned, bot.VISION = [], [], False
bot.CHIME_IN_THRESHOLD = 11                                              # nothing here is about chiming in
bot.SPECIALIST_CHANNEL_FILE = SP / "specialist_channel.json"


class Channel:
    def __init__(self, name):
        self.id, self.name, self.guild, self.sent = next(ids), name, NS(emojis=[]), []
    @asynccontextmanager
    async def typing(self): yield
    async def send(self, text, **kwargs):
        self.sent.append(text); return NS(id=next(ids))


class Post:
    def __init__(self, channel, author, content):
        self.id, self.channel, self.guild, self.author, self.content = next(ids), channel, channel.guild, author, content
        self.mentions, self.role_mentions, self.channel_mentions, self.attachments = [], [], [], []
        self.stickers, self.embeds, self.reactions, self.reference = [], [], [], None
    async def add_reaction(self, emoji): self.reactions.append(emoji)
    def to_reference(self, **kwargs): return NS(message_id=self.id, **kwargs)


calls, answer = [], {"v": ""}
async def fake(payload):
    calls.append(payload)
    return {"message": {"content": answer["v"]}, "done_reason": "stop"}
bot.ollama_chat = fake
async def say(channel, author, content, reply="ok then."):
    answer["v"] = reply; calls.clear()
    post = Post(channel, author, content); await bot.on_message(post); return post
saved = lambda log, channel: [e["text"] for e in log.read(channel.id)]


async def main():
    game, general = Channel("game"), Channel("general")

    # Before it's picked, and for anyone but the owner, it's a channel like any other.
    await say(game, MIRA, "gomi zorptide when")
    assert calls[-1]["messages"][0]["content"].startswith(SYSTEM_PROMPT) and "-#" not in game.sent[-1]
    assert (await say(game, KAI, "gomi specialist here")).reactions == [] and bot.specialist_channel() is None
    assert (await say(game, MIRA, "gomi specialist here")).reactions == ["💾"] and calls == []
    assert bot.specialist_channel() == game.id

    # There: her other prompt, the note, what the channel is for, room for an answer; the source is in the post, not in her log.
    fact = "No, zorptide struck in 1777. One. Two is here now. Three is here now. Four is here now. Five is here now."
    await say(game, MIRA, "gomi zorps on the church", fact)
    system, user = (m["content"] for m in calls[-1]["messages"])
    assert SYSTEM_PROMPT[:60] not in system and "- Zorptide struck in 1777." in system and "Iron island" in system
    assert "they asked for something that takes room" in user            # 4 words, yet not a jab: a note is about it
    assert game.sent[-1] == fact + "\n-# from my notes: Old Book, p. 4"
    assert bot.history[game.id][-1] == f"Gomihyu: {fact}" and saved(bot.specialist_log, game)[-1] == fact

    # The same fact asked again is told again: no hotter retry over the repeated words.
    await say(game, KAI, "gomi when was zorptide?", fact)
    assert len(calls) == 1 and game.sent[-1].startswith(fact)
    await say(game, KAI, "gomi ur dumb", "Says you.")                    # a jab is still a jab
    assert game.sent[-1] == "Says you." and "one short line" in calls[-1]["messages"][1]["content"]
    await say(game, KAI, "gomi who carved the first kazoo?", "Some farmers, early on.")
    assert game.sent[-1].endswith("-# not in my notes, that's from memory: check it before you build on it")

    # The small print fits in Discord's 2000 characters, and is never what gets cut.
    await say(game, MIRA, "gomi explain zorptide", ("Zorptide " + "x" * 700 + " was big. ") * 4)
    assert len(game.sent[-1]) <= 2000 and game.sent[-1].endswith("was big.\n-# from my notes: Old Book, p. 4")

    ramble = " ".join(f"Idea {i} is fine." for i in range(1, 12))        # 11 sentences: kept whole for a long post only
    await say(game, MIRA, "gomi zorptide " + "and so on " * 25, ramble)
    assert game.sent[-1].startswith(ramble) and "up to 12 sentences" in calls[-1]["messages"][1]["content"]
    await say(game, MIRA, "gomi zorptide and so on", ramble)
    assert "Idea 6" in game.sent[-1] and "Idea 7" not in game.sent[-1]

    # Everywhere else nothing changes.
    await say(general, MIRA, "gomi zorptide when")
    assert calls[-1]["messages"][0]["content"].startswith(SYSTEM_PROMPT) and "-#" not in general.sent[-1]

    # Its chat is in its own log: the diary and the training data never see it. A restart picks both up.
    assert "gomi zorps on the church" in saved(bot.specialist_log, game) and "gomi zorps on the church" not in saved(bot.chat_log, game)
    assert saved(bot.chat_log, game)[0] == "gomi zorptide when" and saved(bot.specialist_log, general) == []
    for channel, text in ((game, "put the zorps on the church wall then"), (general, "tacos on friday sounds good then")):
        await say(channel, MIRA, "so what do we do about it"); await say(channel, KAI, text)
    pool = [example["reply"] for example in build_dataset.voice_pool(bot.chat_log)]
    assert pool == ["so what do we do about it", "tacos on friday sounds good then"]  # once: only #general's
    calls.clear(); await bot.write_diary("test")
    assert any("tacos" in str(call) for call in calls) and not any("on the church" in str(call) for call in calls)
    bot.history.clear(); bot.reload_history()
    assert any("zorps on the church" in line for line in bot.history[game.id]) and bot.history[general.id]

    # A reaction on her post there is kept there too, so it can't become an example.
    bot.client.get_channel = lambda _: None
    await bot.on_raw_reaction_add(NS(guild_id=1, user_id=KAI.id, member=NS(bot=False, name="kai"), message_author_id=ME.id,
                                     message_id=7, channel_id=game.id, emoji="🔥"))
    assert any(e.get("kind") == "reaction" for e in bot.specialist_log.read(game.id, reactions=True))
    assert not any(e.get("kind") == "reaction" for e in bot.chat_log.read(game.id, reactions=True))

    assert (await say(game, MIRA, "gomi stop specialist")).reactions == ["📕"] and bot.specialist_channel() is None
    await say(game, MIRA, "gomi zorptide when")
    assert calls[-1]["messages"][0]["content"].startswith(SYSTEM_PROMPT)
    print("SPECIALIST TESTS PASSED")


asyncio.run(main())
