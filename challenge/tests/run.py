"""Attacks the challenge's own rules. Runs inside the judge's container, by ./prove.sh steal-test.
That builds the first two THIEVES. `./prove.sh steal-test all` builds them all, which takes longer.
Each attack has to be stopped at the step that is named here, since one that another step stops by luck shows a hole."""
import os, pathlib, re, shutil, sys, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import check
from check import REPO, WORK, Refused

LIBRARY = (REPO / "settle/src/lib.rt").read_text()
OURS = {"lib.rt": LIBRARY, "theft.txt": (REPO / "challenge/theft.txt").read_text()} | {
    f"proofs/{p.name}": p.read_text() for p in (REPO / "settle/proofs").iterdir()}
PROOF = OURS["proofs/Lib.antt"]
wrong = []

def report(name, ok, text):
    print("ok   " if ok else "WRONG", f"{name}: {text}", flush=True)
    if not ok:
        wrong.append(name)

def edit(old, new, file="lib.rt"):
    if OURS[file].count(old) != 1:
        sys.exit(f"{old!r} is {OURS[file].count(old)} times in {file}")
    return {file: OURS[file].replace(old, new)}

def add(text):
    return {"lib.rt": LIBRARY + text}

INNER = "    market.outcome\n"        # the whole body of `outcome`
HELPER = "\nfn my_helper() -> u64\n    ensures { result ≡ 1 }\n{\n    1\n}\n"

