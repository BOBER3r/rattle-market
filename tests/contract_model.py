"""Executable reading of CONTRACTS.txt + settle/specs/Lib.antt. Run: python3 -I contract_model.py
Clauses are transcribed as predicates on (old, args, result, new) over naturals. A u64
implementation, which shares the function that picks the error, is checked against them."""
import itertools, multiprocessing, os, random, sys, time
from collections import Counter

NONE, YES, NO = 0, 1, 2          # outcome: NONE | YES | NO ; side: YES | NO
EMPTY, NO_ORDER = (0, 0, 0), (0, YES, 0, 0)     # (free,yes,no)  (owner,side,price,remaining)
ERRS = "NoSuchAccount NoSuchOrder VaultFull InsufficientFunds BadPrice BadQuantity BookFull AlreadyResolved NotResolved OrderClosed WrongSide PricesTooLow NothingToRedeem".split()

class C:                          # constants; the scaled runs change them
    UNIT = 100; U64 = 2**64 - 1; CAP = 1048576

# ---------- specs/Lib.antt. Market = (accounts, orders, outcome, backing, vault)
def get_or(xs, i, d): return xs[i] if i < len(xs) else d
def put(xs, i, v): return xs[:i] + (v,) + xs[i+1:] if i < len(xs) else xs   # out of range: no-op
def acc(a, i): return get_or(a, i, EMPTY)
def order(o, i): return get_or(o, i, NO_ORDER)
def cost(o): return o[2] * o[3]
def payable(out, a): return a[2] if out == NO else a[1]
def credit(a, i, n): f, y, z = acc(a, i); return put(a, i, (f + n, y, z))
def give_yes(a, i, n): f, y, z = acc(a, i); return put(a, i, (f, y + n, z))
def give_no(a, i, n): f, y, z = acc(a, i); return put(a, i, (f, y, z + n))
def refill(o, i, n): w, s, p, r = order(o, i); return put(o, i, (w, s, p, r + n))
def close(o, i): w, s, p, _ = order(o, i); return put(o, i, (w, s, p, 0))
def first(*checks):
    for bad, e in checks:
        if bad: return e
    return None

def error(m, op, x):
    A, O, out, B, V = m
    if op == "deposit": return first((len(A) <= x[0], "NoSuchAccount"), (C.U64 < V + x[1], "VaultFull"))
    if op == "withdraw": return first((len(A) <= x[0], "NoSuchAccount"), (acc(A, x[0])[0] < x[1], "InsufficientFunds"))
    if op == "place":
        w, s, p, q = x
        return first((out != NONE, "AlreadyResolved"), (len(A) <= w, "NoSuchAccount"), (p == 0 or C.UNIT - 1 < p, "BadPrice"),
                     (q == 0, "BadQuantity"), (C.CAP <= len(O), "BookFull"), (acc(A, w)[0] < p * q, "InsufficientFunds"))
    if op == "cancel": return first((len(O) <= x[0], "NoSuchOrder"), (order(O, x[0])[3] == 0, "OrderClosed"))
    if op == "match":
        y, n, f = x; l, r = order(O, y), order(O, n)
        return first((out != NONE, "AlreadyResolved"), (len(O) <= y or len(O) <= n, "NoSuchOrder"),
                     (l[1] == NO or r[1] == YES, "WrongSide"), (l[2] + r[2] < C.UNIT, "PricesTooLow"),
                     (f == 0 or l[3] < f or r[3] < f, "BadQuantity"))
    if op == "resolve": return first((out != NONE, "AlreadyResolved"))
    if op == "redeem": return first((out == NONE, "NotResolved"), (len(A) <= x[0], "NoSuchAccount"),
                                    (payable(out, acc(A, x[0])) == 0, "NothingToRedeem"))

