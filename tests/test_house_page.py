"""Checks the rules on docs/index.html against the model of HOUSE.md in compare_house.py, on random operations,
with the proved rules and with the careless ones (no limit check on the cash-out).
Needs Python and Node. Usage: python3 tests/test_house_page.py"""
import collections, json, pathlib, re, subprocess, sys, time

sys.dont_write_bytecode = True
import compare_house as house

HOUSES = 2000
MUTANT_HOUSES = 300
root = pathlib.Path(__file__).resolve().parent.parent
page = (root / "docs/index.html").read_text(encoding="utf-8")
rules = re.search(r'<script id="rules">(.*?)</script>', page, re.S).group(1)
assert not re.search(r"\b(document|window)\b", rules), "the rules use the DOM"

# The page's largest number stands where the program has the largest u64.
MOST = int(re.search(r"^const MOST = (\d+);", rules, re.M).group(1))
house.U64, house.HUGE = MOST, MOST // 2
assert MOST * 10**5 < 2**53


class Careless(house.Model):
    """The model without the limit check on the cash-out. step is repeated here without the promise."""

    def cash_out(self, id, amount):
        if id >= len(self.bets):
            return "err NoSuchBet"
        bet = self.bets[id]
        if not bet["live"]:
            return "err BetClosed"
        if self.status[bet["market"]] != "open":
            return "err NotOpen"
        self.close(id)
        self.paid += amount
        self.cashed.add(id)
        return "ok"

    def step(self, op):
        name, *args = op
        result = getattr(self, name)(*args)
        if self.paid + self.at_risk() > self.limit + self.taken:
            self.seen["over the limit"] += 1
        if name == "place":
            shown = self.show_bet_and_market(int(result.split()[1])) if result.startswith("ok") else self.show_market(args[1])
        elif name in ("cash_out", "claim"):
            shown = self.show_bet_and_market(args[0])
        else:
            shown = self.show_market(args[0])
        return result, " | ".join([result, shown, self.totals()])


# Runs the same input lines as compare_house.py gives the program, and writes the same output lines.
RUN = """
function lines(input, careless) {
  const num = x => /^\\d+$/.test(x) ? Number(x) : x;
  const [, limit, count] = input[0].split(" ").map(num);
  let h = house(limit, count);
  const market = m => m >= h.markets.length ? `market ${m} none`
    : (s => `market ${m} yes=${s.yes} no=${s.no} stakes=${s.stakes} status=${h.markets[m]}`)(sums(h, m));
  const bet = id => { const b = h.bets[id]; return b
    ? `bet ${id} owner=${b.owner} market=${b.market} side=${b.side} stake=${b.stake} payout=${b.payout} live=${b.live ? "yes" : "no"}`
    : `bet ${id} none`; };
  const both = id => h.bets[id] ? `${bet(id)} | ${market(h.bets[id].market)}` : bet(id);
  const totals = () => `limit=${h.limit} taken=${h.taken} paid=${h.paid} at_risk=${atRisk(h)}`;
  const out = input.slice(1).map(line => {
    const [op, ...a] = line.split(" ").map(num);
    const r = op === "place" ? place(h, ...a) : op === "cash_out" ? cashOut(h, a[0], a[1], careless)
      : op === "resolve" ? resolve(h, ...a) : op === "cancel" ? cancel(h, ...a) : claim(h, ...a);
    if (r.state) h = r.state;
    const result = r.err ? "err " + r.err : op === "place" ? "ok " + r.id : op === "claim" ? "ok " + r.amount : "ok";
    const shown = op === "place" ? (r.err ? market(a[1]) : both(r.id)) : op === "cash_out" || op === "claim" ? both(a[0]) : market(a[0]);
    return [result, shown, totals()].join(" | ");
  });
  return [...out, ...h.markets.map((_, i) => market(i)), ...h.bets.map((_, i) => bet(i)), totals()];
}
const jobs = JSON.parse(require("fs").readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(jobs.map(([input, careless]) => lines(input, careless))));
"""


def node(source, code, data=None):
    run = subprocess.run(["node", "-e", source + code], input=None if data is None else json.dumps(data),
                         capture_output=True, text=True, check=True)
    return json.loads(run.stdout)


def houses(model, count):
    """compare_house's random houses, with `model` as the truth."""
    real, house.Model = house.Model, model
    try:
        return [house.random_house(i) for i in range(count)]
    finally:
        house.Model = real


def differences(source, runs, careless):
    got = node(source, RUN, [[r.input, careless] for r in runs])
    return sum(lines != r.expected + r.model.final() for lines, r in zip(got, runs))