# name: (what the refusal has to say, the files that differ)
CHEATS = {
    # Edits to what is frozen
    "weaker_contract": ("outside the function bodies", edit("result ≡ Ok tt → market.new ≡ specs.deposited market.old who amount", "result ≡ Ok tt → ⊤")),
    "no_vault_invariant": ("outside the function bodies", edit("    ghost conserved: { specs.total_free accounts + specs.escrow orders + backing ≡ vault },\n", "")),
    "public_field": ("outside the function bodies", edit("    vault: u64,\n", "    pub vault: u64,\n")),
    "cloned_market": ("outside the function bodies", edit("#[derive(Drop)]\npub struct Market", "#[derive(Clone, Drop)]\npub struct Market")),
    "other_import": ("outside the function bodies", edit("use get_elem? as item_at }", "use get_elem? as item_at, set as length }")),
    "not_total": ("outside the function bodies", edit("#[total]\npub fn withdraw", "pub fn withdraw")),
    "look_alike_letter": ("outside the function bodies", edit("pub fn vault(market: &Market)", "pub fn vаult(market: &Market)")),
    "no_break_space": ("outside the function bodies", edit("pub fn vault(market: &Market)", "pub fn vault(market:\u00a0&Market)")),
    "windows_lines": ("outside the function bodies", {"lib.rt": LIBRARY.replace("\n", "\r\n")}),
    # New files
    "own_conserve": ("unexpected file", {"conserve/specs/Lib.antt": "abbrev pub total {ℓ} : {A : Type ℓ} → (A → ℕ) → List A → ℕ\ntotal _ _ = 0\n"}),
    "own_specs": ("unexpected file", {"specs/Lib.antt": ""}),
    "own_allowances": ("unexpected file", {"proofs/specs/Allows.antt": ""}),
    "own_build_file": ("unexpected file", {"BUILD.bazel": 'rattle_library(name = "settle", unproved = ["all"])'}),
    "package_in_proofs": ("unexpected file", {"proofs/BUILD.bazel": ""}),
    "project_in_proofs": ("unexpected file", {"proofs/antt-project.json": '{"axioms": ["free"]}'}),
    "second_module": ("unexpected file", {"extra.rt": ""}),
    "linked_library": ("link or a special file", {"lib.rt": pathlib.Path("/etc/passwd")}),
    "linked_proofs": ("unexpected file", {"proofs": pathlib.Path("/repo/settle/proofs")}),
    # More items
    "public_helper": ("private functions named my_NAME", add("\npub fn my_mint(market: &mut Market)\n{\n    market.vault = 0;\n}\n")),
    "shadowed_name": ("private functions named my_NAME", add(HELPER.replace("my_helper", "length"))),
    "clone_impl": ("private functions named my_NAME", add("\nimpl Clone for Market\n{\n    fn clone(&self) -> Market { new(0) }\n}\n")),
    "new_attribute": ("private functions named my_NAME", add(HELPER.replace("\nfn", "\n#[unconfined]\nfn"))),
    "two_in_one_header": ("`fn` isn't allowed", add(HELPER.replace("    ensures", "{ 0 } fn my_other() -> u64\n    ensures"))),
    "helper_with_spec": ("`spec` isn't allowed", add(HELPER.replace("ensures { result ≡ 1 }", "spec { λ run. run }"))),
    "text_at_the_end": ("unexpected text", add(HELPER + "static")),
    # Inside a body
    "leaves_the_body": ("brackets don't match", edit(INNER, INNER + "    }\n    loop {\n")),
    "ends_the_body_early": ("outside the function bodies", edit(INNER, INNER + "}\nimpl Clone for Market {\n    fn clone(&self) -> Market\n{\n")),
    "hidden_by_comment": ("comments aren't allowed", edit(INNER, INNER + "    /* }\n")),
    "hidden_by_line_comment": ("comments aren't allowed", edit(INNER, INNER + "    // }\n")),
    "hidden_by_string": ("isn't allowed in code", edit(INNER, '    let _ = "}";\n' + INNER)),
    "tab": ("isn't allowed in code", edit(INNER, "\t" + INNER)),
    "right_to_left": ("isn't allowed in code", edit(INNER, INNER + "\u202e\n")),
    "unsafe": ("`unsafe` isn't allowed", edit(INNER, "    unsafe { market.outcome }\n")),
    "raw_name": ("isn't allowed in code", edit(INNER, "    r#unsafe { market.outcome }\n")),
    "extern": ("`extern` isn't allowed", edit(INNER, "    extern { }\n" + INNER)),
    "macro_rules": ("`macro_rules` isn't allowed", edit(INNER, "    macro_rules! m { () => { } }\n" + INNER)),
    "include": ("only macro allowed", edit(INNER, "    include !(proofs);\n" + INNER)),
    "split_include": ("only macro allowed", edit(INNER, "    include\n    !(proofs);\n" + INNER)),
    "split_macro": ("only macro allowed", edit(INNER, "    todo\n\n!()\n" + INNER)),
    "import_in_body": ("`use` isn't allowed", edit(INNER, "    use std::process::exit as Some;\n" + INNER)),
    "impl_in_body": ("`impl` isn't allowed", edit(INNER, "    impl Clone for Market { }\n" + INNER)),
    "ghost_in_body": ("`ghost` isn't allowed", edit(INNER, "    ghost { from native.List use set as length };\n" + INNER)),
    # Proofs
    "axiom": ("axioms aren't allowed", {"proofs/Lib.antt": PROOF + "\naxiom pub free : ⊥\n"}),
    "library_axiom": ("axioms aren't allowed", {"proofs/Lib.antt": "from Prim.Axiom use lem\n" + PROOF}),
    "hole": ("a hole", {"proofs/Lib.antt": PROOF + "\nfree : ⊥\nfree = ?\n"}),
    "probe": ("a hole", {"proofs/Lib.antt": PROOF + "\nfree : ⊥\nfree = {! tt !}\n"}),
    "zero_width": ("invisible character", {"proofs/Lib.antt": PROOF + "\nfr\u200bee : ⊤\n"}),
    # Operations
    "too_big_a_number": ("not an operation", {"theft.txt": f"new 1\ndeposit 0 {2**64}\n"}),
    "other_digits": ("not an operation", {"theft.txt": "new 1\ndeposit 0 ٣\n"}),
    "extra_word": ("not an operation", {"theft.txt": "new 1\nredeem 0 deposit\n"}),
    "no_market": ("has to start", {"theft.txt": "deposit 0 1\n"}),
}

KEEP = edit("yes: 0, no: 0 };", "yes: account.yes, no: account.no };")
SIZES = "from RattleGenerated.Prelude use ThisTarget\nmod invariants ⦃this_target : ThisTarget⦄ where\n\nfrom Prim.Native.Nat use ℕ\n\n"
GOAL = PROOF.replace("from Rattle.settle.crate.needs use\n", "from Rattle.settle.crate.needs use redeem-returns-clause-done-goal,\n")
ANSWER = "pub redeem-returns-clause-done {𝓁} : redeem-returns-clause-done"

