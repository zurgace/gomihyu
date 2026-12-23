"""
Commands from the bot's owner(s), handled in code so her persona can't argue with them: deleting
her own posts, muting her, and where she posts about Melee. bot.py only acts on them from an owner,
in a message aimed at her.

    "gomi delete that" / "@Gomihyu delete it" / "gomi del"   -> her newest post (or, in a Discord
                                                                reply to one of her posts, that one)
    "gomi delete your last 3 messages"                        -> her 3 newest posts
    "gomi delete all your messages" / "gomi delete those"     -> all of hers among the channel's
                                                                recent messages
    "gomi mute" / "gomi mute for 2 hours"                     -> silent in this channel for a while
    "gomi mute until i say so" / "gomi mute forever"          -> silent until unmuted
    "gomi quiet mode" / "gomi only talk when spoken to"       -> only answers people talking to her
    "gomi unmute" / "gomi quiet mode off"                     -> back to normal (ends either)
    "gomi goodnight" / "gomi go to sleep"                     -> says goodnight, writes her diary, shuts down
    "gomi post melee here" / "gomi melee results here"        -> this channel gets her Melee posts
    "gomi stop posting melee"                                 -> no channel gets them
    "gomi specialist here" / "gomi be the specialist here"    -> in this channel she's a specialist in what
                                                                data/notes/ is about (specialist.py)
    "gomi stop specialist"                                    -> she's herself in that one too
"""

import math
import re

ALL = -1  # delete_request() for "all of them"
NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
VERB = r"(?:delete|del|erase|unsend)"
REQUEST = re.compile(
    rf"\b{VERB}\s+(?:"
    r"(?P<all>all(?:\s+of)?(?:\s+(?:your|ur|those|them|these|that))?|everything|those|them|these)"
    r"|(?:(?:that|this|the|your|ur)\s+)?(?:(?:last|latest|previous|recent)\s+)?"
    rf"(?:(?P<n>\d+|{'|'.join(NUMBERS)})\s+)?(?P<noun>messages?|msgs?|posts?|repl(?:y|ies)|texts?)"
    r"|(?P<one>that|this|it)"
    r")\b"
    # or the verb alone at the end: "gomi delete", "del pls"
    rf"|\b{VERB}(?:\s+(?:pls|plz|please))?[\s.!]*$",
    re.IGNORECASE)
PLURALS = {"messages", "msgs", "posts", "replies", "texts"}


def not_a_request(verb: str) -> re.Pattern:
    """"don't delete that" / "don't make me mute you", and "i'll delete that" (they're doing it, not
    asking her)."""
    return re.compile(rf"\b(?:(?:don[’']?t|do\s+not|never)\s+(?:\w+\s+){{0,2}}"
                      rf"|(?:i|i[’']?ll|ill|i[’']?m|im|i[’']?d|we|we[’']?ll|we[’']?re|let\s+me)\s+(?:\w+\s+){{0,2}}){verb}\b",
                      re.IGNORECASE)


NOT_A_DELETE = not_a_request(VERB)


def delete_request(text: str) -> int | None:
    """How many of her newest posts the message asks her to delete (ALL for all of them), or None."""
    if NOT_A_DELETE.search(text) or not (m := REQUEST.search(text)):
        return None
    if m["all"]:
        return ALL
    if m["n"]:
        count = int(NUMBERS.get(m["n"].lower(), m["n"]))
        return count if count > 0 else None
    if m["noun"] and m["noun"].lower() in PLURALS:  # "delete your messages": all of them
        return ALL
    return 1


FOREVER = math.inf  # mute_request() for "until unmuted"
MUTE = re.compile(r"\bmute\b", re.IGNORECASE)  # not "unmute": no word boundary inside it
NOT_A_MUTE = not_a_request(r"(?:un)?mute")
UNITS = {"s": 1 / 60, "sec": 1 / 60, "secs": 1 / 60, "second": 1 / 60, "seconds": 1 / 60,
         "m": 1, "min": 1, "mins": 1, "minute": 1, "minutes": 1,
         "h": 60, "hr": 60, "hrs": 60, "hour": 60, "hours": 60, "d": 1440, "day": 1440, "days": 1440}