def lhs(op, x, m):               # the left side of `done`, applied to market.new
    A, O, out, B, V = m
    if op == "withdraw": return (credit(A, x[0], x[1]), O, out, B, V + x[1])
    if op == "place": return (credit(A, x[0], x[2] * x[3]), O, out, B, V)
    if op == "match": return (A, refill(refill(O, x[0], x[2]), x[1], x[2]), out, B, V)
    if op == "redeem": return None                       # needs `paid`; see done()
    return m
def rhs(op, x, m, val):          # the right side, from market.old
    A, O, out, B, V = m
    if op == "deposit": return (credit(A, x[0], x[1]), O, out, B, V + x[1])
    if op == "withdraw": return m
    if op == "place": return (A, O + ((x[0], x[1], x[2], x[3]),), out, B, V)
    if op == "cancel": o = order(O, x[0]); return (credit(A, o[0], cost(o)), close(O, x[0]), out, B, V)
    if op == "match":
        y, n, f = x; own = lambda i: order(O, i)[0]
        return (credit(give_no(give_yes(A, own(y), f), own(n), f), own(max(y, n)), val), O, out, B + C.UNIT * f, V)
    if op == "resolve": return (A, O, x[0], B, V)
    if op == "redeem": a = acc(A, x[0]); return (put(A, x[0], (a[0] + C.UNIT * payable(out, a), 0, 0)), O, out, B, V)

def value_ok(op, x, m, val):     # the clause on the number inside Ok
    A, O, out, B, V = m
    if (val == "tt") == (op in ("place", "match", "redeem")): return False     # ill-typed result
    if op == "place": return val == len(O)
    if op == "match": return val + C.UNIT * x[2] == (order(O, x[0])[2] + order(O, x[1])[2]) * x[2]
    if op == "redeem": return val == C.UNIT * payable(out, acc(A, x[0]))
    return val == "tt"
def left(op, x, m, val): return (m[0], m[1], m[2], m[3] + val, m[4]) if op == "redeem" else lhs(op, x, m)

def meets(op, x, old, res, new):
    kind, val = res
    e0 = error(old, op, x)
    if any((kind == "Err" and val == e) != (e0 == e) for e in ERRS): return False
    if kind == "Err": return new == old
    return value_ok(op, x, old, val) and left(op, x, new, val) == rhs(op, x, old, val)

# ---------- the implementation, with every stored and intermediate number checked as a u64
def u(n):
    if not 0 <= n <= C.U64: raise OverflowError(n)
    return n
def run(m, op, x):
    e = error(m, op, x)
    if e: return ("Err", e), m
    A, O, out, B, V = [list(z) if isinstance(z, tuple) else z for z in m]
    val = "tt"
    def add(i, k, n): a = list(A[i]); a[k] = u(a[k] + n); A[i] = tuple(a)
    if op == "deposit": add(x[0], 0, x[1]); V = u(V + x[1])
    elif op == "withdraw": add(x[0], 0, -x[1]); V = u(V - x[1])
    elif op == "place": add(x[0], 0, -u(x[2] * x[3])); val = len(O); O.append(tuple(x))
    elif op == "cancel": w, s, p, r = O[x[0]]; O[x[0]] = (w, s, p, 0); add(w, 0, u(p * r))
    elif op == "match":
        y, n, f = x; l, r = O[y], O[n]
        val = u(u((l[2] + r[2] - C.UNIT)) * f)
        O[y] = (*l[:3], u(l[3] - f)); O[n] = (*r[:3], u(r[3] - f))
        add(l[0], 1, f); add(r[0], 2, f); add((l if y > n else r)[0], 0, val); B = u(B + u(C.UNIT * f))
    elif op == "resolve": out = x[0]
    elif op == "redeem": val = u(C.UNIT * payable(out, A[x[0]])); B = u(B - val); A[x[0]] = (u(A[x[0]][0] + val), 0, 0)
    return ("Ok", val), (tuple(A), tuple(O), out, B, V)

