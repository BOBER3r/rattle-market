# rattle-market

A casino core that can't lose more than its limit, and a prediction market where the proof says who holds every coin. Both are written in [Rattle](https://github.com/anthropics/rattle), Anthropic's open-source language for verified programs.

[![Written in Rattle](https://img.shields.io/badge/written_in-Rattle-257de0.svg)](https://github.com/anthropics/rattle)
[![Planted bugs: 29 of 29 refused](https://img.shields.io/badge/planted_bugs-29_of_29_refused-0aac23.svg)](#results)
[![Status: research preview, not audited](https://img.shields.io/badge/status-research_preview,_not_audited-f47230.svg)](#honest-limits)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

[![Two bets pass the limit check, nobody checks the cash-out, and the glass casino breaks at a loss of 379. Then the proved casino refuses the cash-out and loses 219.](media/hero.webp)](https://bober3r.github.io/rattle-market/)

The film at double speed. [The full one](media/house.mp4) takes 28 seconds. **[Try to break the limit yourself, in your browser →](https://bober3r.github.io/rattle-market/)**

| 29 of 29 | 1,408,493 operations | 179,500 states | 379 → 219 |
|:---:|:---:|:---:|:---:|
| planted bugs that Rattle refused to build | compared with separate models, 0 differences | of five small markets, all that can be reached, 0 broken rules | the casino's loss without and with the proved rules, at a limit of 300 |

The code comes with a proof that it keeps its promises. If Rattle can't check that proof, for every possible input, the code doesn't build.

It's a research preview, and no human has audited it. Don't use it with real money. See [Honest limits](#honest-limits).

[Why this matters](#why-this-matters) · [When Rattle says no](#when-rattle-says-no) · [What is proved](#what-is-proved) · [Results](#results) · [Honest limits](#honest-limits) · [Quick start](#quick-start) · [Steal a coin](#steal-a-coin) · [Layout](#layout)

## Why this matters

A casino may lose 300. It takes two bets, checks the limit at each one, and could lose 219 at most. Then it pays one player 160 to cash out early. Nobody checks the limit, since that isn't a bet. The other player wins, and the casino has lost 379.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="media/charts/story-dark.svg">
  <img alt="The casino's worst loss after each step. Both versions stand at 219 after the two bets. With the limit checked only on bets, the cash-out takes it to 379, over the limit of 300. With the proved rules the cash-out is refused and the loss stays at 219." src="media/charts/story-light.svg" width="860">
</picture>

Every single bet was fine. The mistake is in the step that nobody thought of as a risk.

Here the limit isn't a check that somebody has to remember. It's a part of the type `House`, so every operation has to prove it again:

```
ghost covered: { paid + specs.total_due markets ≤ limit + taken },
```

In words: what the casino has paid, plus the most it may still have to pay, is never more than its limit plus the stakes it took in.

| Operation | Can the limit refuse it? |
|---|---|
| Take a bet | Yes |
| Pay a cash-out | Yes. This is the check that was missing in the story |
| End a market with a winner, or cancel it | No |
| Pay a winning bet, or refund a canceled one | No. A winner is never turned away because of the limit |

<table>
<tr>
<td width="50%"><img alt="The demo with the limit checked only on bets: the cash-out went through and the casino can lose 379, over the limit by 79" src="media/demo-bets.png"></td>
<td width="50%"><img alt="The demo with the proved rules: the cash-out is refused and the casino can lose 219, within the limit" src="media/demo-proved.png"></td>
</tr>
<tr>
<td align="center">Limit checked only on bets</td>
<td align="center">Proved rules</td>
</tr>
</table>

This is [the demo page](https://bober3r.github.io/rattle-market/), after the same three steps. It's a JavaScript copy of the rules, and nothing about the page itself is proved.

## When Rattle says no

One of the planted bugs makes the check on a cash-out useless. `amount - amount` is always 0, so it never refuses:

```diff
-    if amount > house.limit + house.taken - house.paid - others - due(after) {
+    if amount - amount > house.limit + house.taken - house.paid - others - due(after) {
         return Err(Error::OverLimit);
     }
```

That's still ordinary code that would run. Rattle refuses to build it, and names numbers for which the proof fails: a cash-out of 1, with 0 everywhere else. From [the log](receipts/2026-12-22.log), shortened:

```
error: `omega`: the goal does not follow from what it read. All of that holds, and the goal fails,
       at `known.args.amount` = 1, and 0 for every other atom.

error: `cash_out` has goals that its tactic doesn't prove
   --> house_cash_out_over_limit/house/src/lib.rt:133:1
```

```mermaid
flowchart LR
    C["Code and its promises<br/>src/lib.rt"] --> R{"Rattle:<br/>do the promises hold<br/>for every input?"}
    P["Proofs<br/>proofs/"] --> R
    R -->|no| X["It doesn't build"]
    R -->|yes| B["Compiled library"]
    B --> T["Compared with a<br/>separate model in Python"]
```

The casino is 355 lines of code and promises, and 1,346 lines of specs, lemmas and proofs. AI agents wrote both. Rattle checks the proofs, so you don't have to trust the agents about them. You do have to read the promises.

## What is proved

**The casino (`house/`)** takes the other side of every bet, on any number of YES/NO markets.

- **It never loses more than its limit**, however the bets, cash-outs and markets go. What it has paid out is never more than its limit plus the stakes it took in.
- **Winners can be paid.** Once a market has ended, every unpaid bet on the winning side can be claimed for its full payout.
- **Markets can end.** Any open market can be resolved or canceled. Refunds count against the limit too, and an unpaid bet on a canceled market gets its whole stake back.

**The market (`settle/`)** holds the coins of a YES/NO prediction market.

- **Every operation does exactly what its contract says.** It either makes that change, or returns the error in its contract and changes nothing.
- **Free, locked and backing coins always add up to the vault.**
- **The contract names who holds every coin**, because a total isn't enough. Swap two words in the matching code and 50 coins go to the wrong person, while the total is still 2000. Here that code doesn't build. There is [a film](media/market.mp4) and [a page](https://bober3r.github.io/rattle-market/market.html) about it.

**The demo program (`market_demo/`)** runs one whole market. For any arguments, if it returns, it either wrote exactly the specified report, or a write failed and it exited with 1.

**The lemma library (`conserve/`)** has nine lemmas about totals over a list, for proving that a ledger, a pool or a quota loses nothing. You can [use them in your own Rattle code](conserve/README.md).

<details>
<summary><b>Where to find each promise, and what a library's proof doesn't cover</b></summary>

<br>

- [`house_client/`](house_client/src/lib.rt) states the casino's promises about the real functions. [`Examples.antt`](house/lemmas/Examples.antt) proves, with the bets of the story above, that the unchecked cash-out breaks the limit and that the real rule refuses it. A second example shows a limit that forgets refunds, and breaks. [HOUSE.md](HOUSE.md) has the design, and [house/README.md](house/README.md) says what to check by eye.
- The market's totals belong to its type too:

  ```
  ghost listed: { specs.Listed accounts orders },
  ghost paired: { outcome ≡ None → specs.total_yes accounts ≡ specs.total_no accounts },
  ghost backed: { backing ≡ 100 * specs.claims outcome accounts },
  ghost conserved: { specs.total_free accounts + specs.escrow orders + backing ≡ vault },
  ```

  [SPEC.md](SPEC.md) has its full rules and the awkward cases. [CONTRACTS.txt](CONTRACTS.txt) has its exact contracts.
- The [demo's specification](market_demo/specs/Lib.antt) is plain arithmetic that you can check by hand. From the library it takes only the type for YES and NO.
- A library's proof isn't a finished program's proof. Rattle's threat model says to rely on a library's contracts only through a verified program that uses it. The market's demo is one, but it never cancels an order and shows no partial fill, self-trade or refused operation. Those are proved in the library only. The casino has no such program yet.
- The market uses six of the nine lemmas, the casino four, and [`examples/pool`](examples/pool), a small shared quota, uses four.

</details>

## Results

`./prove.sh test` runs everything below. The output of one run is in [receipts/2026-12-22.log](receipts/2026-12-22.log), with a hash of every file in the repo.

### Planted bugs

| Where | Bugs, for example | Refused |
|---|---|---:|
| Casino | skip the limit on a cash-out, forget refunds, pay a winner twice, pay the loser | **12 of 12** |
| Market | cancel twice, redeem twice, pay the wrong person | **8 of 8** |
| Demo program | pay the loser, hide locked coins, accept bad prices | **7 of 7** |
| Pool example | lose a unit, charge the wrong user | **2 of 2** |
| Harmless rewrites, as a control | the same code, written differently | 5 of 5 build |

Are those real bugs? Eleven of the casino's twelve change its code. We built the same eleven without a proof and ran each one on 500 random casinos:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="media/charts/bugs-dark.svg">
  <img alt="In how many of 500 random casinos each bug showed: cashed-out bet kept in the sums 361, wrong winner recorded 355, refunds forgotten 342, smaller side counted 330, wrong bet closed 322, winner paid twice 270, limit skipped on a cash-out 259, winner paid only the stake 161, loser paid 154, payout refunded instead of the stake 144, bet's side ignored 104." src="media/charts/bugs-light.svg" width="860">
</picture>

Each one showed in at least 104 of them. So good random tests find these bugs as well. The difference is that a test covers the cases that it ran, and the proof covers every input.

The twelfth bug drops a promise from `claim` as well as the code behind it. `house/` alone still builds then, and `house_client/` is refused.

### Compared with separate models

| What | Inputs | Differences |
|---|---:|---:|
| Casino, 3,000 random casinos | 187,413 operations | **0** |
| Market, 3,000 random markets | 171,914 operations | **0** |
| Market, one full order book | 1,049,166 operations | **0** |
| Demo program, 2,762 whole markets among the inputs | 5,013 inputs | **0** |
| The market's contracts, every reachable state of five small markets | 179,500 states | **0** violations |

The same comparisons noticed every copy with a bug: 11 of 11 casinos and 3 of 3 markets.

<details>
<summary><b>The fine print of these tests</b></summary>

<br>

- The casino and the market are compared through `replay/` and `house_replay/`, programs that read operations and print what each did. They are proved never to panic, but nothing about what they read or print is proved.
- A refused bug isn't proof that every bug is refused, and [SPEC.md](SPEC.md) names one that isn't.
- The two bugs in the market's matching code are refused where a handwritten proof stops fitting. So [Refute.antt](settle/lemmas/Refute.antt) proves separately, on an example, that the contract forbids what they do. Eight of the casino's bugs are also refused in handwritten proofs. For those, the comparison shows that each one changes what the casino does.
- The charts are drawn by [`media/charts/make_charts.py`](media/charts/make_charts.py), and the bars come from the log.

</details>

## Honest limits

- **You have to trust Rattle.** It's a research preview itself, and not security audited. That covers its front end, its definitions and standard library contracts, its proof checker, its model of the processor and Linux, the compiler binary and the build. Rattle lists it all under [What is trusted](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md#what-is-trusted), and some of its known holes next to it.
- **You have to trust a compiler binary that isn't official.** It's a prebuilt one, pinned by its SHA-256 (`f33002fb…`). The hash matches the independent bootstraps reported in [anthropics/rattle#13](https://github.com/anthropics/rattle/issues/13). We haven't bootstrapped it ourselves. If you'd rather not trust it, build Rattle from source at the same commit and compare.
- **It doesn't check who may call.** There are no signatures or permissions. The program around the library has to do that.
- **It doesn't know the truth.** `resolve` believes its caller about who won.
- **It may not finish.** `new` and `place` may abort for lack of memory, and any call may overflow the stack or be very slow. The contracts can't rule that out, even for code that does it on purpose to one user. In the market, coins can get stuck that way, but not go to somebody else.
- **The casino doesn't set prices.** Any stake, payout or cash-out amount that fits the limit goes through.
- **The casino holds no money.** It counts what was taken and paid. Each `House` has its own limit.
- **The casino takes only single bets** on YES/NO markets: no parlays, fees or free bets.
- **The market doesn't promise fair or timely matching.** The caller picks which orders to match, and when.
- **The market has no early exit.** Shares can't be sold, and there is no refund if nobody ever resolves it.
- **It isn't a smart contract.** Rattle builds programs for Linux.

## Quick start

You need Docker, 40 GB of disk, 16 GB of memory and an x86-64 processor with AVX2. A Mac with Apple silicon works too, under emulation.

```bash
git clone https://github.com/BOBER3r/rattle-market
cd rattle-market
./prove.sh
```

That builds the casino, the market and the examples with their proofs. Exit code 0 is the only pass.

| Command | What it does | On a Mac with Apple silicon |
|---|---|---|
| `./prove.sh` | Checks all proofs | 9 to 15 minutes the first time, once the image is there |
| `./prove.sh run 60 45 10 yes` | Runs one whole market | about a minute |
| `./prove.sh test` | Plants the bugs and runs every comparison | about 15 minutes |
| `./prove.sh steal PATH` | Checks your entry to the challenge | 4 to 6 minutes the first time, then 1 to 3 |
| `./prove.sh steal-test` | Attacks the challenge's own rules | about 7 minutes with `all` added |

In `run`, the four arguments are the YES price, the NO price, the quantity and the winner. Two accounts deposit 1000 coins each, bid, match, get paid and withdraw. After each step the program prints the balances, the locked and backing coins and the vault.

## Steal a coin

This one is about the market. Rewrite its code and proofs any way you like, but keep the contracts word for word. If Rattle accepts your version and it then puts a single coin in the wrong place, you win.

There's no prize, and we don't claim that it can't be done. **[The rules are one page →](challenge/README.md)**

## Layout

| Path | What it is |
|---|---|
| `house/` | The casino: code, contracts, specs, lemmas and proofs |
| `house_client/` | The casino's promises, stated about the real functions |
| `settle/` | The market: code and contracts in `src/lib.rt`, their meaning in `specs/`, then `lemmas/` and `proofs/` |
| `market_demo/` | The program that runs one whole market |
| `conserve/`, `examples/pool/` | The lemma library, and a second program that uses it |
| `challenge/` | The rules of "Steal a coin" and its checker |
| `replay/`, `house_replay/` | The programs that apply operations from standard input |
| `docs/` | The demo pages, in JavaScript. `tests/test_house_page.py` and `tests/test_page.py` compare them with the models |
| `tests/` | The planted bugs, the comparisons and the models |
| `media/`, `receipts/` | The films and pictures, and the log of a full test |
| `Dockerfile` | Rattle at commit `3237c14` and its compiler, both pinned. It lowers Rattle's proof threads from 12 to 4 to save memory |

## Related work

- Garg and Sarswat, [Efficient and Verified Continuous Double Auctions](https://arxiv.org/abs/2412.08624), verify the matching itself, in Coq. Here the caller picks which orders to match, and the proof covers the coins.
- Rattle's own tests include a verified bank, and [rattle-ledger](https://github.com/relationalproof/rattle-ledger) is a small double-entry ledger proved in Rattle.

## How it was made

AI coding agents (Claude and Kimi) wrote the code, the proofs and the tests, directed by a person. Other AI agents reviewed them. The proofs are checked by Rattle, not by the agents.

This project isn't affiliated with Anthropic. Apache-2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE).
