# rattle-market

A casino core that can't lose more than its limit, and a prediction market where the proof says who holds every coin. Both are written in [Rattle](https://github.com/anthropics/rattle), Anthropic's open-source language for verified programs, and both come with a proof: if Rattle can't check that the code keeps its promises, it doesn't build.

[![A glass casino breaks as its loss passes the limit of 300](media/house-thumbnail.jpg)](media/house.mp4)

**[Try to break the limit](https://bober3r.github.io/rattle-market/)** · **[Steal a coin](challenge/README.md)** · **[Reuse the lemmas](conserve/README.md)**

A casino may lose 300. It takes two bets, checks the limit at each one, and could lose 219 at most. Then it pays one player 160 to cash out early. Nobody checks the limit, since that isn't a bet. The other player wins, and the casino has lost 379.

Leave out that check here and Rattle refuses to build the casino. With the check, the running program refuses the cash-out, the winner gets the full 1000, and the loss is 219.

> Research preview. No human has audited it. Don't use it with real money.

## Check it yourself

You need Docker, 40 GB of disk, 16 GB of memory and an x86-64 processor with AVX2. A Mac with Apple silicon works too, under emulation.

```bash
git clone https://github.com/BOBER3r/rattle-market
cd rattle-market
./prove.sh                      # builds the casino, the market and the examples with their proofs; exit 0 is the only pass
./prove.sh run 60 45 10 yes     # runs one whole market
./prove.sh test                 # plants the bugs and runs every comparison below
./prove.sh steal-test           # attacks the rules of the challenge
```

On a Mac with Apple silicon, the first build took 9 to 15 minutes once the image was there. `run` took about a minute and `test` about 15. The first `steal` took 4 minutes and later ones under 2.

In `run`, the four arguments are the YES price, the NO price, the quantity and the winner. Two accounts deposit 1000 coins each, bid, match, get paid and withdraw. After each step the program prints the balances, the locked and backing coins and the vault.

## What is proved

Everything here relies on Rattle being right. Rattle is itself a research preview and isn't security audited. What you trust covers its front end, its definitions and standard library contracts, its proof checker, its model of the processor and Linux, the compiler binary and the build. Rattle lists it all under [What is trusted](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md#what-is-trusted), and some of its known holes next to it.

**The casino (`house/`).** It takes the other side of every bet, on any number of YES/NO markets.

- However the bets, cash-outs and markets go, what it has paid out is never more than its limit plus the stakes it took in. So it never loses more than the limit. This is a part of the type `House`, and every operation has to prove it again:

```
ghost covered: { paid + specs.total_due markets ≤ limit + taken },
```

- Once a market has ended, every unpaid bet on the winning side can be claimed for its full payout. It's never refused because of the limit.
- Any open market can be resolved or canceled. Refunds count against the limit too, and an unpaid bet on a canceled market gets its whole stake back.

[`house_client/`](house_client/src/lib.rt) states these about the real functions. [`Examples.antt`](house/lemmas/Examples.antt) proves, with the bets of the story above, that the unchecked cash-out breaks the limit and that the real rule refuses it. A second example shows a limit that forgets refunds, and breaks. [HOUSE.md](HOUSE.md) has the design, and [house/README.md](house/README.md) says what to check by eye.

**The market (`settle/`).** For every input, each operation either makes exactly the change in its contract, or returns the error in its contract and changes nothing. Free, locked and backing coins always add up to the vault. That last part belongs to the type too:

```
ghost listed: { specs.Listed accounts orders },
ghost paired: { outcome ≡ None → specs.total_yes accounts ≡ specs.total_no accounts },
ghost backed: { backing ≡ 100 * specs.claims outcome accounts },
ghost conserved: { specs.total_free accounts + specs.escrow orders + backing ≡ vault },
```

**The demo program (`market_demo/`).** For any arguments, if the program returns, it either wrote exactly the specified report, or a write failed and it exited with 1. The [report's specification](market_demo/specs/Lib.antt) is plain arithmetic that you can check by hand. From the library it takes only the type for YES and NO.

The contract names who holds every coin, because a total isn't enough. Swap two words in the matching code and 50 coins go to the wrong person, while the total is still 2000. Here that code doesn't build. There is [a film](media/market.mp4) and [a page](https://bober3r.github.io/rattle-market/market.html) about it.

A library's proof isn't a finished program's proof. Rattle's threat model says to rely on a library's contracts only through a verified program that uses it. The demo is one, but it never cancels an order and shows no partial fill, self-trade or refused operation. Those are proved in the library only. The casino has no such program yet.

**The lemma library (`conserve/`).** Nine lemmas about totals over a list, for proving that a ledger, a pool or a quota loses nothing. The market uses six of them, the casino four, and [`examples/pool`](examples/pool), a small shared quota, uses four.

## Try to steal a coin

This one is about the market. Rewrite its code and proofs any way you like, but keep the contracts word for word. If Rattle accepts your version and it then puts a single coin in the wrong place, you win. There's no prize, and we don't claim that it can't be done. [The rules](challenge/README.md) are one page, and `./prove.sh steal PATH` checks your version.

## What isn't

For both:

- **Who may call.** There are no signatures or permissions. The program around the library has to check that.
- **That the outcome is true.** `resolve` believes its caller.
- **That an operation finishes in practice.** `new` and `place` may abort for lack of memory, and any call may overflow the stack or be very slow. The contracts can't rule that out, even for code that does it on purpose to one user. In the market, coins can get stuck that way, but not go to somebody else.

For the casino:

- **Fair prices.** Any stake, payout or cash-out amount that fits the limit goes through.
- **Real money.** It counts what was taken and paid, and holds nothing. Each `House` has its own limit.
- **More kinds of bets.** Only single bets on YES/NO markets: no parlays, fees or free bets.

For the market:

- **Fair or timely matching.** The caller picks which orders to match, and when.
- **An early exit.** Shares can't be sold, and there is no refund if nobody ever resolves the market.

[SPEC.md](SPEC.md) has the full rules of the market, the awkward cases and the rest of the limits. [CONTRACTS.txt](CONTRACTS.txt) has its exact contracts.

## How it was tested

| Check | Result |
|---|---|
| Bugs planted in the casino: skip the limit on a cash-out, forget refunds, claim twice, pay the loser and others | 12 of 12 refused |
| Bugs planted in the market: cancel twice, redeem twice, pay the wrong person and others | 8 of 8 refused |
| Bugs planted in the demo: pay the loser, hide locked coins, accept bad prices and others | 7 of 7 refused |
| Bugs planted in the pool example: lose a unit, charge the wrong user | 2 of 2 refused |
| Harmless rewrites, as a control | 5 of 5 build |
| Demo compared with a separate model, 2,762 whole markets among the inputs | 5,013 inputs, 0 differences |
| Casino compared with a separate model, on 3,000 random casinos | 187,413 operations, 0 differences |
| Market compared with a separate model, on 3,000 random markets and one with a full order book | 171,914 varied operations and 1,049,166 that fill the book, 0 differences |
| Those two comparisons, on copies with a bug and no proof | 11 of 11 casinos and 3 of 3 markets noticed |
| Model of the contracts, every reachable state of five scaled-down markets | 179,500 states, 0 violations |

`./prove.sh test` runs all of it. The casino and the market are compared through `replay/` and `house_replay/`, programs that read operations and print what each did. They are proved never to panic, but nothing about what they read or print is proved. The output of one run is in [receipts/2026-12-22.log](receipts/2026-12-22.log), with a hash of every file in the repo. A refused bug isn't proof that every bug is refused, and SPEC.md names one that isn't. One of the twelve casino bugs drops a promise from `claim` as well: `house/` alone still builds, and `house_client/` is refused. The two bugs in the market's matching code are refused where a handwritten proof stops fitting. So [Refute.antt](settle/lemmas/Refute.antt) proves separately, on an example, that the contract forbids what they do. Eight of the casino's bugs are also refused in handwritten proofs. For those, the comparison shows that each one changes what the casino does.

## Layout

| Path | What it is |
|---|---|
| `house/` | The casino: code, contracts, specs, lemmas and proofs |
| `house_client/` | The casino's promises, stated about the real functions |
| `settle/src/lib.rt` | The market: code and contracts |
| `settle/specs/`, `settle/lemmas/`, `settle/proofs/` | What the contracts mean, reusable lemmas, and the proofs |
| `market_demo/` | The program that runs one whole market |
| `conserve/`, `examples/pool/` | The lemma library, and a second program that uses it |
| `challenge/` | The rules of "Steal a coin" and its checker |
| `replay/`, `house_replay/` | The programs that apply operations from standard input |
| `docs/` | The demo pages. They are JavaScript copies of the rules with nothing proved about them; `tests/test_house_page.py` and `tests/test_page.py` compare them with the models |
| `tests/` | The planted bugs, the comparisons and the models |
| `Dockerfile` | Rattle at commit `3237c14` and its compiler, both pinned. It lowers Rattle's proof threads from 12 to 4 to save memory |

**About the compiler.** The image uses an unofficial prebuilt binary, pinned by its SHA-256 (`f33002fb…`). That hash matches the independent bootstraps reported in [anthropics/rattle#13](https://github.com/anthropics/rattle/issues/13). We haven't bootstrapped it ourselves. If you'd rather not trust it, build Rattle from source at the same commit and compare.

## Related work

- Garg and Sarswat, [Efficient and Verified Continuous Double Auctions](https://arxiv.org/abs/2412.08624), verify the matching itself, in Coq. Here the caller picks which orders to match, and the proof covers the coins.
- Rattle's own tests include a verified bank, and [rattle-ledger](https://github.com/relationalproof/rattle-ledger) is a small double-entry ledger proved in Rattle.

## How it was made

AI coding agents (Claude and Kimi) wrote the code, the proofs and the tests, directed by a person. Other AI agents reviewed them. The proofs are checked by Rattle, not by the agents.

This project isn't affiliated with Anthropic. Apache-2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE).
