"""Runs the compiled house, through //house_replay, and compares every step with a model written from HOUSE.md.
Usage, inside the container:
    python3 -I compare_house.py PATH_TO_HOUSE_REPLAY
    python3 -I compare_house.py --must-differ PATH...    builds with a planted bug: each has to be noticed
The model keeps only the bets: every sum is counted again from them, and the promise is checked after each step."""
import collections, multiprocessing, pathlib, random, subprocess, sys, time

SEED = 20261222
HOUSES = 3000
MUTANT_HOUSES = 500
U64 = 2**64 - 1
HUGE = 2**62  # "near the u64 limit" in the coverage counts

# Every error of each operation, in the order of the checks (house/README.md). All of them can be reached.
ERRORS = {
    "place": ["NoSuchMarket", "NotOpen", "TakenFull", "OverLimit"],
    "cash_out": ["NoSuchBet", "BetClosed", "NotOpen", "OverLimit"],
    "resolve": ["NoSuchMarket", "NotOpen"],
    "cancel": ["NoSuchMarket", "NotOpen"],
    "claim": ["NoSuchBet", "BetClosed", "StillOpen", "NothingToClaim"],
}
CASES = ["ended won yes", "ended won no", "ended canceled", "claim on won yes", "claim on won no",
         "claim on canceled", "claim twice", "claim after cash-out", "cash-out above payout", "cash-out of 0",
         "place exactly at the limit", "cash-out exactly at the limit", "paid above taken",
         "place near u64", "cash-out near u64", "claim near u64", "ended with no bets", "stake 0", "payout 0",
         "stake fills u64 exactly", "stake one past u64"]


