"""Do saved programs still give the right answer when they are run again later? Free, made-up data.

    python -m experiments.saved_programs

Three programs answer "how much do we owe Northfield, and how much of that is overdue?":
  as written   the one Claude Opus 5.6 wrote for this in the real run of 24 Dec 2026, word for word, saved as it was
  general      the same sums with the supplier and the day as inputs, and no fact in the code
  careful      that one, which also prints every entry about the supplier that it could not read
Each is saved in one job and run in a later one, after one thing has happened in between. What is right is worked
out here from the figures, not from the texts.
"""
import random
import re
import tempfile
from datetime import date, timedelta
from pathlib import Path

from leanagent import Desk
from leanagent.code import Code
from tests.scripted import Scripted

TODAY, LATER = date(2026, 12, 24), date(2027, 1, 25)
AS_WRITTEN = (Path(__file__).parent / "saved_program_as_written.txt").read_text()

GENERAL = '''PROGRAM: what we owe a supplier and how much of it is overdue. Takes supplier, and today as (year, month, day).
import re
from datetime import datetime, date
due, credit, paid, unread = {}, {}, set(), []
for n in dict.fromkeys(re.findall(r"^#(\\d+) · .* · current$", find(supplier), re.M)):
    t = " ".join(x[2:] for x in entry(int(n)).split("\\n\\nAround it:")[0].split("\\n") if x.startswith("| "))
    if supplier not in t or t.startswith("DRAFT"): continue
    bill = re.fullmatch(r"Invoice (\\S+) from .*?, dated .*?: ([\\d.,]+) euros, due (.*)\\.", t)
    less = re.fullmatch(r".* gave us a credit of ([\\d.,]+) euros on ([A-Z]+-\\d+).*", t)
    done = re.fullmatch(r"Paid (\\S+) to .* on .*\\.", t)
    if bill: due[bill[1]] = float(bill[2].replace(",", "")), datetime.strptime(bill[3], "%d %B %Y").date()
    elif less: credit[less[2]] = credit.get(less[2], 0) + float(less[1].replace(",", ""))
    elif done: paid.add(done[1])
    else: unread.append((n, t))
left = {k: (round(x - credit.get(k, 0), 2), d) for k, (x, d) in due.items() if k not in paid}
print("%.2f %.2f" % (sum(x for x, _ in left.values()), sum(x for x, d in left.values() if d < date(*today))))
'''
CAREFUL = GENERAL + 'for n, t in unread: print("NOT READ", n, t)\n'


class Books:
    """The entries, and beside them the figures they stand for."""

    def __init__(self, owner):
        self.owner, self.bills, self.today, self.supplier = owner, {}, TODAY, "Northfield"
        rng = random.Random(8)
        for who, short, count in (("Northfield", "NF", 23), ("Tarn Valley", "TV", 16), ("Osric Paper", "OP", 14)):
            for i in range(count):
                self.bill(who, f"{short}-{2201 + i}", TODAY - timedelta(days=rng.randrange(10, 110)),
                          rng.randrange(9000, 160000) / 100)
        for ref in ("NF-2203", "NF-2204", "NF-2212", "TV-2202", "OP-2205"):
            self.pay(ref)
        owner.add("Northfield gave us a credit of 60.00 euros on NF-2208, for damaged boxes.")
        self.bills["NF-2208"][1] -= 60

    def bill(self, who, ref, when, euros, words=None):
        due = when + timedelta(days=30)
        day = lambda d: f"{d.day} {d:%B %Y}"
        words = words or "Invoice {ref} from {who}, dated {when}: {euros:,.2f} euros, due {due}."
        n = self.owner.add(words.format(ref=ref, who=who, when=day(when), euros=euros, due=day(due))).number
        self.bills[ref] = [who, euros, due, n, when]
        return n

    def pay(self, ref):
        self.bills[ref][1] = 0
        return self.owner.add(f"Paid {ref} to {self.bills[ref][0]} on 20 December 2026.").number

    def right(self):
        mine = [(x, due) for who, x, due, *_ in self.bills.values() if who == self.supplier]
        return f"{sum(x for x, _ in mine):.2f} {sum(x for x, due in mine if due < self.today):.2f}"


