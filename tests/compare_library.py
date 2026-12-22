"""Runs the compiled library, through //replay, and compares every step with a model written from SPEC.md.
Usage, inside the container:
    python3 -I compare_library.py PATH_TO_REPLAY
    python3 -I compare_library.py --must-differ PATH...    builds with a planted bug: each has to be noticed
The model here is its own: it doesn't use contract_model.py."""
import collections, multiprocessing, pathlib, random, subprocess, sys, time

SEED = 20261222
MARKETS = 3000
MUTANT_MARKETS = 500
U64 = 2**64 - 1
BOOK = 1048576  # orders, open or closed, that a market can hold
HUGE = 2**62    # "near the u64 limit" in the coverage counts

# Every error that SPEC.md lists for each operation. All of them can be reached.
ERRORS = {
    "deposit": ["NoSuchAccount", "VaultFull"],
    "withdraw": ["NoSuchAccount", "InsufficientFunds"],
    "place": ["AlreadyResolved", "NoSuchAccount", "BadPrice", "BadQuantity", "BookFull", "InsufficientFunds"],
    "cancel": ["NoSuchOrder", "OrderClosed"],
    "match": ["AlreadyResolved", "NoSuchOrder", "WrongSide", "PricesTooLow", "BadQuantity"],
    "resolve": ["AlreadyResolved"],
    "redeem": ["NotResolved", "NoSuchAccount", "NothingToRedeem"],
}
CASES = ["partial fill", "full fill", "self-trade", "cancel before resolution", "cancel after resolution",
         "cancel twice", "redeem twice", "cancel after a full fill", "deposit near u64", "withdraw near u64",
         "place cost near u64", "price*quantity over u64", "refund near u64", "payout near u64"]