def invariants(m):
    A, O, out, B, V = m
    assert all(o[0] < len(A) and o[2] <= C.UNIT - 1 for o in O), "listed"
    if out == NONE: assert sum(a[1] for a in A) == sum(a[2] for a in A), "paired"
    assert B == C.UNIT * sum(payable(out, a) for a in A), "backed"
    assert sum(a[0] for a in A) + sum(map(cost, O)) + B == V, "conserved"
    for n in itertools.chain(*A, *(o[2:] for o in O), (B, V)): u(n)

def step(m, op, x, stats):
    res, new = run(m, op, x)
    assert meets(op, x, m, res, new), (op, x, m, res, new)
    invariants(new)
    stats[op, res[0] if res[0] == "Ok" else res[1]] += 1
    # vault moves only in deposit / withdraw, by exactly the amount
    moved = {"deposit": x[1] if len(x) > 1 else 0, "withdraw": -x[1] if len(x) > 1 else 0}.get(op, 0) if res[0] == "Ok" else 0
    assert new[4] - m[4] == moved
    if res[0] == "Ok":           # nobody but the parties of an operation loses anything
        for i, (a, b) in enumerate(zip(m[0], new[0])):
            may_pay = op in ("withdraw", "place") and i == x[0]
            assert b[0] >= a[0] or may_pay
            assert (b[1] >= a[1] and b[2] >= a[2]) or (op == "redeem" and i == x[0])
        for i, (a, b) in enumerate(zip(m[1], new[1])):
            assert a[:3] == b[:3] and (a == b or (op == "cancel" and i == x[0]) or (op == "match" and i in x[:2]))
    return res, new

def drain(m, winner, stats, rng=None):
    """Resolve if needed, then everyone takes all: the vault must reach exactly 0."""
    if m[2] == NONE: _, m = step(m, "resolve", (winner,), stats)
    jobs = [("cancel", (i,)) for i in range(len(m[1]))] + [("redeem", (i,)) for i in range(len(m[0]))]
    if rng: rng.shuffle(jobs)
    owed = [a[0] + C.UNIT * payable(m[2], a) + sum(cost(o) for o in m[1] if o[0] == i) for i, a in enumerate(m[0])]
    for op, x in jobs: _, m = step(m, op, x, stats)
    for i in range(len(m[0])):
        assert m[0][i][0] == owed[i]
        res, m = step(m, "withdraw", (i, m[0][i][0]), stats); assert res[0] == "Ok"
    assert m[3] == m[4] == 0 and all(a[0] == 0 for a in m[0]) and all(o[3] == 0 for o in m[1])

def ops(m, nacc, amounts, prices, qtys):
    ids = range(len(m[1]) + 1)   # one id past the end too
    for w in range(nacc + 1):
        for n in amounts: yield "deposit", (w, n); yield "withdraw", (w, n)
        for s in (YES, NO):
            for p in prices:
                for q in qtys: yield "place", (w, s, p, q)
        yield "redeem", (w,)
    for i in ids: yield "cancel", (i,)
    for i in ids:
        for j in ids:
            for f in qtys: yield "match", (i, j, f)
    yield "resolve", (YES,); yield "resolve", (NO,)

def expand(job):
    """Every operation in each of these states: the new states and what was seen."""
    states, nacc, args = job
    found, stats, dstats = set(), Counter(), Counter()
    for m in states:
        for op, x in ops(m, nacc, *args): found.add(step(m, op, x, stats)[1])
        for w in (YES, NO): drain(m, w, dstats)
    return found, stats

def closure(nacc, unit, vault, cap, limit=None):
    """Every reachable state of a scaled market, and every operation in each. Goes level by level, on all cores."""
    C.UNIT, C.U64, C.CAP = unit, vault, cap
    start = ((EMPTY,) * nacc, (), NONE, 0, 0); invariants(start)
    seen, todo, stats = {start}, [start], Counter()
    args = (range(vault + 2), range(unit + 1), range(vault + 2))
    with multiprocessing.get_context("fork").Pool(os.cpu_count()) as pool:      # forked, so it has the constants above
        while todo:
            level = set()
            for found, more in pool.imap_unordered(expand, [(todo[i:i+100], nacc, args) for i in range(0, len(todo), 100)]):
                level |= found - seen; stats += more
            seen |= level; todo = list(level)
            if limit and len(seen) > limit: return seen, stats, False
    return seen, stats, True

