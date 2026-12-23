import os as _os; REPO, TMP = _os.environ["GOMI_REPO"], _os.environ["GOMI_TMP"]  # set by tests/run_all.sh
# Discord refuses her (timed out, a permission off): the log says why, for tray.py's notice, not on every try, and the
# question she couldn't answer is answered once she's let back in.
import asyncio, datetime, itertools, logging, os, sys, types
from contextlib import asynccontextmanager
os.environ.update(DISCORD_BOT_TOKEN="fake", OLLAMA_THINK="false")
sys.path.insert(0, REPO)
import discord
from gomi import bot
NS = types.SimpleNamespace
ids = itertools.count(1000)
KAI = NS(id=6, name="kai", display_name="Kai", bot=False)
bot.examples, bot.earned, bot.VISION = [], [], False
bot.CHIME_IN_THRESHOLD = 11                                              # nothing here is about chiming in
ALL_FOUR = dict(view_channel=True, send_messages=True, read_message_history=True, add_reactions=True)


class Me:
    id, name, display_name, bot, timed_out_until = 1, "Gomihyu", "Gomihyu", True, None
    def is_timed_out(self): return self.timed_out_until is not None
ME = Me(); bot.client._connection.user = ME
guild = NS(emojis=[], me=ME)
def refuse(): raise discord.Forbidden(NS(status=403, reason="Forbidden"), {"code": 50001, "message": "Missing Access"})


class Channel:
    def __init__(self, name): self.id, self.name, self.guild, self.sent, self.can = next(ids), name, guild, [], dict(ALL_FOUR)
    def permissions_for(self, who): return discord.Permissions(**self.can)
    def ok(self, what): return self.can[what] and not ME.is_timed_out()
    @asynccontextmanager
    async def typing(self):
        self.ok("send_messages") or refuse()
        yield
    async def send(self, text, **kwargs):
        self.ok("send_messages") or refuse()
        self.sent.append(text); return NS(id=next(ids))


class Post:
    def __init__(self, channel, content):
        self.id, self.channel, self.guild, self.author, self.content = next(ids), channel, guild, KAI, content
        self.mentions = self.role_mentions = self.channel_mentions = self.attachments = self.stickers = self.embeds = []
        self.reference = None
    async def add_reaction(self, emoji): self.channel.ok("add_reactions") or refuse()
    def to_reference(self, **kwargs): return None


prompts = []
async def fake(payload):
    prompts.append(payload["messages"][-1]["content"]); return {"message": {"content": "ok then."}, "done_reason": "stop"}
bot.ollama_chat = fake
lines = []
class Keep(logging.Handler):
    def emit(self, record): lines.append((record.levelname, record.getMessage()))
bot.log.addHandler(Keep())
WORDS = "Discord won't let her post: "
def why():  # what the tray would show since the last look
    found = [text.removeprefix(WORDS) for level, text in lines if level == "WARNING" and text.startswith(WORDS)]
    lines.clear(); return found


async def main():
    general, other = Channel("general"), Channel("other")
    await bot.on_message(Post(general, "gomi hi"))
    assert general.sent == ["ok then."] and why() == []

    # Timed out: said once for the whole server, with when it ends and what to do, and nothing raised or generated.
    ME.timed_out_until = datetime.datetime(2026, 12, 24, 15, 34).astimezone(); prompts.clear()
    await bot.on_message(Post(general, "gomi you there?"))
    timed_out, = why()
    assert timed_out == ("She's timed out until Thu Dec 24, 03:34 PM. To end it, right-click her in the member list and pick "
                         "Remove Timeout.")
    await bot.on_message(Post(other, "gomi hello?")); await bot.react(Post(other, "x"), "\N{EYES}")
    assert not await bot.send_reply(general, general.id, "hey") and why() == [] and prompts == []
    bot.blocked_said[timed_out] -= bot.BLOCKED_AGAIN_SECONDS               # later: said again, the first may have been missed
    await bot.react(Post(other, "x"), "\N{EYES}")
    assert why() == [timed_out]

    # Let back in: the question from before is answered too.
    ME.timed_out_until = None
    await bot.on_message(Post(general, "gomi now?"))
    assert len(general.sent) == 2 and "you there?" in prompts[-1] and why() == []

    # A permission off in one channel is named.
    general.can["send_messages"] = general.can["add_reactions"] = False
    await bot.on_message(Post(general, "gomi yo"))
    assert why() == ["In #general she isn't allowed: Send Messages, Add Reactions. Turn it on in the channel's Permissions."]
    # Refused with nothing off (someone who blocked her, say) and in a DM: no notice, and no crash.
    general.can = dict(ALL_FOUR); bot.say_blocked(general); bot.say_blocked(NS(id=3)); bot.say_blocked(None)
    assert why() == []
    print("BLOCKED TESTS PASSED")


asyncio.run(main())
