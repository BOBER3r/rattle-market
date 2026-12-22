# rattle-market

A small YES/NO prediction market with a machine-checked proof: deposit, withdraw, place, cancel, match, resolve, redeem. It is written in [Rattle](https://github.com/anthropics/rattle), Anthropic's open-source verified language.

[![Two people, 2000 coins, and a bug that pays the wrong one](media/thumbnail.jpg)](media/market.mp4)

**[Try the demo page](https://bober3r.github.io/rattle-market/)** · **[Steal a coin](challenge/README.md)** · **[Reuse the lemmas](conserve/README.md)**

Swap two words in the matching code and 50 coins go to the wrong person. The total is still 2000, so a check that counts coins sees nothing. The contract here says who holds every coin, so that code doesn't build.

> Research preview. No human has audited it. Don't use it with real money.

## Check it yourself

You need Docker, 40 GB of disk, 16 GB of memory and an x86-64 processor with AVX2. A Mac with Apple silicon works too, under emulation.

```bash
git clone https://github.com/BOBER3r/rattle-market
cd rattle-market
./prove.sh                      # builds everything with its proofs; exit 0 is the only pass
./prove.sh run 60 45 10 yes     # runs one whole market
./prove.sh test                 # plants the bugs and runs every comparison below
./prove.sh steal-test           # attacks the rules of the challenge
```

TIMES

In `run`, the four arguments are the YES price, the NO price, the quantity and the winner. Two accounts deposit 1000 coins each, bid, match, get paid and withdraw. After each step the program prints the balances, the locked and backing coins and the vault.

## What is proved

Both statements rely on Rattle being right. That covers its front end, its definitions and standard library contracts, its proof checker, its model of the processor and Linux, the compiler binary and the build. Rattle lists it all under [What is trusted](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md#what-is-trusted), and some of its known holes next to it.

**The library (`settle/`).** For every input, each operation either makes exactly the change in its contract, or returns the error in its contract and changes nothing. Free, locked and backing coins always add up to the vault. That last part belongs to the type itself:

```
ghost listed: { specs.Listed accounts orders },
ghost paired: { outcome ≡ None → specs.total_yes accounts ≡ specs.total_no accounts },
ghost backed: { backing ≡ 100 * specs.claims outcome accounts },
ghost conserved: { specs.total_free accounts + specs.escrow orders + backing ≡ vault },
```

**The demo program (`market_demo/`).** For any arguments, if the program returns, it either wrote exactly the specified report, or a write failed and it exited with 1. The [report's specification](market_demo/specs/Lib.antt) is plain arithmetic that you can check by hand. From the library it takes only the type for YES and NO.

A library's proof isn't a finished program's proof. Rattle's threat model says to rely on a library's contracts only through a verified program that uses it. The demo is one, but it never cancels an order and shows no partial fill, self-trade or refused operation. Those are proved in the library only.

**The lemma library (`conserve/`).** Nine lemmas about totals over a list, for proving that a ledger, a pool or a quota loses nothing. The market uses six of them, and [`examples/pool`](examples/pool), a small shared quota, uses four.

## Try to steal a coin

Rewrite the code and the proofs any way you like, but keep the contracts word for word. If Rattle accepts your version and it then puts a single coin in the wrong place, you win. There's no prize, and we don't claim that it can't be done. [The rules](challenge/README.md) are one page, and `./prove.sh steal PATH` checks your version.

## What isn't

- **Who may call.** There are no signatures or permissions. The program around the library has to check that.
- **That the outcome is true.** `resolve` believes its caller.
- **Fair or timely matching.** The caller picks which orders to match, and when.
- **An early exit.** Shares can't be sold, and there is no refund if nobody ever resolves the market.
- **That an operation finishes in practice.** `new` and `place` may abort for lack of memory, and any call may overflow the stack or be very slow. The contracts can't rule that out, even for code that does it on purpose to one user. Coins can get stuck that way, but not go to somebody else.

[SPEC.md](SPEC.md) has the full rules, the awkward cases and the rest of the limits. [CONTRACTS.txt](CONTRACTS.txt) has the exact contracts.

## How it was tested

| Check | Result |
|---|---|
| Bugs planted in the library: cancel twice, redeem twice, pay the wrong person and others | 8 of 8 refused |
| Bugs planted in the demo: pay the loser, hide locked coins, accept bad prices and others | 7 of 7 refused |
| Bugs planted in the pool example: lose a unit, charge the wrong user | 2 of 2 refused |
| Harmless rewrites, as a control | 4 of 4 build |
| Demo compared with a separate model, 2,762 whole markets among the inputs | 5,013 inputs, 0 differences |
| Library compared with a separate model, on 3,000 random markets and one with a full order book | 171,914 varied operations and 1,049,166 that fill the book, 0 differences |
| That comparison, on three copies of the library with a bug and no proof | 3 of 3 noticed |
| Model of the contracts, every reachable state of five scaled-down markets | 179,500 states, 0 violations |

`./prove.sh test` runs all of it. The library is compared through `replay/`, a program that reads operations and prints what each did. It is proved never to panic, but nothing about what it reads or prints is proved. The output of one run is in [receipts/2026-12-22.log](receipts/2026-12-22.log), with a hash of every file in the repo. A refused bug isn't proof that every bug is refused, and SPEC.md names one that isn't. The two bugs in the matching code are refused where a handwritten proof stops fitting. So [Refute.antt](settle/lemmas/Refute.antt) proves separately, on an example, that the contract forbids what they do.

## Layout

| Path | What it is |
|---|---|
| `settle/src/lib.rt` | The market: code and contracts |
| `settle/specs/`, `settle/lemmas/`, `settle/proofs/` | What the contracts mean, reusable lemmas, and the proofs |
| `market_demo/` | The program that runs one whole market |
| `conserve/`, `examples/pool/` | The lemma library, and a second program that uses it |
| `challenge/` | The rules of "Steal a coin" and its checker |
| `replay/` | The program that applies operations from standard input |
| `docs/` | The demo page. It's a JavaScript copy of the market with nothing proved about it; `tests/test_page.py` compares it with the model |
| `tests/` | The planted bugs, the comparisons and the models |
| `Dockerfile` | Rattle at commit `3237c14` and its compiler, both pinned. It lowers Rattle's proof threads from 12 to 4 to save memory |

**About the compiler.** The image uses an unofficial prebuilt binary, pinned by its SHA-256 (`f33002fb…`). That hash matches the independent bootstraps reported in [anthropics/rattle#13](https://github.com/anthropics/rattle/issues/13). We haven't bootstrapped it ourselves. If you'd rather not trust it, build Rattle from source at the same commit and compare.

## Related work

- Garg and Sarswat, [Efficient and Verified Continuous Double Auctions](https://arxiv.org/abs/2412.08624), verify the matching itself, in Coq. Here the caller picks which orders to match, and the proof covers the coins.
- Rattle's own tests include a verified bank, and [rattle-ledger](https://github.com/relationalproof/rattle-ledger) is a small double-entry ledger proved in Rattle.

## How it was made

AI coding agents (Claude and Kimi) wrote the code, the proofs and the tests, directed by a person. Other AI agents reviewed them. The proofs are checked by Rattle, not by the agents.

This project isn't affiliated with Anthropic. Apache-2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE).
