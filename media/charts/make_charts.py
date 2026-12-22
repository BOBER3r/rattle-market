"""Draws the two charts in the README, each for light and dark pages. Standard library only.

    python3 media/charts/make_charts.py

The bars are read from the newest log in receipts/. The lines are counted here from the bets of the story."""
import pathlib, re

here = pathlib.Path(__file__).resolve().parent
receipt = max((here.parent.parent / "receipts").glob("*.log"))
W = 860
THEMES = {
    "light": dict(bg="#ffffff", ink="#191919", ink2="#666666", grid="#e7e7e7", axis="#c2c2c2", blue="#257de0", orange="#f47230"),
    "dark": dict(bg="#0d1117", ink="#efefef", ink2="#9c9c9c", grid="#262c36", axis="#474d57", blue="#338ced", orange="#e76624"),
}


def text(x, y, s, fill, size=13, anchor="start", weight=400):
    s = s.replace("&", "&amp;").replace("<", "&lt;")
    return f'<text x="{x:g}" y="{y:g}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" font-weight="{weight}">{s}</text>'


def line(x1, y1, x2, y2, stroke, width=1, more=""):
    return f'<line x1="{x1:g}" y1="{y1:g}" x2="{x2:g}" y2="{y2:g}" stroke="{stroke}" stroke-width="{width}"{more}/>'


def save(name, theme, height, title, subtitle, parts):
    t = THEMES[theme]
    head = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" height="{height}" role="img" '
            f'font-family="-apple-system,BlinkMacSystemFont,\'Segoe UI\',Helvetica,Arial,sans-serif"><title>{title}</title>')
    body = [head, text(0, 20, title, t["ink"], 17, weight=600), text(0, 42, subtitle, t["ink2"])] + parts + ["</svg>"]
    (here / f"{name}-{theme}.svg").write_text("\n".join(body) + "\n", encoding="utf-8")


# The story: what the casino has lost if the market ends in the worst way, after each step.
def story(checked):
    limit, taken, paid, bets, losses = 300, 0, 0, [], [0]

    def due(bets):
        return max(sum(b[2] for b in bets if b[0] == "yes"), sum(b[2] for b in bets if b[0] == "no"), sum(b[1] for b in bets))
    for bet in (("no", 281, 500), ("yes", 500, 1000)):
        bets.append(bet)
        taken += bet[1]
        assert paid + due(bets) <= limit + taken  # both bets pass the check
        losses.append(paid + due(bets) - taken)
    if not checked or paid + 160 + due(bets[1:]) <= limit + taken:
        paid, bets = paid + 160, bets[1:]
    losses.append(paid + due(bets) - taken)
    paid += 1000  # YES wins
    return losses + [paid - taken]


def draw_story(theme):
    t, careless, proved = THEMES[theme], story(False), story(True)
    assert (careless, proved) == ([0, 219, 219, 379, 379], [0, 219, 219, 219, 219])
    left, right, top, bottom, most = 44, 690, 104, 340, 400
    y = lambda v: bottom - (bottom - top) * v / most
    slot = (right - left - 40) / 4
    x = lambda i: left + 40 + slot * (i - 1)  # where step i starts
    parts = [f'<rect x="0" y="58" width="12" height="12" rx="3" fill="{t["orange"]}"/>', text(18, 69, "Limit checked only on bets", t["ink2"]),
             f'<rect x="206" y="58" width="12" height="12" rx="3" fill="{t["blue"]}"/>', text(224, 69, "Proved rules", t["ink2"])]
    for v in range(0, most + 1, 100):
        parts += [line(left, y(v), right, y(v), t["axis"] if v == 0 else t["grid"]), text(left - 8, y(v) + 4, str(v), t["ink2"], 12, "end")]
    for losses, color in ((careless, t["orange"]), (proved, t["blue"])):
        path = f"M{left},{y(0):g}" + "".join(f" H{x(i):g} V{y(v):g}" for i, v in enumerate(losses) if i) + f" H{right}"
        if losses is careless:
            parts.append(f'<rect x="{x(3):g}" y="{y(379):g}" width="{right - x(3):g}" height="{y(300) - y(379):g}" fill="{color}" opacity="0.14"/>')
        parts.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2.5" stroke-linejoin="round"/>')
        parts.append(f'<circle cx="{right}" cy="{y(losses[-1]):g}" r="5" fill="{color}" stroke="{t["bg"]}" stroke-width="2"/>')
    parts += [line(left, y(300), right, y(300), t["ink2"], 1.5, ' stroke-dasharray="6 4"'), text(right + 14, y(300) + 5, "Limit 300", t["ink2"]),
              text(right + 14, y(379) + 5, "Lost 379", t["ink"], 15, weight=600), text(right + 14, y(219) + 5, "Lost 219", t["ink"], 15, weight=600)]
    for i, (a, b) in enumerate((("NO bets 281", "to get 500"), ("YES bets 500", "to get 1000"), ("NO asks for 160", "to cash out"), ("YES wins", "and gets 1000")), 1):
        middle = x(i) + slot / 2
        parts += [text(middle, bottom + 22, a, t["ink"], 13, "middle"), text(middle, bottom + 39, b, t["ink2"], 12, "middle")]
    save("story", theme, 392, "The cash-out that nobody checked", "The casino's loss if the market ends in the worst way, after each step", parts)


BUGS = {
    "cash_out_over_limit": "Skip the limit on a cash-out", "refunds_left_out": "Forget refunds in the limit",
    "smaller_side": "Count the smaller side", "claim_twice": "Pay a winner twice", "loser_paid": "Pay the loser",
    "claim_pays_stake": "Pay a winner only the stake", "cash_out_keeps_sums": "Keep a cashed-out bet in the sums",
    "cash_out_closes_bet_0": "Cash-out closes the wrong bet", "resolve_flips_winner": "Record the wrong winner",
    "canceled_pays_payout": "Refund the payout, not the stake", "place_ignores_side": "Ignore the bet's side in the limit",
}


def draw_bugs(theme):
    t, log = THEMES[theme], receipt.read_text(encoding="utf-8")
    rows = re.findall(r"^house_replay_(\w+): differs from the model in (\d+) of 500 houses$", log, re.M)
    refused = set(re.findall(r"^RESULT ok\s+house_(\w+)/house refused", log, re.M))
    assert {name for name, _ in rows} == set(BUGS) == refused
    left, right, top, step = 240, 800, 72, 27
    x = lambda v: left + (right - left) * v / 500
    bottom = top + step * len(rows)
    parts = []
    for v in range(0, 501, 100):
        parts += [line(x(v), top, x(v), bottom, t["axis"] if v == 0 else t["grid"]), text(x(v), bottom + 18, str(v), t["ink2"], 12, "middle")]
    for i, (name, n) in enumerate(sorted(rows, key=lambda r: -int(r[1]))):
        n, y = int(n), top + step * i + 6
        w = x(n) - left
        parts += [text(left - 10, y + 12, BUGS[name], t["ink"], 13, "end"),
                  f'<path d="M{left},{y} h{w - 4:g} a4,4 0 0 1 4,4 v8 a4,4 0 0 1 -4,4 h{4 - w:g} z" fill="{t["blue"]}"/>',
                  text(left + w + 8, y + 12, str(n), t["ink"], 13, weight=600)]
    save("bugs", theme, bottom + 28, "The same bugs without a proof: in how many of 500 random casinos did they show?",
         "Rattle refused all 11 before anything ran. These copies have no proof, so they build and can be run.", parts)


for theme in THEMES:
    draw_story(theme)
    draw_bugs(theme)
