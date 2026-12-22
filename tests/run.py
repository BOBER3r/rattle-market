"""Plants bugs and checks that the build refuses each one, then runs the comparisons.
Runs inside the container, by ./prove.sh test. The variants are built in /tmp, so the source stays as it is."""
import hashlib, json, pathlib, shutil, subprocess, sys

root = pathlib.Path(__file__).resolve().parent.parent
out = pathlib.Path("/tmp/variants")
events = pathlib.Path("/tmp/events.json")

# name: (function, old, new)
LIBRARY_REWRITES = {
    "twin_cancel": ("cancel", "if order.remaining == 0 {", "if order.remaining < 1 {"),
    "twin_match": ("match_orders", "if fill == 0 || yes", "if fill < 1 || yes"),
}
LIBRARY_BUGS = {
    "deposit_to_account_0": ("deposit", "market.accounts[who].free += amount;", "market.accounts[0].free += amount;"),
    "withdraw_no_debit": ("withdraw", "    market.accounts[who].free -= amount;\n", ""),
    "place_wrong_owner": ("place", "owner: who, side", "owner: 0, side"),
    "cancel_twice": ("cancel", "    market.orders[id].remaining = 0;\n", ""),
    "match_lose_surplus": ("match_orders", "    market.accounts[newer].free += refund;\n", ""),
    "match_surplus_to_older": ("match_orders", "if yes_id < no_id { no.owner } else { yes.owner }",
                               "if yes_id < no_id { yes.owner } else { no.owner }"),
    "resolve_always_yes": ("resolve", "Some(winner)", "Some(Side::Yes)"),
    "redeem_twice": ("redeem", "yes: 0, no: 0 }", "yes: account.yes, no: account.no }"),
}
DEMO_REWRITES = {"twin": ("print", "while bytes.len() > 0 {", "while 0 < bytes.len() {")}
DEMO_BUGS = {
    "one_share_filled": ("match_full", "match_orders(market, 0, 1, quantity)", "match_orders(market, 0, 1, 1)"),
    "payout_to_loser": ("redeem_winner", "        Side::Yes => 0,\n        Side::No => 1,\n", "        Side::Yes => 1,\n        Side::No => 0,\n"),
    "wrong_winner": ("resolve_market", "match resolve(market, winner) {", "match resolve(market, Side::Yes) {"),
    "one_coin_too_many": ("deposits", "deposit(market, 1, 1000)", "deposit(market, 1, 1001)"),
    "one_balance_twice": ("read_snapshot", "first: account_value(market, 0),", "first: account_value(market, 1),"),
    "hidden_locked_coins": ("read_snapshot", "locked: yes_order.price * yes_order.remaining + no_order.price * no_order.remaining,",
                            "locked: yes_order.price * yes_order.remaining,"),
    "accepts_bad_prices": ("valid_arguments", "yes_price + no_price < 100", "yes_price + no_price < 99"),
}
POOL_REWRITES = {"rewrite": ("take", "    pool.unused -= n;\n    pool.used[who] += n;\n", "    pool.used[who] += n;\n    pool.unused -= n;\n")}
POOL_BUGS = {
    "loses_a_unit": ("take", "pool.used[who] += n;", "pool.used[who] += n - 1;"),
    "charges_user_0": ("take", "pool.used[who] += n;", "pool.used[0] += n;"),
}
HOUSE_REWRITES = {"twin": ("due", "if sides < market.stakes {", "if market.stakes > sides {")}
HOUSE_BUGS = {
    # `amount - amount` is 0, so this check never refuses. Deleting the check is refused too, but there the build stops
    # first at names that the proofs use. Here they stay, and it stops at goals.
    "cash_out_over_limit": ("cash_out", "if amount > house.limit + house.taken - house.paid - others - due(after) {",
                            "if amount - amount > house.limit + house.taken - house.paid - others - due(after) {"),
    "refunds_left_out": ("due", "if sides < market.stakes { market.stakes } else { sides }", "sides"),
    "smaller_side": ("due", "if market.yes < market.no { market.no } else { market.yes }",
                     "if market.yes < market.no { market.yes } else { market.no }"),
    "claim_twice": ("claim", "house.bets[id].live = false;", "house.bets[id].live = true;"),
    "loser_paid": ("claim", "if !same(winner, bet.side) {", "if !same(winner, winner) {"),
    # With a bare `bet.stake` the two arms are alike, and the build stops at the proof's names instead of at a goal.
    "claim_pays_stake": ("claim", "            bet.payout\n", "            bet.stake.saturating_add(0)\n"),
    "cash_out_keeps_sums": ("cash_out", "house.markets[bet.market] = after;", "house.markets[bet.market] = before;"),
    "cash_out_closes_bet_0": ("cash_out", "house.bets[id].live = false;", "house.bets[0].live = false;"),
    "resolve_flips_winner": ("resolve", "Status::Won(winner)",
                             "Status::Won(match winner { Side::Yes => Side::No, Side::No => Side::Yes })"),
    "canceled_pays_payout": ("claim", "Status::Canceled => bet.stake,", "Status::Canceled => bet.payout.saturating_add(0),"),
    "place_ignores_side": ("place", "payout > room - on_side {", "payout > room - on_side + on_side {"),
}
# `claim` without its clause `refused`, refusing winners whose payout is above their stake. `house` alone can't
# notice that: it still builds. `house_client`, which promises that a winner is paid, has to be refused.
HOUSE_DROPPED = [
    ("claim", """    ensures refused {
        (e : types.Error) → (result ≡ Err e) ↔ (specs.claim_error house.old id ≡ Some e)
    }
""", ""),
    ("claim", "            bet.payout\n", """            if bet.payout > bet.stake {
                return Err(Error::NothingToClaim);
            }
            bet.payout
"""),
]
# Bugs in copies of the library that are built without proofs, to check that the comparison would notice them.
UNPROVED = {
    "unchanged": None,
    "surplus_to_older": LIBRARY_BUGS["match_surplus_to_older"],
    "partial_fill_closes_order": ("match_orders", "market.orders[yes_id].remaining = yes.remaining - fill;", "market.orders[yes_id].remaining = 0;"),
    "vault_full_too_early": ("deposit", "if market.vault > u64::MAX - amount {", "if market.vault >= u64::MAX - amount {"),
}
# Another crate may rely on the invariants, but can't claim more than they say.
PROBE = '''#![targets("x86_64-linux")]

ghost { from Rattle.settle.specs use total_free, escrow };

#[total]
pub fn claim(market: &settle::Market)
    ensures { %s }
{
}
'''
PROBE_PROOF = '''from RattleGenerated.Prelude use ThisTarget
mod proofs ⦃this_target : ThisTarget⦄ where

pub from Rattle.core.specs.Lemmas.Auto use with_elements as default_tactic
'''
PROBES = {
    "true": "total_free market.now.accounts + escrow market.now.orders + market.now.backing ≡ market.now.vault",
    "false": "market.now.vault ≡ market.now.backing",
}

