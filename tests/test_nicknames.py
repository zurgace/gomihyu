import os as _os; REPO, TMP = _os.environ["GOMI_REPO"], _os.environ["GOMI_TMP"]  # set by tests/run_all.sh
import asyncio, json, os, sys, types, logging
from pathlib import Path
from contextlib import asynccontextmanager
from aiohttp import web
SP = Path(TMP)
PEOPLE = SP / "people_nick.json"
# made up; the nickname in the first one's facts was told her before nicknames had a field of their own
PEOPLE.write_text(json.dumps({
  "111111111111111111": {"display_name": "VEX WAVE", "facts": ["I like mango", "Zephyr's nickname is Zeph and your nickname is Gomi"]},
  "222222222222222222": {"display_name": "Zephyr", "facts": ["I hate mango"]}}))
os.environ.update(DISCORD_BOT_TOKEN="fake", OLLAMA_URL="http://127.0.0.1:8773/api/chat", PEOPLE_FILE=str(PEOPLE))
sys.path.insert(0, REPO)
from gomi.memory import nicknames_in as n, PeopleMemory
logging.getLogger("aiohttp.access").setLevel(logging.WARNING)

assert n("ok then gomi remember that Zephyr's nickname is Zeph and your nickname is Gomi") == [("Zephyr", "Zeph")]
assert n("gomi call me Vex") == [("me", "Vex")] and n("gomi my nickname is VEX from now on") == [("me", "VEX")]
assert n("gomi, call @zephyr Zeph please") == [("zephyr", "Zeph")] and n('gomi call me "Big Vex"') == [("me", "Big Vex")]
assert n("gomi call me later") == [] and n("gomi call me when you're free") == [] and n("gomi, your nickname is Gomi") == []
assert n("gomi, kaz0's nick is Kaz. also hi") == [("kaz0", "Kaz")] and n("gomi call me " + "x" * 33) == []

from gomi import bot, persona
from datetime import datetime
bot.local_now = lambda: datetime(2026, 10, 4, 23, 59)
bot.REACT_ONLY_MAX_WORDS = 0; bot.CHIME_IN_THRESHOLD = 0
assert "you go by Gomi and that's what you call yourself" in persona.SYSTEM_PROMPT
assert "never a nickname" not in persona.SYSTEM_PROMPT and "call people by their nickname" in persona.SYSTEM_PROMPT

calls, reply = [], {"v": "ok"}
async def fake(request):
    calls.append(await request.json()); return web.json_response({"message": {"content": reply["v"]}})
ME = types.SimpleNamespace(id=1, name="Gomihyu", display_name="Gomihyu", bot=True); bot.client._connection.user = ME
VEX = types.SimpleNamespace(id=111111111111111111, name="vexwave", display_name="VEX WAVE", bot=False)
ZEPH = types.SimpleNamespace(id=222222222222222222, name="zephyr", display_name="Zephyr", bot=False)
class Channel:
    id, guild, sent = 9, None, []
    @asynccontextmanager
    async def typing(self): yield
    async def send(self, text): self.sent.append(text)
ch = Channel()
class Msg:
    def __init__(self, author, content, mentions=()):
        self.author, self.channel, self.guild, self.content = author, ch, None, content
        self.mentions, self.role_mentions, self.channel_mentions = list(mentions), [], []
        self.attachments, self.stickers, self.reactions = [], [], []
    async def add_reaction(self, emoji): self.reactions.append(emoji)
user_turn = lambda: calls[-1]["messages"][1]["content"]
saved = lambda: json.loads(PEOPLE.read_text())

async def main():
    app = web.Application(); app.router.add_post("/api/chat", fake)
    r = web.AppRunner(app); await r.setup(); await web.TCPSite(r, "127.0.0.1", 8773).start()

    # a fact is stored for VEX, the nickname for ZEPHYR (found by display name)
    m = Msg(VEX, "ok then gomi remember that Zephyr's nickname is Zeph"); await bot.on_message(m)
    assert m.reactions == ["📝"]
    s = saved()
    assert s["222222222222222222"]["nickname"] == "Zeph" and "nickname" not in s["111111111111111111"]
    assert s["111111111111111111"]["facts"][-1] == "Zephyr's nickname is Zeph"

    # the older message with both again: the fact is already saved (deduped), the nickname is still set
    m = Msg(VEX, "gomihyu remember that Zephyr's nickname is Zeph and your nickname is Gomi"); await bot.on_message(m)
    assert m.reactions == ["📝"] and len(saved()["111111111111111111"]["facts"]) == 3

    m = Msg(VEX, "gomi call me Vex"); await bot.on_message(m)
    assert m.reactions == ["📝"] and saved()["111111111111111111"]["nickname"] == "Vex"
    assert saved()["111111111111111111"]["facts"] == ["I like mango", "Zephyr's nickname is Zeph and your nickname is Gomi",
                                                    "Zephyr's nickname is Zeph"]   # "call me" isn't a fact

    # Zephyr talks: everyone in the log gets their nickname; only Zephyr's facts
    reply["v"] = "Gomi: hey @Zeph, and @vex too"
    await bot.on_message(Msg(ZEPH, "hi gomi"))
    turn = user_turn()
    assert turn.startswith("Right now it's Sunday, October 4, 2026, 11:59 PM.\n\nNicknames, call these people by them: vexwave is Vex, zephyr is Zeph\n\n"
                           'Your notes on zephyr'), turn[:200]
    assert "The newest message, from zephyr (Zeph):\nzephyr: hi gomi" in turn
    assert "These messages still need your reply:\nzephyr: hi gomi\n" in turn
    assert 'When zephyr says I, me or my, they mean themselves; "you" means you, Gomi.' in turn
    assert "I hate mango" in turn and "I like mango" not in turn
    # "Gomi:" stripped; @nicknames ping, except the person she's answering (Zephyr), who just gets the name
    assert ch.sent[-1] == "hey Zeph, and <@111111111111111111> too", ch.sent[-1]

    # not saved: unknown person, slur, her own name, not aimed at her
    before = saved()
    for text in ["gomi, bob's nickname is Bobby", "gomi call me faggot", "gomi call you Gomi", "call me Vexy",
                 "my nickname is Vexy"]:
        m = Msg(VEX, text); await bot.on_message(m); assert m.reactions == [] and saved() == before, text
    # an @mention counts as aimed at her, and "call @zephyr" finds the handle
    m = Msg(VEX, "<@1> call <@222222222222222222> Breezy", [ME, ZEPH]); await bot.on_message(m)
    assert m.reactions == ["📝"] and saved()["222222222222222222"]["nickname"] == "Breezy"
    # someone new, set before they're in people.json, gets an entry with their display name
    KAZ = types.SimpleNamespace(id=7, name="kaz0", display_name="Kaz Zero", bot=False)
    await bot.on_message(Msg(KAZ, "hello there everyone"))
    m = Msg(VEX, "gomi, kaz0's nickname is Kazzy"); await bot.on_message(m)
    assert saved()["7"] == {"display_name": "Kaz Zero", "facts": [], "nickname": "Kazzy"}

    # survives a restart
    assert PeopleMemory(PEOPLE, 20).nickname_for(111111111111111111) == "Vex"
    await r.cleanup(); PEOPLE.unlink(); print("NICKNAME TESTS PASSED")
asyncio.run(main())
