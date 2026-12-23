import os as _os; REPO, TMP = _os.environ["GOMI_REPO"], _os.environ["GOMI_TMP"]  # set by tests/run_all.sh
# Going along with the chat (CHIME_STYLE): the spacing, the pause before she joins in, answers to what she said.
import asyncio, json, math, os, sys, time, types
from contextlib import asynccontextmanager
os.environ.update(DISCORD_BOT_TOKEN="fake", CHIME_STYLE="Chatty")
sys.path.insert(0, REPO)
from gomi import bot
from gomi.chime import LULL_SECONDS, STYLES, Talk, says_yes

assert bot.CHIME_STYLE == "regular" and bot.STYLE is STYLES["regular"]      # a typo: regular, not a crash
bot.examples = []; bot.VISION = False

# --- Talk: spacing by style
def talk(style, posts, gap=20, start=1e9):
    """Which of her chances (one per post) she takes when every post interests her."""
    t, took = Talk(), []
    for n in range(1, posts + 1):
        now = start + n * gap
        t.heard(True, now)
        if t.has_room(STYLES[style]):
            took.append(n); t.joining = True; t.said(now + 5)
    return took
assert talk("shy", 60) == [5] and talk("regular", 60) == [2, 10, 18] and talk("loud", 10) == [1, 4, 7, 10]
assert talk("shy", 6, gap=LULL_SECONDS + 1) == []                           # every post its own talk: never warm
t = Talk(); t.heard(True, 100); t.heard(True, 110); t.said(115); t.heard(False, 120)
assert t.joined == 0 and t.since == 0                                       # an answer isn't joining in; bots don't count
t.heard(True, 130); assert t.may_be_answer(130) and not t.may_be_answer(400)
t.heard(True, 140); assert not t.may_be_answer(140)
t.joining = True; t.heard(True, 150); t.said(155); assert t.joined == 0     # she dropped that draft: it doesn't count
t.heard(True, 155 + LULL_SECONDS + 1); assert t.posts == 1 and t.since == math.inf
assert says_yes('{"answer": "yes"}') and not any(map(says_yes, ['{"answer": "no"}', "yes", "[]", ""]))

# --- the bot
NS = types.SimpleNamespace
ME = NS(id=1, name="Gomihyu", display_name="Gomihyu", bot=True); bot.client._connection.user = ME
VEX, KAZ = (NS(id=i, name=n, display_name=n, bot=False) for i, n in ((5, "vexwave"), (6, "kaz0")))
DOUMI = NS(id=9, name="Doumi", display_name="Doumi", bot=True)
class Channel:
    def __init__(self, i): self.id, self.guild, self.sent = i, None, []
    @asynccontextmanager
    async def typing(self): yield
    async def send(self, text, **_): self.sent.append(text)
def msg(ch, author, c, mentions=(), reference=None):
    return NS(author=author, channel=ch, guild=None, content=c, mentions=list(mentions), reference=reference,
              role_mentions=[], channel_mentions=[], attachments=[], stickers=[])
calls, answer, interest = [], {"v": "no"}, {"v": 6}
async def fake(payload):
    kind = "reply" if "format" not in payload else "answer" if "answer" in payload["format"]["properties"] else "read"
    calls.append(kind)
    said = {"reply": f"reply number {len(calls)}", "answer": json.dumps({"answer": answer["v"]}),
            "read": json.dumps({"read": "x", "interest": interest["v"], "react": 0, "emoji": "none"})}[kind]
    return {"message": {"content": said}, "done_reason": "stop"}
bot.ollama_chat = fake

async def main():
    say = lambda ch, who, text, **k: bot.on_message(msg(ch, who, text, **k))
    # she joins after a pause, then leaves room: regular's 2nd post, then not before 8 more
    bot.PAUSE_SECONDS = 0.05; ch = Channel(1)
    await say(ch, VEX, "thinking of painting my desk bright orange"); assert ch.sent == []
    await say(ch, KAZ, "honestly elden ring dlc is mid"); assert len(ch.sent) == 1
    for n in range(7): await say(ch, VEX, f"still thinking about it number {n}")
    assert len(ch.sent) == 1
    await say(ch, KAZ, "the final boss is so bad though"); assert len(ch.sent) == 2
    # under the cutoff: never, however much room there is
    ch = Channel(2); interest["v"] = 5
    for n in range(12): await say(ch, VEX, f"still thinking about it number {n}")
    assert ch.sent == []; interest["v"] = 6

    # someone posts during the pause: that chance is gone, the newer post gets its own
    bot.PAUSE_SECONDS = 0.3; ch = Channel(3); bot.STYLE = STYLES["loud"]; calls.clear()
    first = asyncio.create_task(say(ch, VEX, "who wants to play chess tonight")); await asyncio.sleep(0.1)
    await say(ch, KAZ, "movie night sounds way better honestly"); await first
    assert len(ch.sent) == 1 and calls == ["read", "read", "reply"], calls
    # Doumi answering first counts too
    ch = Channel(4); first = asyncio.create_task(say(ch, VEX, "who wants to play chess tonight")); await asyncio.sleep(0.1)
    await say(ch, DOUMI, "Me! I'm so good at chess!"); await first
    assert ch.sent == []
    # someone calling her during the pause isn't kept waiting for it
    bot.PAUSE_SECONDS = 30; ch = Channel(5); start = time.monotonic()
    first = asyncio.create_task(say(ch, VEX, "who wants to play chess tonight")); await asyncio.sleep(0.1)
    await say(ch, KAZ, "gomi are you there"); await asyncio.wait_for(first, 5)
    assert len(ch.sent) == 1 and time.monotonic() - start < 5
    # muted during the pause: nothing
    bot.PAUSE_SECONDS = 0.2; ch = Channel(6)
    first = asyncio.create_task(say(ch, VEX, "who wants to play chess tonight")); await asyncio.sleep(0.05)
    bot.muted_until[6] = time.monotonic() + 60; await first
    assert ch.sent == []

    # for someone else: an @, a reply, a bot's name, a few words
    bot.PAUSE_SECONDS = 0; ch = Channel(7)
    await say(ch, DOUMI, "good morning everyone here")
    for text, more in [("<@6> are we still on for tonight", {"mentions": [KAZ]}), ("doumi can i run this on my pc", {}),
                       ("no way that is actually true", {"reference": NS(resolved=NS(author=KAZ))}), ("ok im here", {})]:
        await say(ch, VEX, text, **more); assert ch.sent == [], text
    await say(ch, VEX, "man i really want a new gpu"); assert len(ch.sent) == 1

    # the next post answers what she said: she replies at once, however soon; otherwise it's read as usual
    bot.PAUSE_SECONDS = 30; answer["v"] = "yes"; calls.clear()
    await asyncio.wait_for(say(ch, VEX, "nah you would just break it anyway"), 5)
    assert len(ch.sent) == 2 and calls == ["answer", "reply"], calls
    answer["v"] = "no"; calls.clear()
    await say(ch, VEX, "anyway the soup is lava now"); assert len(ch.sent) == 2 and calls == ["answer", "read"], calls
    calls.clear(); await say(ch, KAZ, "what soup are you making today"); assert calls == ["read"]
    print("FLOW TESTS PASSED")
asyncio.run(main())