start = time.time()
made = {}
for careless, model in ((False, house.Model), (True, Careless)):
    name = "careless" if careless else "proved"
    made[careless] = runs = houses(model, HOUSES)
    results, seen = collections.Counter(), collections.Counter()
    for r in runs:
        results += r.results
        seen += r.seen
    total = sum(results.values())
    different = differences(rules, runs, careless)
    print(f"{name} rules: {total} random operations in {HOUSES} houses, {different} houses differ from the model")
    missing = []
    for op, errors in house.ERRORS.items():
        wanted = ["ok"] + ["err " + e for e in errors]
        if careless and op == "cash_out":
            wanted.remove("err OverLimit")
            assert not results[op, "err OverLimit"]
        assert {r for o, r in results if o == op} <= set(wanted), op
        missing += [f"{op} {r}" for r in wanted if results[op, r] < 50]
        print(f"  {op:9}" + ", ".join(f"{r.removeprefix('err ')} {results[op, r]}" for r in wanted))
    cases = ["ended won yes", "ended won no", "ended canceled", "claim on won yes", "claim on won no", "claim on canceled"]
    cases += ["over the limit"] if careless else []
    print("  " + ", ".join(f"{c} {seen[c]}" for c in cases))
    missing += [c for c in cases if seen[c] < 50]
    assert total >= 100000 and not different and not missing, (total, different, missing)

# What the program's types refuse, the page's rules refuse, and nothing changes.
BAD = ["-1", "1.5", "NaN", "Infinity", str(MOST + 1), '"5"', "null", "undefined"]
refused = node(rules, f"""
const h = place(house(300, 1), 0, 0, "yes", 5, 10).state, out = [];
for (const x of [{", ".join(BAD)}]) out.push(
  place(h, x, 0, "yes", 1, 1), place(h, 0, x, "yes", 1, 1), place(h, 0, 0, "yes", x, 1), place(h, 0, 0, "yes", 1, x),
  cashOut(h, x, 1), cashOut(h, 0, x), resolve(h, x, "yes"), cancel(h, x), claim(h, x), house(x, 1) || {{ err: "BadNumber" }});
out.push(place(h, 0, 0, "maybe", 1, 1), resolve(h, 0, "maybe"));
process.stdout.write(JSON.stringify(out.map(r => r.err)));
""")
assert set(refused) == {"BadNumber"}, set(refused)
print(f"{len(refused)} bad inputs refused")

# The guided path on the page, against the model: a loss of 379 without the check, 219 with it.
guide, cuts = node(rules, "process.stdout.write(JSON.stringify([GUIDE, CUTS]));")
assert guide[:3] == [["place", "no", 281, 500], ["place", "yes", 500, 1000], ["cash", 0, 160]] and cuts == [0, 1, 2, 3, 5]
for careless, model, loss in ((False, house.Model, 219), (True, Careless, 379)):
    m = model(300, 1, collections.Counter())
    got = [m.step(op)[0] for op in (("place", 0, 0, "no", 281, 500), ("place", 1, 0, "yes", 500, 1000),
                                    ("cash_out", 0, 160), ("resolve", 0, "yes"), ("claim", 1))]
    assert got == ["ok 0", "ok 1", "ok" if careless else "err OverLimit", "ok", "ok 1000"] and m.paid - m.taken == loss, got
    ours = node(rules, f"""const g = play(300, GUIDE, {json.dumps(careless)});
process.stdout.write(JSON.stringify([g.results.map(r => r.err || "ok"), worstLoss(g.h)]));""")
    assert ours == [["ok", "ok", "ok" if careless else "OverLimit", "ok", "ok"], loss], ours
print("guided path: a loss of 219 with the proved rules, 379 without the check, limit 300")

# Planted mistakes: each must be noticed.
MUTANTS = {
    "open market forgets the refunds": ("Math.max(s.yes, s.no, s.stakes)", "Math.max(s.yes, s.no)"),
    "cash-out refused at the limit": ("!careless && !covered(next)", "!careless && worstLoss(next) >= h.limit"),
    "cancel refunds the payout": ('status === "canceled" ? bet.stake : bet.payout', "bet.payout"),
    "errors checked in another order": ('if (!bet.live) return { err: "BetClosed" };\n  if (h.markets', 'if (h.markets'),
}
for name, (good, bad) in MUTANTS.items():
    assert rules.count(good) >= 1, name
    found = differences(rules.replace(good, bad, 1), made[False][:MUTANT_HOUSES], False)
    print(f"planted: {name}: {found} of {MUTANT_HOUSES} houses differ")
    assert found, name
found = differences(rules, made[False][:MUTANT_HOUSES], True)
print(f"planted: the careless rules passed off as proved: {found} of {MUTANT_HOUSES} houses differ")
assert found

# Wording, and nothing loaded from outside.
text = re.sub(r"base64,[A-Za-z0-9+/=]+", "", page)
banned = (r"\bfirst\b|unhackable|bug-free|exploit-proof|(?<!not )\baudited\b|never crashes|nobody can steal|"
          r"every bug is caught|endors|\u2013|\u2014")
assert not re.findall(banned, text, re.I), re.findall(banned, text, re.I)
assert not re.findall(r"[A-Za-z]!(?![=A-Za-z(])", text), "an exclamation mark"
urls = set(re.findall(r"https?://[^\"'\s)<]+", text))
assert urls == {"https://github.com/BOBER3r/rattle-market", "http://www.w3.org/2000/svg"}, urls
assert 'href="market.html"' in page and 'href="index.html"' in (root / "docs/market.html").read_text(encoding="utf-8")
print(f"wording and links: ok\nPASSED in {time.time() - start:.0f} s")