class Model:
    """HOUSE.md as Python. Each operation checks, then changes state."""

    def __init__(self, limit, count, seen):
        self.limit, self.taken, self.paid = limit, 0, 0
        self.status = ["open"] * count
        self.bets = []
        self.on = [[] for _ in range(count)]  # the ids of the unpaid bets of each market
        self.seen = seen
        self.claimed, self.cashed = set(), set()

    def sums(self, market, bets):
        """yes, no, stakes of these bets."""
        return (sum(b["payout"] for b in bets if b["side"] == "yes"), sum(b["payout"] for b in bets if b["side"] == "no"),
                sum(b["stake"] for b in bets))

    def live(self, market):
        return [self.bets[i] for i in self.on[market]]

    def due(self, status, bets):
        yes, no, stakes = self.sums(None, bets)
        return {"open": max(yes, no, stakes), "won-yes": yes, "won-no": no, "canceled": stakes}[status]

    def at_risk(self, changed=None):
        """The total due; `changed` is (market, its status, its unpaid bets) in place of what is there now."""
        total = 0
        for m, status in enumerate(self.status):
            if changed and changed[0] == m:
                total += self.due(changed[1], changed[2])
            elif self.on[m]:
                total += self.due(status, self.live(m))
        return total

    def place(self, owner, market, side, stake, payout):
        if market >= len(self.status):
            return "err NoSuchMarket"
        if self.status[market] != "open":
            return "err NotOpen"
        if self.limit + self.taken + stake > U64:
            if self.limit + self.taken + stake == U64 + 1:
                self.seen["stake one past u64"] += 1
            return "err TakenFull"
        bet = {"owner": owner, "market": market, "side": side, "stake": stake, "payout": payout, "live": True}
        after = self.paid + self.at_risk((market, "open", self.live(market) + [bet]))
        if after > self.limit + self.taken + stake:
            return "err OverLimit"
        self.bets.append(bet)
        self.on[market].append(len(self.bets) - 1)
        self.taken += stake
        if after == self.limit + self.taken:
            self.seen["place exactly at the limit"] += 1
        if self.limit + self.taken == U64 and stake:
            self.seen["stake fills u64 exactly"] += 1
        if stake == 0:
            self.seen["stake 0"] += 1
        if payout == 0:
            self.seen["payout 0"] += 1
        if stake >= HUGE or payout >= HUGE:
            self.seen["place near u64"] += 1
        return f"ok {len(self.bets) - 1}"

    def close(self, id):
        self.bets[id]["live"] = False
        self.on[self.bets[id]["market"]].remove(id)

    def cash_out(self, id, amount):
        if id >= len(self.bets):
            return "err NoSuchBet"
        bet = self.bets[id]
        if not bet["live"]:
            return "err BetClosed"
        market = bet["market"]
        if self.status[market] != "open":
            return "err NotOpen"
        others = [self.bets[i] for i in self.on[market] if i != id]
        after = self.paid + amount + self.at_risk((market, "open", others))
        if after > self.limit + self.taken:
            return "err OverLimit"
        self.close(id)
        self.paid += amount
        self.cashed.add(id)
        if amount > bet["payout"]:
            self.seen["cash-out above payout"] += 1
        if amount == 0:
            self.seen["cash-out of 0"] += 1
        if after == self.limit + self.taken:
            self.seen["cash-out exactly at the limit"] += 1
        if amount >= HUGE:
            self.seen["cash-out near u64"] += 1
        return "ok"

    def end(self, market, status):
        if market >= len(self.status):
            return "err NoSuchMarket"
        if self.status[market] != "open":
            return "err NotOpen"
        self.status[market] = status
        if not any(b["market"] == market for b in self.bets):
            self.seen["ended with no bets"] += 1
        self.seen["ended " + status.replace("-", " ")] += 1
        return "ok"

    def resolve(self, market, winner):
        return self.end(market, "won-" + winner)

    def cancel(self, market):
        return self.end(market, "canceled")

    def claim(self, id):
        if id >= len(self.bets):
            return "err NoSuchBet"
        bet = self.bets[id]
        if not bet["live"]:
            if id in self.claimed:
                self.seen["claim twice"] += 1
            if id in self.cashed:
                self.seen["claim after cash-out"] += 1
            return "err BetClosed"
        status = self.status[bet["market"]]
        if status == "open":
            return "err StillOpen"
        if status not in ("canceled", "won-" + bet["side"]):
            return "err NothingToClaim"
        amount = bet["stake"] if status == "canceled" else bet["payout"]
        self.close(id)
        self.paid += amount
        self.claimed.add(id)
        self.seen["claim on " + status.replace("-", " ")] += 1
        if self.paid > self.taken:
            self.seen["paid above taken"] += 1
        if amount >= HUGE:
            self.seen["claim near u64"] += 1
        return f"ok {amount}"

    def show_market(self, m):
        if m >= len(self.status):
            return f"market {m} none"
        yes, no, stakes = self.sums(m, self.live(m))
        return f"market {m} yes={yes} no={no} stakes={stakes} status={self.status[m]}"

    def show_bet(self, id):
        if id >= len(self.bets):
            return f"bet {id} none"
        b = self.bets[id]
        return (f"bet {id} owner={b['owner']} market={b['market']} side={b['side']} stake={b['stake']} "
                f"payout={b['payout']} live={'yes' if b['live'] else 'no'}")

    def show_bet_and_market(self, id):
        if id >= len(self.bets):
            return self.show_bet(id)
        return f"{self.show_bet(id)} | {self.show_market(self.bets[id]['market'])}"

    def totals(self):
        return f"limit={self.limit} taken={self.taken} paid={self.paid} at_risk={self.at_risk()}"

    def step(self, op):
        """Applies one operation, a tuple, and returns (result, the line that //house_replay should print)."""
        name, *args = op
        result = getattr(self, name)(*args)
        assert self.paid + self.at_risk() <= self.limit + self.taken <= U64, f"the model broke the promise at {op}"
        if name == "place":
            shown = self.show_bet_and_market(int(result.split()[1])) if result.startswith("ok") else self.show_market(args[1])
        elif name in ("cash_out", "claim"):
            shown = self.show_bet_and_market(args[0])
        else:
            shown = self.show_market(args[0])
        return result, " | ".join([result, shown, self.totals()])

    def final(self):
        return ([self.show_market(i) for i in range(len(self.status))]
                + [self.show_bet(i) for i in range(len(self.bets))] + [self.totals()])


