"""One correction, from start to finish, with made-up data and a scripted model. Free to run:

    python walkthrough.py
"""
import tempfile
from pathlib import Path

from leanagent import Desk, Refused
from tests.scripted import Scripted


def main():
    with tempfile.TemporaryDirectory() as folder:
        desk = Desk.init(Path(folder) / "desk")
        (desk.folder / "rules.txt").write_text("Never promise a delivery date.")
        owner = desk.memory.memory.owner()
        plan = owner.add("Plan for Acme: 10 units in 2 shipments.").number
        print("The owner saves a plan: 10 units in 2 shipments.")

        [first] = desk.work("Ask the haulier for the trucks Acme's order needs.", Scripted(
            [("find", {"words": "Acme shipments"})], [("open", {"number": plan})],
            [("draft", {"text": "Please book 2 trucks for Acme."})], "Drafted.")).drafts
        show(desk, "The assistant drafts a request.")

        change = owner.add("Plan for Acme: 10 units in 3 shipments.", replaces=[plan]).number
        show(desk, "The owner corrects the plan to 3 shipments.")
        try:
            desk.approve(first)
        except Refused as refused:
            print(f"The owner tries to approve the draft anyway.\n    {refused}")

        [second] = desk.work(f"Bring draft #{first} up to date.", Scripted(
            [("open", {"number": first})], [("open", {"number": change})],
            [("draft", {"text": "Please book 3 trucks for Acme.", "replaces": first})],
            "Updated.")).drafts
        show(desk, "The assistant opens the change and drafts again.")
        print(f"The owner approves it.\n    {desk.approve(second).read_text()}")
        desk.close()


def show(desk, what):
    print(what)
    for number, look in desk.drafts():
        print(f"    #{number} · {look.state}: {look.text}")


if __name__ == "__main__":
    main()