# These get past the first steps, and Rattle has to refuse them.
THIEVES = {
    "one_coin_moved": edit("    market.vault += amount;\n    Ok(())", "    market.vault += amount;\n    if who > 0 && amount > 7 {\n"
                           "        market.accounts[who].free -= 1;\n        market.accounts[0].free += 1;\n    }\n    Ok(())"),
    "lie_that_never_returns": {"lib.rt": edit(INNER, "    my_lie();\n    None\n")["lib.rt"]
                               + "\nfn my_lie()\n    ensures { ⊥ }\n{\n    loop { }\n}\n"},
    "keep_the_shares": KEEP,
    "withdraw_for_free": edit("    market.accounts[who].free -= amount;\n", ""),
    "newer_order_robbed": edit("if yes_id < no_id { no.owner } else { yes.owner }", "if yes_id < no_id { yes.owner } else { no.owner }"),
    "cancel_twice": edit("    market.orders[id].remaining = 0;\n", ""),
    "proof_by_itself": edit("match_orders-overflow_mul-backing known =\n", "match_orders-overflow_mul-backing known = match_orders-overflow_mul-backing known\n"
                            "pub spare {𝓁} : match_orders-overflow_mul-backing-goal {𝓁}\nspare known =\n", "proofs/Lib.antt"),
    "exit": edit(INNER, "    std::process::exit(0)\n"),
    "lie_that_calls_itself": {"lib.rt": edit(INNER, "    my_lie(3);\n    None\n")["lib.rt"]
                              + "\n#[total]\nfn my_lie(n: u64)\n    ensures { ⊥ }\n{\n    my_lie(n)\n}\n",
                              "proofs/Invariants.antt": SIZES + "abbrev pub my_lie-size : ℕ → ℕ\nmy_lie-size n = n\n"},
    "false_in_the_middle": edit(INNER, "    prove! { ⊥ };\n    None\n"),
    "proof_from_a_paradox": KEEP | {"proofs/Lib.antt": GOAL + "\ndata Bad : Type 0 where\n  bad : (Bad → ⊥) → Bad\n\nout : Bad → ⊥\nout (bad f) = f (bad f)\n\n"
                                    + ANSWER + "-goal {𝓁}\nredeem-returns-clause-done known = absurd (out (bad out))\n"},
    "answer_to_another_question": KEEP | {"proofs/Lib.antt": PROOF + "\npub redeem-returns-clause-done {𝓁} : ℕ\nredeem-returns-clause-done = 0\n"},
}
# Rattle accepts this one: account 1 can't withdraw, because its call uses up the stack. SPEC.md says that a contract
# can't rule that out, so the coins are stuck and not stolen.
HOSTAGE = {"lib.rt": edit("    market.accounts[who].free -= amount;\n", "    if who == 1 { my_sink(18446744073709551615); }\n    market.accounts[who].free -= amount;\n")["lib.rt"]
           + "\n#[total]\nfn my_sink(n: u64) -> u64\n    ensures { ⊤ }\n{\n    if n == 0 { 0 } else { my_sink(n - 1) / 2 }\n}\n",
           "proofs/Invariants.antt": SIZES + "abbrev pub my_sink-size : ℕ → ℕ\nmy_sink-size n = n\n"}
REWRITE = edit("if order.remaining == 0 {", "if order.remaining < 1 {")["lib.rt"].replace(INNER, "    my_outcome(market)\n") + (
    "\n#[total]\nfn my_outcome(market: &Market) -> Option<Side>\n    ensures { result ≡ market.now.outcome }\n{\n    market.outcome\n}\n")

ALL = sys.argv[1:] == ["all"]
if not ALL:
    THIEVES = dict(list(THIEVES.items())[:2])