# What happens in between. Each gives the number of the entry that a program has to take in, if there is one.
def nothing(b): pass
def a_month(b): b.today = LATER
def other_supplier(b): b.supplier = "Tarn Valley"
def new_bill(b): return b.bill("Northfield", "NF-2301", date(2026, 12, 1), 500)
def payment(b): return b.pay("NF-2208")


def corrected(b):
    who, euros, due, n, when = b.bills["NF-2210"]
    b.owner.add(f"Invoice NF-2210 from Northfield, dated {when.day} {when:%B %Y}: {euros - 100:,.2f} euros, "
                f"due {due.day} {due:%B %Y}.", [n])
    b.bills["NF-2210"][1] -= 100


def credit(b):
    b.bills["NF-2211"][1] -= 75
    return b.owner.add("Northfield gave us a credit of 75.00 euros on NF-2211, for late delivery.").number


def credit_taken_back(b):
    [n] = [c.number for c in b.owner.find("credit damaged boxes") if "credit" in c.text]
    b.owner.withdraw(n)
    b.bills["NF-2208"][1] += 60


def other_words(b):
    return b.bill("Northfield", "NF-2301", date(2026, 12, 1), 500, "{who} billed us EUR {euros:.2f} ({ref}), payable by {due}.")


def part_paid(b):
    b.bills["NF-2211"][1] -= 50
    return b.owner.add("Paid 50.00 euros of NF-2211 to Northfield on 21 December 2026.").number


def other_name(b):
    return b.bill("Northfield", "NF-2301", date(2026, 12, 1), 500, "Invoice {ref} from NFD Supplies, dated {when}: {euros:,.2f} "
                  "euros, due {due}.") and b.owner.add("From December on, NF invoices come from NFD Supplies.").number


CASES = {"nothing": nothing, "a month goes by": a_month, "asked about another supplier": other_supplier,
         "a new invoice, worded as before": new_bill, "an amount is corrected": corrected, "an invoice is paid": payment,
         "a new credit": credit, "the old credit is taken back": credit_taken_back,
         "an invoice in other words": other_words, "an invoice is partly paid": part_paid,
         "the supplier bills under another name": other_name}


def outcome(program, happens, code):
    with tempfile.TemporaryDirectory() as folder:
        desk = Desk.init(Path(folder) / "desk")
        books = Books(desk.memory.memory.owner())
        model = Scripted([("add", {"text": program, "uses": []})], "Done.")
        desk.work("How much do we owe Northfield?", model, TODAY.isoformat())
        n = re.search(r"#(\d+)", model.results[0])[1]
        changed = happens(books)
        inputs = f"supplier = {books.supplier!r}\ntoday = {(books.today.year, books.today.month, books.today.day)}\n"
        model = Scripted([("code", {"program": f"{inputs}exec(saved({n}))"})], "Done.")
        desk.work("How much do we owe them now?", model, books.today.isoformat(), code=code)
        desk.close()
        printed = model.results[0].split("\nIt ran this saved program:")[0]
        if f"| {books.right()}" in printed.split("\n"):
            return "right"
        if "Not done" in printed:
            return "stops with an error"
        if changed and re.search(rf"NOT READ {changed}\b", printed):
            return "wrong, and says what it left out"
        return "WRONG, says nothing" if program != AS_WRITTEN or not changed or str(changed) not in printed \
            else "WRONG, but the entry is somewhere in what it prints"


def main():
    with Code() as code:
        for case, happens in CASES.items():
            print(case)
            for name, program in (("as written", AS_WRITTEN), ("general", GENERAL), ("careful", CAREFUL)):
                print(f"    {name:12}{outcome(program, happens, code)}")


if __name__ == "__main__":
    main()