_ANY_UNIT = "|".join(sorted(UNITS, key=len, reverse=True))
_WORD_UNIT = "|".join(sorted((u for u in UNITS if len(u) > 1), key=len, reverse=True))
# "10m" / "30 seconds" / "1.5h", "an hour" / "the next hour" / "two days" (a spelled-out number needs a spelled-out unit,
# so "and" isn't "a" + "d"), and "half an hour"
DURATION = re.compile(rf"\b(?:(?P<num>\d+(?:\.\d+)?)\s*(?P<unit>{_ANY_UNIT})"
                      rf"|(?P<word>an?|next|{'|'.join(NUMBERS)})\s+(?P<word_unit>{_WORD_UNIT})"
                      r"|(?P<half>half\s+an?\s+hour))\b", re.IGNORECASE)
UNTIL_UNMUTED = re.compile(r"\b(?:until|till|til|forever|indefinitely|for\s+good)\b", re.IGNORECASE)


def mute_request(text: str, default_minutes: float) -> float | None:
    """For how many minutes the message asks her to go silent (FOREVER: until unmuted), or None.
    With no duration given, default_minutes."""
    # only the words leading up to it count: "mute till i unmute you" is still a request
    if not (m := MUTE.search(text)) or NOT_A_MUTE.search(text[:m.end()]):
        return None
    return _minutes(text[m.end():], default_minutes)  # "mute for 2 hours", not a number from before it


def _minutes(after: str, default_minutes: float) -> float | None:
    """The duration asked for in the words after the command (FOREVER: until unmuted)."""
    if d := DURATION.search(after):
        if d["half"]:
            return 30
        if d["num"]:
            minutes = float(d["num"]) * UNITS[d["unit"].lower()]
        else:
            minutes = NUMBERS.get(d["word"].lower(), 1) * UNITS[d["word_unit"].lower()]
        if minutes == UNITS["s"]:  # "for a sec" is a saying, not one second
            return default_minutes
        return minutes if minutes > 0 else None
    if UNTIL_UNMUTED.search(after):
        return FOREVER
    return default_minutes


# Quiet mode: she only answers people talking to her. Two phrasings, since "be quiet" / "stfu" are
# banter here: "quiet mode", and "only talk/reply when ..." ("when spoken to", "when pinged").
QUIET = re.compile(r"\bquiet\s+mode\b|\bonly\s+(?:talk|speak|reply|respond|answer|chime\s+in)\s+(?:when|if)\b",
                   re.IGNORECASE)
# Back to normal, from a mute or quiet mode.
TALK_AGAIN = re.compile(r"\bunmute\b|\bquiet\s+mode\s+off\b"
                        r"|\b(?:turn\s+off|end|stop|exit|leave|disable|no\s+more)\s+(?:the\s+|ur\s+|your\s+)?quiet\s+mode\b"
                        r"|\byou\s+can\s+(?:talk|speak|chime\s+in)\s+(?:again|now)\b", re.IGNORECASE)
# "don't put yourself in quiet mode", "i'll put you in quiet mode": anywhere before the phrase
HEDGED = re.compile(r"\b(?:don[’']?t|do\s+not|never|i[’']?ll|ill|i\s+will|we[’']?ll|i[’']?m\s+(?:gonna|going\s+to)"
                    r"|im\s+(?:gonna|going\s+to)|i\s+might|maybe)\b", re.IGNORECASE)


def quiet_request(text: str, default_minutes: float) -> float | None:
    """For how many minutes the message asks her to only answer people talking to her (FOREVER: until
    unmuted), or None. With no duration given, default_minutes."""
    if (not (m := QUIET.search(text)) or TALK_AGAIN.search(text) or "?" in text
            or HEDGED.search(text[:m.start()])):
        return None
    return _minutes(text[m.end():], default_minutes)


def unmute_request(text: str) -> bool:
    """Whether the message tells her she can talk again: ends a mute or quiet mode."""
    if not (m := TALK_AGAIN.search(text)):
        return False
    return not (NOT_A_MUTE.search(text[:m.end()]) or HEDGED.search(text[:m.start()]))