def plant(text, name, edit):
    function, old, new = edit
    start = text.index(f"fn {function}(")
    end = text.index("\n}\n", start)
    body = text[start:end]
    if body.count(old) != 1:
        sys.exit(f"{name}: expected one match in {function}, found {body.count(old)}")
    print(f"--- {name}, in {function}\n- {old.strip()}\n+ {new.strip()}")
    return text[:start] + body.replace(old, new) + text[end:]

def make_variants():
    """Returns {target: must it build}."""
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir()
    for name in ("MODULE.bazel", ".bazelrc", ".bazelversion"):
        shutil.copy(root / name, out)
    shutil.copytree(root / "conserve", out / "conserve")
    expected = {}
    for package, source, rewrites, bugs in (("settle", "src/lib.rt", LIBRARY_REWRITES, LIBRARY_BUGS),
                                            ("market_demo", "src/main.rt", DEMO_REWRITES, DEMO_BUGS),
                                            ("pool", "src/lib.rt", POOL_REWRITES, POOL_BUGS),
                                            ("house", "src/lib.rt", HOUSE_REWRITES, HOUSE_BUGS)):
        origin = root / "examples/pool" if package == "pool" else root / package
        code = (origin / source).read_text()
        for name, edit in {"good": None, **rewrites, **bugs}.items():
            crate = out / f"{package}_{name}" / package
            shutil.copytree(origin, crate)
            if edit:
                (crate / source).write_text(plant(code, name, edit))
            build = crate / "BUILD.bazel"
            build.write_text(build.read_text().replace('"//settle"', '"//settle_good/settle"'))
            expected[f"//{package}_{name}/{package}:{package}"] = name not in bugs
    library = (root / "settle/src/lib.rt").read_text()
    for name, edit in {"good": None, **UNPROVED}.items():
        crates = ("replay",) if name == "good" else ("settle", "replay")
        for package in crates:
            crate = out / f"replay_{name}" / package
            shutil.copytree(root / package, crate)
            build, text = crate / "BUILD.bazel", (root / package / "BUILD.bazel").read_text()
            text = text.replace('"//settle"', '"//settle_good/settle"' if name == "good" else f'"//replay_{name}/settle"')
            if name != "good":
                text = text.replace("name = ", "proved = False, name = ")
            if package == "settle" and edit:
                (crate / "src/lib.rt").write_text(plant(library, f"unproved {name}", edit))
            build.write_text(text)
        expected[f"//replay_{name}/replay:replay"] = True
    house = (root / "house/src/lib.rt").read_text()
    for name, edit in {"good": None, **HOUSE_BUGS}.items():
        crates = ("house_replay",) if name == "good" else ("house", "house_replay")
        for package in crates:
            crate = out / f"house_replay_{name}" / package
            shutil.copytree(root / package, crate)
            build, text = crate / "BUILD.bazel", (root / package / "BUILD.bazel").read_text()
            text = text.replace('"//house"', '"//house_good/house"' if name == "good" else f'"//house_replay_{name}/house"')
            if name != "good":
                text = text.replace("name = ", "proved = False, name = ")
            if package == "house" and edit:
                (crate / "src/lib.rt").write_text(plant(house, f"unproved {name}", edit))
            build.write_text(text)
        expected[f"//house_replay_{name}/house_replay:house_replay"] = True
    for name, edits in (("good", []), ("dropped_clause", HOUSE_DROPPED)):
        base = out / f"client_{name}"
        for package in ("house", "house_client"):
            shutil.copytree(root / package, base / package)
        code = (root / "house/src/lib.rt").read_text()
        for edit in edits:
            code = plant(code, name, edit)
        (base / "house/src/lib.rt").write_text(code)
        build = base / "house_client/BUILD.bazel"
        build.write_text(build.read_text().replace('"//house"', f'"//client_{name}/house"'))
        expected[f"//client_{name}/house:house"] = True
        expected[f"//client_{name}/house_client:house_client"] = name == "good"
    for name, clause in PROBES.items():
        crate = out / f"probe_{name}" / "user"
        (crate / "src").mkdir(parents=True)
        (crate / "src/lib.rt").write_text(PROBE % clause)
        (crate / "proofs").mkdir()
        (crate / "proofs/Lib.antt").write_text(PROBE_PROOF)
        (crate / "BUILD.bazel").write_text('load("@rattle//bazel:rules.bzl", "rattle_library")\n\n'
            'rattle_library(name = "user", deps = ["@rattle//library/std", "//settle_good/settle"])\n')
        expected[f"//probe_{name}/user:user"] = name == "true"
    return expected

