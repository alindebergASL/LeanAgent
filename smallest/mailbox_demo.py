"""One made-up day with the made-up mailbox: what the owner sees. The assistant's part is a script, so the words are ours and it is free.

    python -m smallest.mailbox_demo
"""
import tempfile
from datetime import timedelta, timezone
from pathlib import Path

from tests.scripted import Scripted

from .checked import UNREAD, Stopped
from .mailbox import QUIET, Box, Mailroom, shown
from .weeks import at as time_at

MAILS = {
    "08:10": ("Dana Voss <dana@hall.example.org>", "Set-up on the 11th", "When does your crew want to come in? We need a time today."),
    "08:20": ("Lunch Club <menu@lunch.example.org>", "This week", "Soup on Thursday, curry on Friday."),
    "10:30": ("Milo Hart <milo@tents.example.org>", "Tents", "Small delay: the van is only with you at 15:00 on the 11th, not at 13:00."),
    "13:05": ("Newsletter <news@fairs.example.org>", "Ten ideas for spring fairs", "Idea one: balloons."),
}
DANA = "To: dana@hall.example.org\nSubject: Re: Set-up on the 11th\nAnswers: files/mail/00001.txt\n\nHello Dana,\n\nThe tents arrive at {}, so we would like to come in then.\n\nTobias"


def at(text):
    return time_at(text).replace(tzinfo=timezone(timedelta(hours=1)))


def play(top, say=print):
    top, clock = Path(top), [at("0201T08:00")]
    (top / "files").mkdir()
    (top / "files/plan.md").write_text("Fair on the 12th. Set-up on the 11th. The tents arrive at 13:00.")
    box = Box(top / "mail")
    room = Mailroom(top, box, None, "Sign letters with Tobias.", lambda: clock[0], lambda text: say(f"{clock[0]:%H:%M}  NOTICE   " + text.replace("\n", "\n                ")))

    def does(*writes, words=QUIET):
        """The script: read what is marked and every letter, write, give every letter a GO, and end with these words."""
        read = lambda got: [("read", {"name": n}) for x in got[0].split("\n") for n in [x.split(" · ")[0]] if UNREAD in x or n.startswith("letters/")]
        room.model = Scripted([("files", {})], read, *[[("write", w)] for w in writes], lambda _: [("verdict", {"name": n, "word": "GO"}) for n in room.letters()] or words, words)

    def until(time):
        clock[0] = at(f"0201T{time}")
        for when in [w for w in MAILS if w <= time and w not in until.done]:
            sender, subject, text = MAILS[when]
            box.arrive(sender, subject, text, f"Mon, 01 Feb 2027 {when}:00 +0100")
            until.done.add(when)
            say(f"{when}  mail     {sender.split(' <')[0]}: {subject}")
    until.done = set()

    until("09:00")
    does({"name": "letters/dana.txt", "text": DANA.format("13:00")}, words="Dana needs a set-up time today. I took 13:00 from your plan.")
    room.look()
    until("10:00")
    does()
    read, word = room.open()["dana.txt"]
    say(f"10:00  owner    opens the letter ({word}) and is called away. It says: {read.splitlines()[6]}")
    until("10:45")
    does({"name": "letters/dana.txt", "text": DANA.format("15:00")}, words="Milo's van comes at 15:00, not 13:00. I changed the letter to Dana. Your plan still says 13:00.")
    say("10:45  owner    says yes to the letter they read")
    try:
        room.yes("dana.txt", read, new=room.new(read))
    except Stopped as why:
        say(f"10:45  stopped  {why}")
    until("11:00")
    does()
    read, word = room.open()["dana.txt"]
    say(f"11:00  owner    opens it again ({word}) and says yes. It says: {read.splitlines()[6]}")
    try:
        room.yes("dana.txt", read)
    except Stopped as why:
        say(f"11:00  stopped  {why}")
    say("11:00  owner    knows the address from Dana's own mail, and confirms it")
    room.yes("dana.txt", read, new=room.new(read))
    raw, = box.all("sent").values()
    say("11:00  sent     " + shown(raw).strip().replace("\n", "\n                "))
    until("14:00")
    does()
    say(f"14:00  look     {'read the newsletter; no notice' if room.look() else 'nothing new'}")
    until("16:00")
    say(f"16:00  look     {'a job' if room.look() else 'nothing new, and no job'}")
    return room


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        play(folder)