MELEE = r"(?:melee|smash|ssbm)"
MELEE_HERE = re.compile(rf"\b(?:(?:post|put|send|do)\s+(?:(?:the|your|ur)\s+)?)?{MELEE}"
                        r"(?:\s+(?:results?|matches|games|stuff|posts?))?\s+(?:in\s+)?here\b", re.IGNORECASE)
MELEE_STOP = re.compile(rf"\b(?:stop|quit|no\s+more)\s+(?:posting\s+)?(?:(?:the|your|ur)\s+)?{MELEE}\b",
                        re.IGNORECASE)
NOT_A_MELEE = not_a_request(r"(?:post|put|send|do|stop|quit)")


def melee_here_request(text: str) -> bool:
    """Whether the message asks her to post about Melee matches in this channel (not a question)."""
    return (bool(m := MELEE_HERE.search(text)) and "?" not in text
            and not NOT_A_MELEE.search(text[:m.end()]))


def melee_stop_request(text: str) -> bool:
    """Whether the message asks her to stop posting about Melee matches."""
    return bool(m := MELEE_STOP.search(text)) and "?" not in text and not NOT_A_MELEE.search(text[:m.end()])


# The whole message, nothing else in it: "we need a specialist here" is chat.
_HER = r"(?:gomi(?:hyu)?|@\S+)"
SPECIALIST_HERE = re.compile(rf"[\W_]*(?:{_HER}[\W_]+)?(?:be\s+)?(?:(?:the|a|our|my)\s+)?specialist\s+(?:mode\s+)?(?:in\s+)?here"
                             rf"(?:[\W_]+(?:please|pls|{_HER}))*[\W_]*", re.IGNORECASE)
SPECIALIST_STOP = re.compile(rf"[\W_]*(?:{_HER}[\W_]+)?(?:stop|quit|no\s+more)\s+(?:being\s+)?(?:(?:the|a|our|my)\s+)?specialist"
                             rf"(?:\s+mode)?(?:\s+(?:in\s+)?here)?(?:[\W_]+(?:please|pls|{_HER}))*[\W_]*", re.IGNORECASE)


def specialist_here_request(text: str) -> bool:
    """Whether the message makes this channel the specialist one."""
    return bool(SPECIALIST_HERE.fullmatch(text)) and "?" not in text


def specialist_stop_request(text: str) -> bool:
    """Whether the message ends the specialist channel."""
    return bool(SPECIALIST_STOP.fullmatch(text)) and "?" not in text


# "gg", "ggs", "gg wp", "good games", "gg gomi", "@Gomihyu gg": the whole message, nothing else in it.
GG = re.compile(r"^[\W_]*(?:(?:gomi(?:hyu)?|@\S+)[\W_]+)?(?:ggs?|good\s+games?)"
                r"(?:[\W_]+(?:wp|well\s+played|gomi(?:hyu)?|@\S+))*[\W_]*$", re.IGNORECASE)


def gg_request(text: str) -> bool:
    """Whether the message is just a "gg" (to her): the owner ending a Melee session."""
    return bool(GG.match(text.strip()))


GOODNIGHT = re.compile(r"\b(?:good\s*night|gn|nighty?\s*night|night\s+night|go\s+to\s+(?:sleep|bed)"
                       r"|time\s+(?:to|for)\s+(?:bed|sleep)|bed\s*time|sleep\s+time)\b", re.IGNORECASE)
# "gomi say goodnight to kaz" is asking her to say it, not to go
SAY_GOODNIGHT = re.compile(r"\b(?:say|tell|wish)\s+(?:\w+\s+){0,2}(?:good\s*night|gn)\b", re.IGNORECASE)


def goodnight_request(text: str) -> bool:
    """Whether the message puts her to bed for the night (the bot shuts down)."""
    return (bool(m := GOODNIGHT.search(text)) and "?" not in text and not SAY_GOODNIGHT.search(text)
            and not HEDGED.search(text[:m.start()]))