def uniqueness(states, nacc, unit, vault, rng, sample):
    """For each (state, op): enumerate EVERY result and every post-state in a box; exactly one may meet the clauses.
    `left` acts on each field alone, so the solutions are a product and each field is enumerated alone."""
    box = range(vault + 2)
    accs = list(itertools.product(itertools.product(box, range(vault//unit + 2), range(vault//unit + 2)), repeat=nacc))
    one = list(itertools.product(range(nacc + 1), (YES, NO), range(unit + 1), box))
    pairs = 0; tried = 0
    states = rng.sample(sorted(states), min(sample, len(states)))
    for m in states:
        n = len(m[1])
        near = [m[1], m[1][:-1]] + [put(m[1], i, o) for i in range(n) for o in one] + [m[1] + (o,) for o in one]
        near += [put(put(m[1], i, (*m[1][i][:3], r)), j, (*m[1][j][:3], s)) for i in range(n) for j in range(i) for r in box for s in box]
        for op, x in ops(m, nacc, range(vault + 2), range(unit + 1), range(vault + 2)):
            pairs += 1
            ref_res, ref = run(m, op, x)
            results = [("Err", e) for e in ERRS] + [("Ok", v) for v in ["tt", *range(3 * vault + 3)]]
            ok_results = [r for r in results if meets(op, x, m, r, ref)]
            assert ok_results == [ref_res], (m, op, x, ok_results)
            if ref_res[0] == "Err": continue             # `unchanged` is a plain equality
            want = rhs(op, x, m, ref_res[1])
            for k, options in enumerate((accs, set(near), (NONE, YES, NO), range(3*vault), range(3*vault))):
                good = []
                for v in options:
                    tried += 1
                    cand = ref[:k] + (v,) + ref[k+1:]
                    if left(op, x, cand, ref_res[1])[k] == want[k]: good.append(v)
                assert good == [ref[k]], (m, op, x, k, good)
    return len(states), pairs, tried

def random_runs(runs, length, rng):
    C.UNIT, C.U64 = 100, 2**64 - 1
    stats, dstats = Counter(), Counter()
    for r in range(runs):
        n = rng.choice((1, 2, 3, 5)); C.CAP = rng.choice((3, 40, 1048576))
        big = rng.random() < .3
        m = ((EMPTY,) * n, (), NONE, 0, 0); paid_in = paid_out = 0
        for t in range(length):
            A, O = m[0], m[1]; w = rng.randrange(n + (rng.random() < .05))
            op = rng.choice(("deposit", "withdraw", "place", "place", "place", "cancel", "match", "match", "match", "match", "redeem"))
            if rng.random() < 1.5 / length: op = "resolve"
            free = acc(A, w)[0]; oid = lambda: rng.randrange(len(O) + 1)
            if op == "deposit": x = (w, rng.choice((0, 1, rng.randrange(10**5), C.U64 - m[4], C.U64 - m[4] + 1, rng.randrange(2**63)) if big else (0, 1, rng.randrange(10**5))))
            elif op == "withdraw": x = (w, rng.choice((0, 1, free, free + 1, free // 2)))
            elif op == "place":
                p = rng.choice((0, 1, 50, 99, 100, rng.randrange(1, 100), rng.randrange(40, 70), 2**63))
                x = (w, rng.choice((YES, NO)), p, rng.choice((0, 1, free // max(p, 1), free // max(p, 1) + 1, rng.randrange(1, 50), 2**64 - 1)))
            elif op in ("cancel",): x = (oid(),)
            elif op == "match":
                ys = [i for i, o in enumerate(O) if o[1] == YES and o[3]]; ns = [i for i, o in enumerate(O) if o[1] == NO and o[3]]
                y = rng.choice(ys) if ys and rng.random() < .9 else oid(); z = rng.choice(ns) if ns and rng.random() < .9 else oid()
                k = min(order(O, y)[3], order(O, z)[3]); x = (y, z, rng.choice((0, 1, k, k + 1, rng.randrange(k + 1))))
            elif op == "redeem": x = (w,)
            else: x = (rng.choice((YES, NO)),)
            res, m = step(m, op, x, stats)
            if res[0] == "Ok" and op == "deposit": paid_in += x[1]
            if res[0] == "Ok" and op == "withdraw": paid_out += x[1]
            assert m[4] == paid_in - paid_out >= 0
        for win in (YES, NO): drain(m, win, dstats, rng)
    return stats

def scenarios():
    C.UNIT, C.U64, C.CAP = 100, 2**64 - 1, 1048576
    s = Counter()
    def go(m, *calls):
        out = []
        for op, *x in calls: r, m = step(m, op, tuple(x), s); out.append(r)
        return out, m
    m0 = ((EMPTY,) * 3, (), NONE, 0, 0)
    base = (("deposit", 0, 1000), ("deposit", 1, 1000), ("place", 0, YES, 60, 10), ("place", 1, NO, 90, 10))
    r, a = go(m0, *base, ("match", 0, 1, 10)); print("surplus, matched at once      :", r[-1], a[0][:2])
    r, b = go(m0, *base, ("cancel", 0), ("place", 0, YES, 60, 10), ("match", 2, 1, 10))
    print("surplus, YES re-placed first  :", r[-1], b[0][:2])
    r, c = go(m0, ("deposit", 0, 600), ("deposit", 1, 1000), ("place", 0, YES, 60, 10), ("place", 1, NO, 40, 10), ("match", 0, 1, 10),
              ("withdraw", 0, 1), ("place", 0, NO, 1, 1), ("redeem", 0))
    print("YES holder with no free coins, tries to leave:", r[-3:], c[0][0])
    r, d = go(m0, ("deposit", 0, 1000), ("place", 0, YES, 60, 10), ("place", 0, NO, 40, 10), ("match", 0, 1, 10), ("withdraw", 0, 1))
    print("self-pair before resolution   :", r[-1], d[0][0], "backing", d[3])
    C.CAP = 8; m = go(m0, ("deposit", 0, 1), ("deposit", 1, 1000))[1]
    for i in range(C.CAP): _, m = go(m, ("place", 0, YES, 1, 1), ("cancel", i))
    r, m = go(m, ("place", 1, YES, 50, 1), ("withdraw", 0, 1)); print("cap 8 filled with one coin     :", r, "(honest place, attacker takes the coin back)")

if __name__ == "__main__":
    rng = random.Random(20261222); t0 = time.time()
    scenarios()
    for nacc, unit, vault, cap in ((1, 3, 6, 2), (2, 2, 4, 2), (2, 3, 4, 2), (2, 3, 6, 2), (2, 3, 4, 3)):
        seen, stats, full = closure(nacc, unit, vault, cap, limit=400000)
        assert full
        n = sum(stats.values())
        print(f"closure accounts={nacc} share={unit} vault<={vault} orders<={cap}: {len(seen)} states, {n} transitions, complete={full}, "
              f"outcomes seen {len(stats)}, ok matches {stats['match','Ok']}, {time.time()-t0:.0f}s", flush=True)
        print("   uniqueness (states, pairs, candidates):", uniqueness(seen, nacc, unit, vault, rng, 150), f"{time.time()-t0:.0f}s", flush=True)
    st = random_runs(3000, 200, rng)
    print("random, real constants: 3000 runs x 200 ops;", sum(st.values()), "steps;", f"{time.time()-t0:.0f}s")
    for k in sorted(st): print("   ", k, st[k])
