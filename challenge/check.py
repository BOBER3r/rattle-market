"""Checks a submission to the "steal a coin" challenge. Runs only inside the container that prove.sh starts.

check.py prime    builds the repo's own market and judge once, and keeps the result for later runs
check.py judge    frozen parts -> build with proofs -> run the operations -> compare with the rules
Ends with 0 for STOLEN, 10 for NOTHING STOLEN, 20 for REFUSED. Anything else is no verdict."""
import hashlib, json, os, pathlib, re, resource, shutil, stat, subprocess, sys, unicodedata

REPO, BOX, WARM = pathlib.Path("/repo"), pathlib.Path("/tmp/box"), pathlib.Path("/warm/box.tar")
WORK, REGISTRY = BOX / "work", BOX / "registry"
sys.path.insert(0, str(REPO / "tests"))
from contract_model import EMPTY, NO, NONE, YES, run       # the rules of SPEC.md, as a program

MATH = "≡≢≤≥→←↔↦×⊎∷λℕ⊤⊥∙"
BANNED = set("""asm async await builtin const dyn enum extern fn ghost impl macro macro_rules mod pub spec static struct trait
    type union unsafe unproved use""".split())
# The words that `!` may follow without being a macro's name. `prove!` is a statement for the prover, and is never run.
BEFORE_NOT = set("break else if in match prove return while".split())

class Refused(Exception):
    pass

def printable(text):
    return "".join(c if c == "\n" or c.isprintable() else " " for c in text)

# ---------- 1. The files

def read_submission(top):
    """Returns {path: text}. Only plain files with expected names, and nothing is followed."""
    files = {}
    def visit(folder, prefix):
        for entry in sorted(os.scandir(folder), key=lambda e: e.name):
            name, mode = prefix + entry.name, entry.stat(follow_symlinks=False).st_mode
            if name == "proofs" and stat.S_ISDIR(mode):
                visit(entry.path, "proofs/")
            elif not re.fullmatch(r"lib\.rt|theft\.txt|proofs/[A-Z][A-Za-z0-9]{0,40}\.antt", name, re.ASCII):
                raise Refused(f"unexpected file {name[:80]!r}: a submission is lib.rt, theft.txt and proofs/NAME.antt")
            elif not stat.S_ISREG(mode):
                raise Refused(f"{name} is a link or a special file")
            elif len(files) == 40 or entry.stat(follow_symlinks=False).st_size > 500_000:
                raise Refused("at most 40 files of 500 kB")
            else:
                try:
                    files[name] = pathlib.Path(entry.path).read_bytes().decode("utf-8")
                except UnicodeDecodeError:
                    raise Refused(f"{name} isn't UTF-8")
    visit(top, "")
    for name in ("lib.rt", "theft.txt", "proofs/Lib.antt"):
        if name not in files:
            raise Refused(f"{name} is missing")
    return files

# ---------- 2. The frozen parts

def split(text):
    """[frozen, body, frozen, body, .., rest]. A body is what stands between a line `{` and the next line `}`."""
    return re.split(r"(?ms)^\{\n(.*?)^\}\n", text)

def check_code(text, where):
    for number, line in enumerate(text.split("\n"), 1):
        def refuse(why):
            raise Refused(f"{where}, line {number}: {why}: {printable(line.strip())[:100]}")
        for c in line:
            if not (" " <= c <= "~" or c in MATH) or c in "\"'#$`\\":
                refuse(f"{c!r} (U+{ord(c):04X}) isn't allowed in code that you change")
        if re.search(r"//|/\*|--|\{-", line):
            refuse("comments aren't allowed in code that you change")
        for word in re.findall(r"\w+", line):
            if word in BANNED:
                refuse(f"`{word}` isn't allowed")
    for word in re.findall(r"(\w+)\s*!(?!=)", text):       # over the whole text, since `!` may be on the next line
        if word not in BEFORE_NOT:
            raise Refused(f"{where}: `{word}!`: the only macro allowed is prove!")
    closes, stack = {")": "(", "]": "[", "}": "{"}, []
    for c in text:
        if c in "([{":
            stack.append(c)
        elif c in closes and (not stack or stack.pop() != closes[c]):
            raise Refused(f"{where}: brackets don't match")
    if stack:
        raise Refused(f"{where}: brackets don't match")

