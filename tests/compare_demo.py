"""Runs the market demo on many inputs and compares it with a separate model, written from SPEC.md.
Usage, inside the container: python3 -I compare_demo.py PATH_TO_MARKET_DEMO"""
import os, random, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

demo = sys.argv[1]
USAGE = "error: expected YES_PRICE NO_PRICE QUANTITY yes|no; prices 1..99, sum >= 100, quantity >= 1, each order costs at most 1000\n"

def number(text):
    if not text or any(c not in "0123456789" for c in text):
        return None
    n = int(text)
    return n if n < 2**64 else None

def model(args):
    if len(args) != 4 or args[3] not in ("yes", "no"):
        return USAGE, 2
    yes, no, quantity = map(number, args[:3])
    if None in (yes, no, quantity) or not (1 <= yes <= 99 and 1 <= no <= 99 and yes + no >= 100 and quantity >= 1):
        return USAGE, 2
    if yes * quantity > 1000 or no * quantity > 1000:
        return USAGE, 2
    out = []
    def show(step, a, b, locked, backing, vault):
        assert a[0] + b[0] + locked + backing == vault
        out.append(f"{step}:\n" + "".join(f"account {i}: free={x[0]} yes={x[1]} no={x[2]}\n" for i, x in enumerate((a, b)))
                   + f"locked: {locked}\nbacking: {backing}\nvault: {vault}\n")
    a, b = 1000 - yes * quantity, 1000 - no * quantity
    show("deposits", (1000, 0, 0), (1000, 0, 0), 0, 0, 2000)
    show("orders", (a, 0, 0), (b, 0, 0), (yes + no) * quantity, 0, 2000)
    b += (yes + no - 100) * quantity          # account 1 has the newer order, so it gets what is left over
    pot = 100 * quantity
    for step in ("matched", "resolved"):
        show(step, (a, quantity, 0), (b, 0, quantity), 0, pot, 2000)
    if args[3] == "yes":
        a += pot; last = (0, 0, 0), (0, 0, quantity)
        show("redeemed", (a, 0, 0), (b, 0, quantity), 0, 0, 2000)
    else:
        b += pot; last = (0, quantity, 0), (0, 0, 0)
        show("redeemed", (a, quantity, 0), (b, 0, 0), 0, 0, 2000)
    assert a + b == 2000
    show("withdrawn", *last, 0, 0, 0)
    return "".join(out), 0

random.seed(20261222)
edge = ["", "0", "1", "2", "9", "10", "11", "20", "50", "60", "98", "99", "100", "101", "007", "-1", "+1", "1.0", "abc", " 1", "٣",
        str(2**63), str(2**64 - 1), str(2**64), str(10**30)]
cases = [[], ["60"], ["60", "45", "10"], ["60", "45", "10", "yes", "x"]]
cases += [["60", "45", "10", w] for w in ("yes", "no", "YES", "Yes", "ye", "yess", "", "no ", "maybe")]
valid = [[str(y), str(n), str(q), w] for y in range(1, 100) for n in range(100 - y, 100)
         for q in range(1, 1000 // max(y, n) + 1) for w in ("yes", "no")]
cases += random.sample(valid, 2500)
cases += [[random.choice(edge) for _ in range(3)] + [random.choice(("yes", "no", "x"))] for _ in range(1500)]
cases += [[str(random.randrange(1, 100)), str(random.randrange(1, 100)), str(random.randrange(0, 25)), random.choice(("yes", "no"))] for _ in range(1000)]

bad = good = 0
with ThreadPoolExecutor(os.cpu_count()) as pool:
    runs = pool.map(lambda args: subprocess.run([demo, *args], capture_output=True, timeout=60), cases)
for args, run in zip(cases, runs):
    text, status = model(args)
    good += status == 0
    if (run.stdout, run.returncode, run.stderr) != (text.encode(), status, b""):
        bad += 1
        if bad <= 3:
            print("DIFFERENT", args, run.returncode, run.stdout[:400], run.stderr[:200])
full = subprocess.run(f"{demo} 60 45 10 yes > /dev/full", shell=True).returncode
print(f"{len(cases)} inputs ({good} whole markets, of {len(valid)} possible), {bad} different; write to a full device exits {full} (expected 1)")
sys.exit(bool(bad) or full != 1)