class Model:
    """SPEC.md as Python. Each operation checks in the listed order, then changes state."""

    def __init__(self, count, seen):
        self.accounts = [{"free": 0, "yes": 0, "no": 0} for _ in range(count)]
        self.orders = []
        self.outcome = None
        self.backing = 0
        self.vault = 0
        self.seen = seen
        self.canceled, self.filled, self.redeemed = set(), set(), set()

    def deposit(self, who, amount):
        if who >= len(self.accounts):
            return "err NoSuchAccount"
        if self.vault + amount > U64:
            return "err VaultFull"
        self.accounts[who]["free"] += amount
        self.vault += amount
        if amount >= HUGE:
            self.seen["deposit near u64"] += 1
        return "ok"

    def withdraw(self, who, amount):
        if who >= len(self.accounts):
            return "err NoSuchAccount"
        if self.accounts[who]["free"] < amount:
            return "err InsufficientFunds"
        self.accounts[who]["free"] -= amount
        self.vault -= amount
        if amount >= HUGE:
            self.seen["withdraw near u64"] += 1
        return "ok"

    def place(self, who, side, price, quantity):
        if self.outcome:
            return "err AlreadyResolved"
        if who >= len(self.accounts):
            return "err NoSuchAccount"
        if not 1 <= price <= 99:
            return "err BadPrice"
        if quantity == 0:
            return "err BadQuantity"
        if len(self.orders) >= BOOK:
            return "err BookFull"
        cost = price * quantity
        if cost > U64:
            self.seen["price*quantity over u64"] += 1
        if self.accounts[who]["free"] < cost:
            return "err InsufficientFunds"
        self.accounts[who]["free"] -= cost
        self.orders.append({"owner": who, "side": side, "price": price, "remaining": quantity})
        if cost >= HUGE:
            self.seen["place cost near u64"] += 1
        return f"ok {len(self.orders) - 1}"

    def cancel(self, id):
        if id >= len(self.orders):
            return "err NoSuchOrder"
        order = self.orders[id]
        if order["remaining"] == 0:
            if id in self.canceled:
                self.seen["cancel twice"] += 1
            if id in self.filled:
                self.seen["cancel after a full fill"] += 1
            return "err OrderClosed"
        self.accounts[order["owner"]]["free"] += order["price"] * order["remaining"]
        order["remaining"] = 0
        self.canceled.add(id)
        self.seen["cancel after resolution" if self.outcome else "cancel before resolution"] += 1
        return "ok"

    def match(self, yes_id, no_id, fill):
        if self.outcome:
            return "err AlreadyResolved"
        if yes_id >= len(self.orders) or no_id >= len(self.orders):
            return "err NoSuchOrder"
        yes, no = self.orders[yes_id], self.orders[no_id]
        if yes["side"] != "yes" or no["side"] != "no":
            return "err WrongSide"
        if yes["price"] + no["price"] < 100:
            return "err PricesTooLow"
        if fill == 0 or fill > yes["remaining"] or fill > no["remaining"]:
            return "err BadQuantity"
        refund = (yes["price"] + no["price"] - 100) * fill
        for id, order in ((yes_id, yes), (no_id, no)):
            order["remaining"] -= fill
            if order["remaining"] == 0:
                self.filled.add(id)
        self.accounts[yes["owner"]]["yes"] += fill
        self.accounts[no["owner"]]["no"] += fill
        newer = self.orders[max(yes_id, no_id)]
        self.accounts[newer["owner"]]["free"] += refund
        self.backing += 100 * fill
        self.seen["partial fill" if yes["remaining"] or no["remaining"] else "full fill"] += 1
        if yes["owner"] == no["owner"]:
            self.seen["self-trade"] += 1
        if refund >= HUGE:
            self.seen["refund near u64"] += 1
        return f"ok {refund}"

    def resolve(self, winner):
        if self.outcome:
            return "err AlreadyResolved"
        self.outcome = winner
        return "ok"

    def redeem(self, who):
        if not self.outcome:
            return "err NotResolved"
        if who >= len(self.accounts):
            return "err NoSuchAccount"
        account = self.accounts[who]
        if account[self.outcome] == 0:
            if who in self.redeemed:
                self.seen["redeem twice"] += 1
            return "err NothingToRedeem"
        paid = 100 * account[self.outcome]
        account["free"] += paid
        account["yes"] = account["no"] = 0
        self.backing -= paid
        self.redeemed.add(who)
        if paid >= HUGE:
            self.seen["payout near u64"] += 1
        return f"ok {paid}"

    def show_account(self, who):
        if who >= len(self.accounts):
            return f"account {who} none"
        a = self.accounts[who]
        return f"account {who} free={a['free']} yes={a['yes']} no={a['no']}"

    def show_order(self, id):
        if id >= len(self.orders):
            return f"order {id} none"
        o = self.orders[id]
        return f"order {id} owner={o['owner']} side={o['side']} price={o['price']} remaining={o['remaining']}"

    def show_order_and_owner(self, id):
        if id >= len(self.orders):
            return self.show_order(id)
        return f"{self.show_order(id)} | {self.show_account(self.orders[id]['owner'])}"

    def totals(self):
        return f"outcome={self.outcome or 'none'} backing={self.backing} vault={self.vault}"

    def step(self, op):
        """Applies one operation, a tuple, and returns (result, the line that //replay should print)."""
        name, *args = op
        result = getattr(self, name)(*args)
        if name in ("deposit", "withdraw", "redeem"):
            shown = [self.show_account(args[0])]
        elif name == "place":
            shown = [self.show_account(args[0])]
            if result.startswith("ok"):
                shown.append(self.show_order(int(result.split()[1])))
        elif name == "cancel":
            shown = [self.show_order_and_owner(args[0])]
        elif name == "match":
            shown = [self.show_order_and_owner(args[0]), self.show_order_and_owner(args[1])]
        else:
            shown = []
        return result, " | ".join([result, *shown, self.totals()])

    def final(self):
        return ([self.show_account(i) for i in range(len(self.accounts))]
                + [self.show_order(i) for i in range(len(self.orders))] + [self.totals()])


class Run:
    """One market: feeds operations to the model and keeps the input and the expected output."""

    def __init__(self, count):
        self.results = collections.Counter()
        self.seen = collections.Counter()
        self.model = Model(count, self.seen)
        self.input = [f"new {count}"]
        self.expected = []

    def do(self, *op):
        result, line = self.model.step(op)
        self.results[op[0], result if result.startswith("err") else "ok"] += 1
        self.input.append(" ".join(map(str, op)))
        self.expected.append(line)


def pick(rng, table):
    return rng.choices(list(table), weights=table.values())[0]