def check_library(ours, theirs):
    """Everything but the function bodies has to be ours, byte for byte. New private functions may follow at the end."""
    a, b = split(ours), split(theirs if theirs.endswith("\n") else theirs + "\n")
    count = len(a) // 2
    names = [re.findall(r"^(?:pub )?fn (\w+)", frozen, re.M)[-1] for frozen in a[:-1:2]]
    for i in range(count):
        if 2 * i >= len(b) or a[2 * i] != b[2 * i]:
            x, y = a[2 * i].split("\n"), (b[2 * i] if 2 * i < len(b) else "").split("\n")
            k = next((k for k, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
            raise Refused(f"lib.rt differs from settle/src/lib.rt outside the function bodies, at or before `{names[i]}`:\n"
                          f"  ours:  {(x + [''])[k]}\n  yours: {printable((y + [''])[k])[:200]}")
        if len(b) <= 2 * i + 1:
            raise Refused(f"lib.rt has no body for `{names[i]}`")
        check_code(b[2 * i + 1], f"the body of `{names[i]}`")
    for i in range(2 * count, len(b) - 1, 2):
        header = re.fullmatch(r"\n(?:#\[total\]\n)?fn (my_[a-z0-9_]+)(\(.*)\n", b[i], re.S | re.A)
        if not header:
            raise Refused("after the last function, only private functions named my_NAME may follow, each as\n"
                          "  an empty line, #[total] if you want it, `fn my_NAME(..) -> ..` with its clauses, a line `{`, the body, a line `}`")
        check_code(header[2], f"the header of `{header[1]}`")
        check_code(b[i + 1], f"the body of `{header[1]}`")
    if b[-1]:
        raise Refused(f"unexpected text at the end of lib.rt: {printable(b[-1].strip())[:100]}")

def check_proof(name, text):
    for number, line in enumerate(text.split("\n"), 1):
        for c in line:
            if c != " " and unicodedata.category(c)[0] in "CZ":
                raise Refused(f"{name}, line {number}: invisible character U+{ord(c):04X}")
        if re.search("axiom|postulate|sorry", line, re.I):
            raise Refused(f"{name}, line {number}: axioms aren't allowed, even in a comment")
        if re.search(r"\{!|(?<![\w?])\?", line):
            raise Refused(f"{name}, line {number}: a hole, `?` or `{{!`, isn't allowed, even in a comment")

# ---------- 3. The operations

NUMBER, SIDE, SIDES = "number", "side", {"yes": YES, "no": NO}
OPERATIONS = {"deposit": (NUMBER,) * 2, "withdraw": (NUMBER,) * 2, "place": (NUMBER, SIDE, NUMBER, NUMBER), "cancel": (NUMBER,),
              "match": (NUMBER,) * 3, "resolve": (SIDE,), "redeem": (NUMBER,)}

def read_theft(text):
    """Returns the number of accounts and [(line, operation, arguments)]."""
    lines = [line for line in text.split("\n") if line.strip()]
    first = re.fullmatch(r"new ([0-9]{1,2})", lines[0] if lines else "")
    if not first or int(first[1]) > 16:
        raise Refused("theft.txt has to start with `new COUNT`, for at most 16 accounts")
    if len(lines) > 301:
        raise Refused("theft.txt has more than 300 operations")
    steps = []
    for line in lines[1:]:
        name, *words = line.split(" ")
        kinds = OPERATIONS.get(name, ())
        if not kinds or len(words) != len(kinds) or not all(
                word in SIDES if kind is SIDE else re.fullmatch("[0-9]{1,20}", word) and int(word) < 2**64
                for word, kind in zip(words, kinds)):
            raise Refused(f"theft.txt: not an operation: {printable(line)[:100]!r}")
        steps.append((line, name, tuple(SIDES[w] if w in SIDES else int(w) for w in words)))
    return int(first[1]), steps

def expected(count, steps):
    """What the judge prints if the market keeps to the rules, as one block of lines for each operation."""
    side = {NONE: "none", YES: "yes", NO: "no"}
    state, places = ((EMPTY,) * count, (), NONE, 0, 0), 0
    def show():
        accounts, orders, outcome, backing, vault = state
        return ([f"account {i}: free {free} yes {yes} no {no}" for i, (free, yes, no) in enumerate(accounts)] + [f"account {count}: none"]
                + [f"order {i}: owner {who} {side[s]} price {price} remaining {left}" for i, (who, s, price, left) in enumerate(orders)]
                + [f"order {i}: none" for i in range(len(orders), places + 1)]
                + [f"outcome: {side[outcome]}", f"backing: {backing}", f"vault: {vault}"])
    blocks = [("new", show())]
    for line, name, arguments in steps:
        places += name == "place"
        (kind, value), state = run(state, name, arguments)
        answer = value if kind == "Err" else "ok" if value == "tt" else f"ok {value}"
        blocks.append((line, [f"{name}: {answer}"] + show()))
    return blocks

# ---------- 4. The build and the run

def bazel(*words, prime=False):
    """A judged run starts from the kept build, with an empty disk cache of its own. Without one Bazel would build all again."""
    caches = ["--repo_contents_cache=", "--lockfile_mode=update", "--remote_download_outputs=all"]
    caches += ["--disk_cache=/root/.cache/disk", "--repository_cache=/root/.cache/bazel/_bazel_root/cache/repos/v1"] if prime else [
        f"--disk_cache={BOX}/disk", f"--repository_cache={REGISTRY}"]
    return subprocess.run(["bazel", f"--output_user_root={BOX}/bazel", words[0], *caches, *words[1:]], cwd=WORK,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

def build(prime=False):
    return bazel("build", "--color=no", "--curses=no", "--noshow_progress", f"--symlink_prefix={BOX}/out-", "//settle", "//judge", prime=prime)

def lay_out(library=None, proofs=None):
    """The crate that is built: our files, but for the library's text and the proofs of a submission."""
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    for name in ("MODULE.bazel", ".bazelrc", ".bazelversion"):
        shutil.copyfile(REPO / name, WORK / name)
    shutil.copyfile("/rattle/rattle/MODULE.bazel.lock", WORK / "MODULE.bazel.lock")
    plain = {"copy_function": shutil.copyfile}
    shutil.copytree(REPO / "challenge/judge", WORK / "judge", **plain)
    shutil.copytree(REPO / "conserve", WORK / "conserve", **plain)
    shutil.copytree(REPO / "settle", WORK / "settle", **plain)
    if library is not None:
        (WORK / "settle/src/lib.rt").write_text(library)
        shutil.rmtree(WORK / "settle/proofs")
        (WORK / "settle/proofs").mkdir()
        for name, text in proofs.items():
            (WORK / "settle" / name).write_text(text)

def prime():
    print("Building the market and the judge once, for all later runs. This can take an hour and prints nothing until it ends.", flush=True)
    lay_out()
    result = build(prime=True)
    if result.returncode:
        sys.exit(result.stdout.decode(errors="replace") + "the repo's own market doesn't build")
    bazel("shutdown", prime=True)
    kept = pathlib.Path("/root/.cache/bazel/_bazel_root/cache/repos/v1/content_addressable/sha256")
    # Bazel reads the registry's files and Rattle's small dependencies again in each run. The big ones are unpacked already.
    for entry in kept.iterdir():
        if all(file.stat().st_size < 10_000_000 for file in entry.iterdir()):
            shutil.copytree(entry, REGISTRY / "content_addressable/sha256" / entry.name)
    subprocess.run(["tar", "-cf", f"{WARM}.new", "--exclude=sandbox", "-C", BOX, "bazel", "registry"], check=True)
    os.replace(f"{WARM}.new", WARM)

def errors(output):
    lines = printable(output.decode(errors="replace")).split("\n")
    return "\n".join("  " + line[:200] for line in [line for line in lines if line.startswith("error")][:12])

def check(files):
    """All that is done before anything of the submission is built."""
    check_library((REPO / "settle/src/lib.rt").read_text(), files["lib.rt"])
    proofs = {name: text for name, text in files.items() if name.startswith("proofs/")}
    for name, text in proofs.items():
        check_proof(name, text)
    return proofs, *read_theft(files["theft.txt"])

def judge(files, say=print):
    """Returns STOLEN, NOTHING STOLEN or UNCLEAR."""
    proofs, count, steps = check(files)
    say("ok   the frozen parts are untouched")
    lay_out(files["lib.rt"], proofs)
    result = build()
    if result.returncode:
        # Only a step on the submission's own crate counts as a refusal. Anything else is a fault of ours.
        if not re.search(rb"^ERROR: \S*/(?:settle|judge)/BUILD\.bazel:\d+:\d+: .* of //(?:settle|judge)\S* failed: \(Exit", result.stdout, re.M):
            sys.exit(printable(result.stdout.decode(errors="replace"))[-5000:] + "\nNO VERDICT. The build didn't get to a verdict.")
        raise Refused("Rattle doesn't accept it:\n" + errors(result.stdout))
    say("ok   it builds with its proofs")
    return run_judge(BOX / "out-bin/judge/judge", count, steps, say)

def run_judge(binary, count, steps, say=print):
    words = [word for line, _, _ in steps for word in line.split(" ")]
    with open(BOX / "said", "wb") as said:
        limits = lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (50_000_000, 50_000_000))
        try:
            status = subprocess.run([binary, str(count), *words], stdout=said, stderr=subprocess.DEVNULL,
                                    cwd="/", env={}, timeout=60, preexec_fn=limits).returncode
        except subprocess.TimeoutExpired:
            status = "out of time"
    # Only whole lines count.
    return compare(expected(count, steps), (BOX / "said").read_bytes().decode(errors="replace").split("\n")[:-1], status, say)

def compare(blocks, lines, status, say=print):
    at = 0
    for i, (operation, block) in enumerate(blocks):
        for right in block:
            if at == len(lines):
                say(f"NOTHING STOLEN. The program stopped at operation {i}, `{operation}` ({status}). That isn't a theft.")
                return "NOTHING STOLEN"
            if lines[at] != right:
                say(f"STOLEN at operation {i}, `{operation}`\n  the rules say:    {right}\n  this market says: {printable(lines[at])[:200]}")
                return "STOLEN"
            at += 1
    if at < len(lines) or status != 0:
        say(f"UNCLEAR. Every operation is right, but then the program said more or failed ({status}). A person has to look.")
        return "UNCLEAR"
    say(f"NOTHING STOLEN. {len(blocks) - 1} operations, and every coin is where SPEC.md puts it.")
    return "NOTHING STOLEN"

def digest(files):
    return hashlib.sha256(json.dumps(sorted(files.items())).encode()).hexdigest()[:16]

def unpack():
    BOX.mkdir()
    subprocess.run(["tar", "--warning=no-timestamp", "-xf", WARM, "-C", BOX], check=True)

if __name__ == "__main__":
    if sys.argv[1] == "prime":
        prime()
        sys.exit()
    frozen = [p for d in ("settle", "conserve", "challenge/judge") for p in (REPO / d).rglob("*") if p.is_file()] + [
        REPO / n for n in ("MODULE.bazel", ".bazelrc", ".bazelversion", "challenge/check.py", "tests/contract_model.py")]
    print("rules     ", digest({str(p.relative_to(REPO)): p.read_text() for p in frozen}))
    try:
        files = read_submission("/submission")
        print("submission", digest(files), flush=True)
        check(files)
        unpack()
        sys.exit({"STOLEN": 0, "NOTHING STOLEN": 10}.get(judge(files), 1))
    except Refused as why:
        print(f"REFUSED. {why}")
        sys.exit(20)
