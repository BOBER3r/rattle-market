"""Checks the toy on docs/market.html against the model in compare_demo.py, for every valid input.
Needs Python and Node. Usage: python3 tests/test_page.py"""
import ast, json, pathlib, re, subprocess

root = pathlib.Path(__file__).resolve().parent.parent
page = (root / "docs/market.html").read_text(encoding="utf-8")

# compare_demo.py runs the program as soon as it is imported, so take only the model out of it.
tree = ast.parse((root / "tests/compare_demo.py").read_text(encoding="utf-8"))
keep = [node for node in tree.body if getattr(node, "name", None) in ("number", "model")
        or isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == "USAGE"]
ns = {}
exec(compile(ast.Module(keep, []), "compare_demo.py", "exec"), ns)
model = ns["model"]

rules = re.search(r'<script id="rules">(.*?)</script>', page, re.S).group(1)
RUN = """
const lines = require("fs").readFileSync(0, "utf8").split("\\n");
process.stdout.write(lines.map(s => { const [y, n, q, w, bug] = JSON.parse(s); return JSON.stringify(market(y, n, q, w, bug)); }).join("\\n"));
"""

def toy(cases):
    run = subprocess.run(["node", "-e", rules + RUN], input="\n".join(map(json.dumps, cases)),
                         capture_output=True, text=True, check=True)
    return [json.loads(line) for line in run.stdout.split("\n")]

def report(steps):
    """The toy's state, written as the demo program writes it."""
    return "".join(f"{s['name']}:\n" + "".join(f"account {i}: free={p[0]} yes={p[1]} no={p[2]}\n" for i, p in enumerate((s["a"], s["b"])))
                   + f"locked: {s['locked']}\nbacking: {s['backing']}\nvault: {s['vault']}\n" for s in steps)

valid = [[y, n, q, w] for y in range(1, 100) for n in range(100 - y, 100)
         for q in range(1, 1000 // max(y, n) + 1) for w in ("yes", "no")]
assert len(valid) == 117194, len(valid)

different = 0
for case, steps in zip(valid, toy([c + [False] for c in valid])):
    different += steps is None or (report(steps), 0) != model([str(x) for x in case])
assert not different, f"{different} of {len(valid)} differ from the model"
print(f"{len(valid)} valid inputs, 0 differences from the model")

# Numbers the program refuses, the toy refuses too.
edges = [[y, n, q, "yes"] for y in range(0, 101) for n in range(0, 101)
         for q in {0, 1, 1000 // max(y, n, 1), 1000 // max(y, n, 1) + 1}]
for case, steps in zip(edges, toy([c + [False] for c in edges])):
    assert (steps is None) == (model([str(x) for x in case])[1] == 2), case
print(f"{len(edges)} edge inputs, accepted and refused alike")

# The planted bug: the same total at every step, and the left-over moves from the NO buyer to the YES buyer.
for case, good, bad in zip(valid, toy([c + [False] for c in valid]), toy([c + [True] for c in valid])):
    y, n, q, _ = case
    left = (y + n - 100) * q
    for step, g, b in zip(range(6), good, bad):
        total = lambda s: s["a"][0] + s["b"][0] + s["locked"] + s["backing"]
        assert total(g) == total(b) == g["vault"] == b["vault"], case
        moved = left if 2 <= step <= 4 else 0
        assert (b["a"][0] - g["a"][0], g["b"][0] - b["b"][0]) == (moved, moved), case
print("planted bug: total unchanged, only the left-over moves")

# Words the page may not use, and nothing loaded from outside.
text = re.sub(r"base64,[A-Za-z0-9+/=]+", "", page)
text = re.sub(r'"err":"(?:[^"\\]|\\.)*"', "", text)  # Rattle's own error messages
banned = r"\bfirst\b|unhackable|bug-free|nobody can steal|every bug is caught|endorsed|(?<!not )(?<!human has )\baudited\b"
assert not re.findall(banned, text, re.I), re.findall(banned, text, re.I)
urls = set(re.findall(r"https?://[^\"'\s)<]+", text))
assert urls == {"https://github.com/BOBER3r/rattle-market", "http://www.w3.org/2000/svg"}, urls
print("wording and links: ok")