def random_market(index):
    """A short market. The model's state guides the choice, so that most operations get far."""
    rng = random.Random(SEED * 1000003 + index)
    count = pick(rng, {0: 1, 1: 6, 2: 30, 3: 30, 5: 20, 9: 10})
    whale = rng.random() < 0.15
    run = Run(count)
    m = run.model
    length = rng.randint(30, 80)
    resolve_at = rng.randint(length // 3, length + 10)  # past the end: never resolved
    both = ("yes", "no")

    def who():
        if count and rng.random() < 0.9:
            return rng.randrange(count)
        return rng.choice([count, count + 1, U64])

    def amount(limit):
        if whale:
            return rng.choice([U64, U64 - rng.randrange(1000), U64 // 2 + rng.randrange(1000), limit,
                               max(limit - 1, 0), min(limit + 1, U64), rng.randrange(limit + 1), 1, 0])
        return rng.choice([rng.randrange(2000), rng.randrange(20000), limit, min(limit + 1, U64),
                           rng.randrange(limit + 1), 0])

    def some_order():
        open_ids = [i for i, o in enumerate(m.orders) if o["remaining"]]
        if open_ids and rng.random() < 0.65:
            return rng.choice(open_ids)
        if m.orders and rng.random() < 0.85:
            return rng.randrange(len(m.orders))
        return rng.choice([len(m.orders), len(m.orders) + 3, U64])

    if whale and count:
        # Two huge balances and a crossing pair as large as they can pay for, so refunds and payouts near the limit happen.
        a, b = rng.randrange(count), rng.randrange(count)
        p, q = rng.randint(90, 99), rng.randint(90, 99)
        size = U64 // 2 // max(p, q)
        run.do("deposit", a, U64 // 2)
        run.do("deposit", b, U64 // 2)
        if rng.random() < 0.5:
            run.do("place", a, "yes", p, size)
            run.do("place", b, "no", q, size)
            run.do("match", 0, 1, rng.choice([size, size - rng.randrange(1000)]))
        else:
            run.do("place", b, "no", q, size)
            run.do("place", a, "yes", p, size)
            run.do("match", 1, 0, rng.choice([size, size - rng.randrange(1000)]))
        if rng.random() < 0.6:
            run.do("resolve", rng.choice(both))
            run.do("redeem", a)
            run.do("redeem", b)

    for step in range(length):
        if step == resolve_at:
            run.do("resolve", rng.choice(both))
        if m.outcome:
            kind = pick(rng, {"deposit": 6, "withdraw": 10, "place": 10, "cancel": 22, "match": 9,
                              "resolve": 6, "redeem": 35})
        else:
            kind = pick(rng, {"deposit": 16, "withdraw": 9, "place": 34, "cancel": 11, "match": 28, "redeem": 3})
        if count and step < 4 and not m.outcome:
            kind = "deposit"
        if kind == "deposit":
            run.do("deposit", who(), amount(U64 - m.vault))
        elif kind == "withdraw":
            w = who()
            run.do("withdraw", w, amount(m.accounts[w]["free"] if w < count else 100))
        elif kind == "place":
            w = who()
            price = rng.choice([rng.randint(1, 99)] * 6 + [1, 99, rng.randint(40, 70), rng.randint(40, 70)])
            if rng.random() < 0.06:
                price = rng.choice([0, 100, 101, U64])
            free = m.accounts[w]["free"] if w < count else 1000
            most = free // price if 0 < price < 100 else 10
            quantity = rng.choice([rng.randint(1, 20), 10, 10, rng.randint(1, max(most, 1)), rng.randint(1, max(most // 3, 1))])
            if rng.random() < (0.3 if whale else 0.12):
                quantity = rng.choice([0, most, min(most + 1, U64), U64, U64 // 99 + rng.randrange(1000)])
            run.do("place", w, rng.choice(both), price, quantity)
        elif kind == "cancel":
            run.do("cancel", some_order())
        elif kind == "match":
            live = {s: [i for i, o in enumerate(m.orders) if o["side"] == s and o["remaining"]] for s in both}
            if live["yes"] and live["no"] and rng.random() < 0.75:
                y = rng.choice(live["yes"])
                crossing = [n for n in live["no"] if m.orders[y]["price"] + m.orders[n]["price"] >= 100]
                n = rng.choice(crossing if crossing and rng.random() < 0.85 else live["no"])
            else:
                y, n = some_order(), some_order()
                if rng.random() < 0.5 and m.orders:  # two orders that exist, so the later checks are reached
                    y, n = rng.randrange(len(m.orders)), rng.randrange(len(m.orders))
            if rng.random() < 0.08:
                y, n = n, y
            most = min(m.orders[i]["remaining"] if i < len(m.orders) else 5 for i in (y, n))
            fill = rng.choice([most, most, rng.randint(1, max(most, 1)), rng.randint(1, max(most, 1)), 1])
            if rng.random() < 0.07:
                fill = rng.choice([0, min(most + 1, U64), U64])
            run.do("match", y, n, fill)
        elif kind == "resolve":
            run.do("resolve", rng.choice(both))
        else:
            run.do("redeem", who())
    return run


def full_book():
    """One market whose book is filled to the last slot, to reach BookFull."""
    rng = random.Random(SEED)
    run = Run(3)
    do = run.do
    for account in range(3):
        do("deposit", account, 2000000)
    # A few orders that can trade, then one-coin orders up to one short of the limit.
    for i in range(100):
        do("place", i % 3, "yes", 60, 10)
        do("place", (i + i % 2) % 3, "no", 45, 7)
    while len(run.model.orders) < BOOK - 1:
        do("place", 0, "yes", 1, 1)
    do("place", 1, "no", 99, 1)  # the last slot
    for i in range(80):
        do("place", rng.randrange(3), rng.choice(["yes", "no"]), rng.randint(1, 99), rng.choice([1, 5, U64]))
        do("place", 3, "yes", 50, 1)    # NoSuchAccount comes before BookFull
        do("place", 0, "yes", 100, 1)   # so does BadPrice
        do("place", 0, "yes", 50, 0)    # and BadQuantity
        do("cancel", 200 + i)           # a closed order keeps its place
        do("place", 0, "yes", 1, 1)
    for i in range(100):
        do("match", 2 * i, 2 * i + 1, rng.randint(1, 7))
    do("cancel", BOOK - 1)
    do("cancel", BOOK)
    do("resolve", "no")
    do("place", 0, "yes", 1, 1)
    for account in range(3):
        do("redeem", account)
    return run


def check(job):
    """Makes one market, runs it and compares. Returns (counts, cases, difference or None)."""
    index, binary = job
    run = full_book() if index < 0 else random_market(index)
    text = "".join(line + "\n" for line in run.input)
    got = subprocess.run([binary], input=text.encode(), capture_output=True)
    want = run.expected + run.model.final()
    lines = got.stdout.decode().split("\n")[:-1]
    difference = None
    if got.returncode or got.stderr or lines != want:
        name = "full book" if index < 0 else f"market {index}"
        at = next((i for i, (a, b) in enumerate(zip(lines, want)) if a != b), min(len(lines), len(want)))
        where = f"operation {at + 1}: {run.input[at + 1]}" if at < len(run.expected) else "final state"
        difference = (f"{name}, {where}\n  model:   {want[at] if at < len(want) else '(nothing)'}\n"
                      f"  program: {lines[at] if at < len(lines) else '(nothing)'}\n"
                      f"  exit {got.returncode} {got.stderr.decode()[:200]}")
    return run.results, run.seen, difference


def check_bad_input(binary):
    """Each of these must give a message, no output and a non-zero exit."""
    bad = ["", "deposit 0 1\n", "new\n", "new -1\n", "new 1000001\n", "new 2 2\n", "new 2\n\n", "new 2\nmint 0 1\n",
           "new 2\ndeposit 0\n", "new 2\ndeposit 0 1 2\n", "new 2\ndeposit 0 18446744073709551616\n",
           "new 2\ndeposit 0 -1\n", "new 2\nplace 0 maybe 5 5\n", "new 2\ndeposit 0 1\nx\n", b"new 2\n\xff\n"]
    for text in bad:
        got = subprocess.run([binary], input=text if isinstance(text, bytes) else text.encode(), capture_output=True)
        if got.returncode != 2 or got.stdout or not got.stderr.startswith(b"error: "):
            return f"bad input {text!r}: exit {got.returncode}, stderr {got.stderr!r}"
    return len(bad)


def compare(binary):
    start = time.time()
    results, seen = collections.Counter(), collections.Counter()
    differences = []
    full_book_steps = 0
    jobs = [(-1, binary)] + [(i, binary) for i in range(MARKETS)]
    with multiprocessing.Pool() as pool:
        for counts, cases, difference in pool.imap_unordered(check, jobs):
            full_book_steps = max(full_book_steps, sum(counts.values()))
            results += counts
            seen += cases
            if difference:
                differences.append(difference)
    total = sum(results.values())
    varied = total - full_book_steps
    print(f"seed {SEED}: {varied} operations in {MARKETS} random markets, and {full_book_steps} more that fill one book\n")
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
    print(f"differences: {len(differences)} markets")
    for difference in differences[:5]:
        print(difference)
    print(f"time: {time.time() - start:.1f} s")
    good = varied >= 100000 and not (differences or missing or unexpected) and isinstance(refused, int)
    if missing:
        print("seen fewer than 50 times:", missing)
    if unexpected:
        print("results that SPEC.md doesn't list:", unexpected)
    print("PASSED" if good else "FAILED")
    sys.exit(not good)


def must_differ(binaries):
    """These were built from copies of the library, all but "unchanged" with a planted bug."""
    right = True
    for binary in binaries:
        with multiprocessing.Pool() as pool:
            found = [d for _, _, d in pool.map(check, [(i, binary) for i in range(MUTANT_MARKETS)]) if d]
        name = pathlib.Path(binary).parts[-3]
        print(f"{name}: differs from the model in {len(found)} of {MUTANT_MARKETS} markets")
        right &= bool(found) != name.endswith("unchanged")
    print("EVERY PLANTED BUG WAS NOTICED" if right else "SOMETHING IS WRONG, SEE ABOVE")
    sys.exit(not right)


if __name__ == "__main__":
    must_differ(sys.argv[2:]) if sys.argv[1] == "--must-differ" else compare(sys.argv[1])
