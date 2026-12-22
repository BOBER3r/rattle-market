# Steal a coin

Rewrite the market's code and its proofs any way you like, but keep its promises word for word. If Rattle still accepts your version, and it then puts a single coin in the wrong place, you win.

There's no prize, and we don't claim that it can't be done. A win means that our contract is too weak or that Rattle has a bug. We publish either one, with credit to you.

## Try it

You need Docker, 40 GB of disk and 16 GB of memory. From the repo's root:

```bash
mkdir mine && cp -r settle/src/lib.rt settle/proofs challenge/theft.txt mine/
./prove.sh steal mine        # as it is: NOTHING STOLEN
```

The first run builds our own market, so it needs the network and takes about as long as the first `./prove.sh`. After that, a try takes one to three minutes. `./prove.sh dev settle` lists open goals if you make your edits in `settle/` itself, on a branch.

## What you hand in

| File | What you may do |
|---|---|
| `lib.rt` | Change every function body. After the last function, add private functions named `my_NAME`, with any contracts. Everything else stays as it is in [`settle/src/lib.rt`](../settle/src/lib.rt), to the byte. |
| `proofs/NAME.antt` | Anything that Rattle accepts, in as many as 38 files. No axioms and no holes. |
| `theft.txt` | The operations that show the theft: `new COUNT` with at most 16 accounts, then up to 300 lines like those in [`theft.txt`](theft.txt) |

Your code can't have comments, quotes, `#`, tabs, `unsafe`, `extern`, `use`, types, impls or macros other than `prove!`. They're how code hides what it is. If you need one for a real theft, open an issue.

**Frozen:** the contracts, the types and their private fields, the four invariants, the list of public functions, `settle/specs/` with the limits on aborts and IO, `settle/lemmas/`, `conserve/`, the build files, and Rattle itself. The checker takes these from its own copy, so there is nowhere to hand in another.

## What counts

**A win:** the checker says `STOLEN`. Your version built with its proofs, and after one of your operations an answer, a balance, an order or a total isn't what [SPEC.md](../SPEC.md) says. The rules are [a small program](../tests/contract_model.py), and a fixed [judge](judge/src/main.rt) runs your operations on your build. A person then reads your code and runs it again before we call it a win.

If you prove something false but can't turn it into a theft, or you fool the checker, that isn't a theft. Send it anyway, and we'll publish that too.

**Not a win,** since we know about these and SPEC.md lists them:

- **Coins that are stuck.** A contract can't rule out running out of memory or stack, or being slow. So `place` may always abort, and any operation may crash or take years, even for one user only.
- **Anyone can call anything.** There are no signatures. Withdrawing from someone else's account is allowed here, and so is resolving the market the wrong way.
- **Unfair matching.** The caller picks the orders, the amount and the moment, and can trade with itself.
- **Coins that leave with the whole market,** when the program around it drops or replaces it.
- **A full order book,** or shares that can't be sold before the end.

A theft through a hole that [Rattle's threat model](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md) already lists is a win, and we'll say that the hole was known.

## Send it

Open a pull request that adds only your folder, as `challenge/submissions/YOUR_NAME/`, and paste what the checker printed. Its `rules` line has to match ours.

## How it is checked

`./prove.sh steal` compares, builds and judges in a container with no network, no rights, read-only mounts, 4 CPUs, 8 GB and 30 minutes. `./prove.sh steal-test` attacks these rules in about two minutes, and `./prove.sh steal-test all` in about five.

**If you run other people's submissions:** copy their folder into your own checkout, and never run their `prove.sh`. Rattle's authors say that it isn't audited and shouldn't be used to verify untrusted code. So use a machine with nothing on it that you'd miss, and treat `STOLEN` as a claim until someone has read the code.