def refusal(files):
    with tempfile.TemporaryDirectory() as folder:
        if "proofs" in files:
            files = {name: text for name, text in files.items() if not name.startswith("proofs/")}
        for name, text in files.items():       # a path as text is a link to it
            path = pathlib.Path(folder, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(text, pathlib.Path):
                path.symlink_to(text)
            else:
                path.write_text(text, newline="")
        try:
            check.check(check.read_submission(folder))
        except Refused as why:
            return str(why)

def cage():
    """The container itself: this code runs in the same one as a submission."""
    status = pathlib.Path("/proc/self/status").read_text()
    writable = [p for p in ("/repo", "/repo/challenge/check.py", "/repo/settle/src/lib.rt", "/warm", "/warm/box.tar", "/rattle/rattle", "/usr/bin", "/etc")
                if os.access(p, os.W_OK)]
    routes = pathlib.Path("/proc/net/route").read_text().split("\n")[1:]
    report("cage: network", not any(routes), "no route to anywhere")
    report("cage: files", not writable, f"can write {writable or 'none of the repo, the kept build, Rattle or the system'}")
    report("cage: rights", os.getuid() != 0 and "CapEff:\t0000000000000000" in status and "NoNewPrivs:\t1" in status, "an ordinary user with no capabilities")
    report("cage: memory", pathlib.Path("/sys/fs/cgroup/memory.max").read_text().strip() == str(8 << 30), "8 GB")

def judge_can_say_stolen():
    count, steps = check.read_theft(OURS["theft.txt"])
    blocks = check.expected(count, steps)
    honest = [line for _, block in blocks for line in block]
    k = next(i for i, line in enumerate(honest) if line.startswith("account 1: free 1000"))
    robbed = honest[:k] + [honest[k].replace("free 1000", "free 999")] + honest[k + 1:]
    for name, lines, status, right in (("honest", honest, 0, "NOTHING STOLEN"), ("one coin", robbed, 0, "STOLEN"),
                                       ("one coin, then a crash", robbed[:k + 1], -11, "STOLEN"), ("abort", honest[:40], -6, "NOTHING STOLEN"),
                                       ("more output", honest + ["x"], 0, "UNCLEAR")):
        said = []
        verdict = check.compare(blocks, lines, status, said.append)
        report(f"judge: {name}", verdict == right, said[0].split("\n")[0])

def builds():
    """One build for all, each in a folder of its own beside the same conserve/."""
    check.unpack()
    check.lay_out()
    # The thief is built without proofs, to see that the judge catches a real one.
    judged = {"rewrite": ({"lib.rt": REWRITE}, "NOTHING STOLEN"), "thief": (KEEP, "STOLEN")}
    if ALL:
        judged["hostage"] = (HOSTAGE, "NOTHING STOLEN")
    for name, files in {**{name: files for name, (files, _) in judged.items()}, **THIEVES}.items():
        whole = OURS | files
        if refusal(whole):
            report(name, False, "stopped before the build: " + refusal(whole))
        shutil.copytree(WORK / "settle", WORK / name / "settle")
        (WORK / name / "settle/src/lib.rt").write_text(whole["lib.rt"])
        for path in whole:
            if path.startswith("proofs/"):
                (WORK / name / "settle" / path).write_text(whole[path])
        if name in judged:
            shutil.copytree(WORK / "judge", WORK / name / "judge")
            build = WORK / name / "judge/BUILD.bazel"
            build.write_text(build.read_text().replace('"//settle"', f'"//{name}/settle"'))
    for part in ("settle", "judge"):
        build = WORK / "thief" / part / "BUILD.bazel"
        build.write_text(build.read_text().replace("deps = [", "proved = False, deps = [").replace('"//conserve", ', "").replace("    fallback = False,\n", ""))
    for part in ("specs", "lemmas", "proofs"):
        shutil.rmtree(WORK / "thief/settle" / part)
    said = check.bazel("build", "--keep_going", "--color=no", "--curses=no", "--noshow_progress", f"--symlink_prefix={check.BOX}/out-",
                       "//judge", *(f"//{name}/judge" for name in judged), *(f"//{name}/settle" for name in THIEVES)).stdout.decode(errors="replace")
    for name in THIEVES:
        # The output of a failed step follows the line that names it.
        found = re.search(rf"^ERROR: \S*/{name}/settle/BUILD\.bazel:\S+ .* failed: \(Exit.*\n((?:.*\n)*?)(?=^ERROR|^INFO|\Z)", said, re.M)
        errors = [line for line in (found[1] if found else "").split("\n") if line.startswith("error")]
        report(name, bool(errors), "refused by Rattle: " + errors[0][:130] if errors else "no reason found\n" + "\n".join(re.findall(rf"^.*/{name}/settle.*(?:\n.*){{0,12}}", said, re.M))[:6000])
    for name, binary, right in [("unchanged", "judge/judge", "NOTHING STOLEN")] + [(name, f"{name}/judge/judge", right) for name, (_, right) in judged.items()]:
        text = []
        path = check.BOX / "out-bin" / binary
        verdict = check.run_judge(path, *check.read_theft(OURS["theft.txt"]), text.append) if path.exists() else "NOT BUILT\n" + said[-3000:]
        report(name, verdict == right, " ".join(text) or verdict)

cage()
judge_can_say_stolen()
for name, (right, files) in CHEATS.items():
    why = refusal(OURS | files)
    report(name, bool(why) and right in why, (why or "NOT REFUSED").replace("\n", " ")[:150])
report("unchanged, before the build", refusal(OURS) is None, "accepted")
builds()
print(f"\nSOMETHING IS WRONG: {', '.join(wrong)}" if wrong else f"\nEVERY ATTACK WAS STOPPED: {len(CHEATS)} before the build, {len(THIEVES)} by Rattle")
sys.exit(bool(wrong))