def build(expected):
    """Builds every variant in one go. Returns whether each one ended as it should."""
    print(f"\nBuilding {len(expected)} variants. Bazel will report errors and a failed build, because the planted bugs have to fail.\n")
    events.unlink(missing_ok=True)  # never read the results of an earlier run
    subprocess.run(["bazel", "build", "--keep_going", "--color=no", "--curses=no", "--show_progress_rate_limit=30",
                    "--symlink_prefix=bazel-", f"--build_event_json_file={events}", *expected], cwd=out)
    if not events.exists():
        sys.exit("NO RESULTS: Bazel didn't start, see above")
    built, refused = set(), {}
    for line in events.read_text().splitlines():
        event = json.loads(line)
        if "targetCompleted" in event["id"] and event.get("completed", {}).get("success"):
            built.add(event["id"]["targetCompleted"]["label"])
        # A refusal counts only if the target's own check ran and failed, not if Bazel never got to it.
        if "actionCompleted" in event["id"] and not event.get("action", {}).get("success"):
            uri = event["action"].get("stderr", {}).get("uri", "")
            text = pathlib.Path(uri.removeprefix("file://")).read_text() if uri else ""
            errors = [s for s in text.splitlines() if s.startswith("error")]
            if errors:
                refused[event["id"]["actionCompleted"]["label"]] = errors[0]
    print()
    right = True
    for target, must_build in expected.items():
        ok = target in built and target not in refused if must_build else target in refused and target not in built
        right &= ok
        print("RESULT", "ok   " if ok else "WRONG", target[2:].split(":")[0], "builds" if target in built else
              f"refused: {refused[target][:110]}" if target in refused else "no verdict")
    return right

print("compiler", hashlib.sha256(pathlib.Path("/rattle/rattle/build/rattle").read_bytes()).hexdigest())
for path in sorted(p for p in root.rglob("*") if p.is_file() and p.relative_to(root).parts[0] not in (".git", "receipts")):
    print(hashlib.sha256(path.read_bytes()).hexdigest(), path.relative_to(root))
right = build(make_variants())
if right:
    print()
    demo = out / "bazel-bin/market_demo_good/market_demo/market_demo"
    replay = {name: out / f"bazel-bin/replay_{name}/replay/replay" for name in ("good", *UNPROVED)}
    houses = {name: out / f"bazel-bin/house_replay_{name}/house_replay/house_replay" for name in ("good", *HOUSE_BUGS)}
    for check in ([root / "tests/compare_demo.py", demo], [root / "tests/contract_model.py"],
                  [root / "tests/compare_library.py", replay["good"]],
                  [root / "tests/compare_library.py", "--must-differ", *(replay[name] for name in UNPROVED)],
                  [root / "tests/compare_house.py", houses["good"]],
                  [root / "tests/compare_house.py", "--must-differ", *(houses[name] for name in HOUSE_BUGS)]):
        right &= subprocess.run([sys.executable, "-I", *check]).returncode == 0
print("\nEVERY CHECK PASSED" if right else "\nSOMETHING IS WRONG, SEE ABOVE")
sys.exit(not right)