class Run:
    """One house: feeds operations to the model and keeps the input and the expected output."""

    def __init__(self, limit, count):
        self.results = collections.Counter()
        self.seen = collections.Counter()
        self.model = Model(limit, count, self.seen)
        self.input = [f"new {limit} {count}"]
        self.expected = []

    def do(self, *op):
        result, line = self.model.step(op)
        self.results[op[0], result if result.startswith("err") else "ok"] += 1
        self.input.append(" ".join(map(str, op)))
        self.expected.append(line)
        return result


def random_house(index):
    """A short life of one house. The model's state guides the choice, so that most operations get far."""
    rng = random.Random(SEED * 1000003 + index)
    count = rng.choice([0, 1, 2, 2, 3, 3, 5, 8])
    whale = rng.random() < 0.25
    if whale:
        limit = rng.choice([U64, U64 - rng.randrange(1000), U64 // 2, U64 // 3 + rng.randrange(1000), 0])
    else:
        limit = rng.choice([0, 10, 100, 300, 1000, rng.randrange(5000)])
    run = Run(limit, count)
    m = run.model
    both = ("yes", "no")

    def market():
        if count and rng.random() < 0.95:
            return rng.randrange(count)
        return rng.choice([count, count + 1, U64])

    def some_bet():
        live = [i for ids in m.on for i in ids]
        if live and rng.random() < 0.75:
            return rng.choice(live)
        if m.bets and rng.random() < 0.9:
            return rng.randrange(len(m.bets))
        return rng.choice([len(m.bets), len(m.bets) + 3, U64])

    def money():
        if whale:
            return rng.choice([U64, U64 - rng.randrange(1000), U64 // 2 + rng.randrange(1000), U64 // 3,
                               U64 // 4 + rng.randrange(1000), rng.randrange(1000), 0])
        return rng.choice([rng.randrange(50), rng.randrange(300), rng.randrange(1000), 0])

    for _ in range(rng.randint(30, 90)):
        kind = rng.choices(["place", "cash_out", "resolve", "cancel", "claim"], weights=[45, 24, 4, 3, 24])[0]
        if kind == "place":
            i, side, stake, payout = market(), rng.choice(both), money(), money()
            if whale and rng.random() < 0.1:
                # The largest stake that fits in a u64, or one more than that. A payout of 0 asks least of the limit.
                stake = min(max(U64 - m.limit - m.taken + rng.choice([0, 1]), 0), U64)
                payout = rng.choice([0, payout])
            if i < count and m.status[i] == "open" and m.limit + m.taken + stake <= U64 and rng.random() < 0.15:
                # The largest payout that fits, or one more than that.
                rest = m.paid + m.at_risk((i, "open", []))
                yes, no, stakes = m.sums(i, m.live(i))
                payout = m.limit + m.taken + stake - rest - (yes if side == "yes" else no) + rng.choice([0, 0, 1])
                payout = min(max(payout, 0), U64)
            run.do("place", rng.randrange(5), i, side, stake, payout)
        elif kind == "cash_out":
            id, amount = some_bet(), money()
            if id < len(m.bets) and m.bets[id]["live"] and rng.random() < 0.3:
                b = m.bets[id]
                others = [m.bets[i] for i in m.on[b["market"]] if i != id]
                room = m.limit + m.taken - m.paid - m.at_risk((b["market"], m.status[b["market"]], others))
                amount = min(max(room + rng.choice([0, 0, 1, -1]), 0), U64)
            run.do("cash_out", id, amount)
        elif kind == "resolve":
            run.do("resolve", market(), rng.choice(both))
        elif kind == "cancel":
            run.do("cancel", market())
        else:
            run.do("claim", some_bet())
    # End what is left and claim every bet, so that each winner is seen to be paid.
    if whale or rng.random() < 0.5:
        for i in range(count):
            if m.status[i] == "open":
                run.do(*rng.choice([("resolve", i, "yes"), ("resolve", i, "no"), ("cancel", i)]))
        for id in [i for ids in m.on for i in ids]:
            result = run.do("claim", id)
            assert result.startswith("ok") or result == "err NothingToClaim", result
    return run


def check(job):
    """Makes one house, runs it and compares. Returns (counts, cases, difference or None)."""
    index, binary = job
    run = random_house(index)
    text = "".join(line + "\n" for line in run.input)
    got = subprocess.run([binary], input=text.encode(), capture_output=True)
    want = run.expected + run.model.final()
    lines = got.stdout.decode().split("\n")[:-1]
    difference = None
    if got.returncode or got.stderr or lines != want:
        at = next((i for i, (a, b) in enumerate(zip(lines, want)) if a != b), min(len(lines), len(want)))
        where = f"operation {at + 1}: {run.input[at + 1]}" if at < len(run.expected) else "final state"
        difference = (f"house {index}, {run.input[0]}, {where}\n  model:   {want[at] if at < len(want) else '(nothing)'}\n"
                      f"  program: {lines[at] if at < len(lines) else '(nothing)'}\n"
                      f"  exit {got.returncode} {got.stderr.decode()[:200]}")
    return run.results, run.seen, difference


def check_bad_input(binary):
    """Each of these must give a message, no output and a non-zero exit."""
    bad = ["", "claim 0\n", "new\n", "new 5\n", "new -1 2\n", "new 5 1000001\n", "new 5 2 2\n", "new 5 2\n\n",
           "new 5 2\nmint 0\n", "new 5 2\nclaim\n", "new 5 2\nclaim 0 1\n", "new 5 2\ncash_out 0 18446744073709551616\n",
           "new 5 2\nplace 0 0 maybe 5 5\n", "new 5 2\ncancel 0\nx\n", b"new 5 2\n\xff\n"]
    for text in bad:
        got = subprocess.run([binary], input=text if isinstance(text, bytes) else text.encode(), capture_output=True)
        if got.returncode != 2 or got.stdout or not got.stderr.startswith(b"error: "):
            return f"bad input {text!r}: exit {got.returncode}, stderr {got.stderr!r}"
    return len(bad)


def compare(binary):
    start = time.time()
    results, seen = collections.Counter(), collections.Counter()
    differences = []
    with multiprocessing.Pool() as pool:
        for counts, cases, difference in pool.imap_unordered(check, [(i, binary) for i in range(HOUSES)]):
            results += counts
            seen += cases
            if difference:
                differences.append(difference)
    total = sum(results.values())
    print(f"seed {SEED}: {total} operations in {HOUSES} random houses\n")
    missing = []
    for name, errors in ERRORS.items():
        wanted = ["ok"] + ["err " + e for e in errors]
        print(f"{name:9}{sum(results[name, r] for r in wanted):>9}   "
              + ", ".join(f"{r.removeprefix('err ')} {results[name, r]}" for r in wanted))
        missing += [f"{name} {r}" for r in wanted if results[name, r] < 50]
    print()
    for case in CASES:
        print(f"{seen[case]:>9}  {case}")
    missing += [case for case in CASES if seen[case] < 50]
    unexpected = [key for key in results if key[1] != "ok" and key[1][4:] not in ERRORS[key[0]]]
    refused = check_bad_input(binary)
    print(f"\nbad inputs refused: {refused}")
    print(f"differences: {len(differences)} houses")
    for difference in differences[:5]:
        print(difference)
    print(f"time: {time.time() - start:.1f} s")
    good = total >= 100000 and not (differences or missing or unexpected) and isinstance(refused, int)
    if missing:
        print("seen fewer than 50 times:", missing)
    if unexpected:
        print("results that the model doesn't list:", unexpected)
    print("PASSED" if good else "FAILED")
    sys.exit(not good)


def must_differ(binaries):
    """These were built from copies of the house with a planted bug."""
    right = True
    for binary in binaries:
        with multiprocessing.Pool() as pool:
            found = [d for _, _, d in pool.map(check, [(i, binary) for i in range(MUTANT_HOUSES)]) if d]
        name = pathlib.Path(binary).parts[-3]
        print(f"{name}: differs from the model in {len(found)} of {MUTANT_HOUSES} houses")
        right &= bool(found)
    print("EVERY PLANTED BUG WAS NOTICED" if right else "SOMETHING IS WRONG, SEE ABOVE")
    sys.exit(not right)


if __name__ == "__main__":
    must_differ(sys.argv[2:]) if sys.argv[1] == "--must-differ" else compare(sys.argv[1])
