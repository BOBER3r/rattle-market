# What the settlement core promises

This page is about the market. The casino's design is in [HOUSE.md](HOUSE.md).

This is the contract of the YES/NO market in `settle/`. `new`, the seven operations and five read functions are written and proved, as a library. Their exact clauses are in [CONTRACTS.txt](CONTRACTS.txt).

**A library's proof isn't a finished program's proof.** Rattle's threat model says to rely on a library's contracts only through a verified program that uses it. `market_demo/` is one: it runs one whole market with two accounts. It never calls `cancel` or `outcome`, and shows no partial fill, self-trade or refused operation, so those are proved in the library only. Its expected report is written in plain arithmetic, so it can be checked by hand. From the library it takes only the type for YES and NO.

This is a research preview. No human has audited it.

A contract here is a statement about every possible input. The build fails unless the code is proved to meet it.

## State

| Field of `Market` | Meaning |
|---|---|
| `accounts` | A fixed list, made by `new(count)`. Each has `free` coins and `yes` and `no` shares. An account's id is its index. |
| `orders` | Every order ever placed: `owner`, `side`, `price` (1 to 99), `remaining`. Its id is its index and is never reused. It is open while `remaining` isn't 0. |
| `outcome` | `None` until the market is resolved, then `Some(Yes)` or `Some(No)` |
| `backing` | Coins that stand behind the shares |
| `vault` | All coins held: everything deposited, less everything withdrawn |

A coin is the smallest unit. A share pays 100 coins if its side wins. An order locks `price × remaining` coins, and the sum of that over all orders is the **escrow**. It is computed, not stored. All stored numbers are `u64`.

## Invariants

They are part of the type `Market`. No proved code can produce a `Market` that breaks one.

1. **Every coin is somewhere:** all `free` + escrow + `backing` = `vault`. There are no fees.
2. **Before resolution,** total YES = total NO, and `backing` = 100 × that.
3. **After resolution,** `backing` = 100 × the winning shares not yet redeemed. So it is 0 once they all are (lemma `drained`).
4. **Every order** has an existing owner and a price of at most 99.

`vault` changes only in `deposit` and `withdraw`, by exactly `amount`. That is why it equals deposited − withdrawn.

## Rules for every operation

- **On success, the contract fixes the whole new state and the result.** Whatever the table below doesn't mention is unchanged, including every other account and order.
- **On an error, nothing changes.**
- **An error is returned exactly when its check fails.** With several failures, the first in the listed order is returned. If none fails, the operation has to succeed.
- **Nothing is required of the caller.** Every argument is checked at run time. The one exception is `new`: a `count` too large for memory aborts.
- **It never panics, always returns, and does no IO.** Only `new` and `place` may abort because memory ran out.
- **A match against a closed order** returns `BadQuantity`, and depositing or withdrawing 0 succeeds.

## Operations

| Operation | On success | Errors, in order |
|---|---|---|
| `new(count)` | `count` empty accounts, no orders, unresolved, no coins | None |
| `deposit(who, amount)` | `free` of `who` and `vault` rise by `amount` | `NoSuchAccount`; `VaultFull` if `vault + amount` exceeds a `u64` |
| `withdraw(who, amount)` | `free` of `who` and `vault` fall by `amount` | `NoSuchAccount`; `InsufficientFunds` if `free < amount` |
| `place(who, side, price, quantity)` | `free` of `who` falls by `price × quantity`. The order goes at the end of the list, and its id is returned. | `AlreadyResolved`; `NoSuchAccount`; `BadPrice` outside 1 to 99; `BadQuantity` if 0; `BookFull` at 1,048,576 orders; `InsufficientFunds` if `free < price × quantity` |
| `cancel(id)` | The order's `remaining` becomes 0, and its owner's `free` rises by `price × remaining` | `NoSuchOrder`; `OrderClosed` if `remaining` is already 0 |
| `match_orders(yes_id, no_id, fill)` | See below | `AlreadyResolved`; `NoSuchOrder`; `WrongSide` unless the ids are a YES and a NO order, in that order; `PricesTooLow` if the prices add to less than 100; `BadQuantity` if `fill` is 0 or more than either `remaining` |
| `resolve(winner)` | `outcome` becomes `winner` | `AlreadyResolved` |
| `redeem(who)` | `free` of `who` rises and `backing` falls by 100 × the winning shares of `who`. All shares of `who` become 0, the worthless ones too. The amount is returned. | `NotResolved`; `NoSuchAccount`; `NothingToRedeem` if `who` has no winning shares |

The read functions `account(who)`, `order(id)`, `outcome()`, `backing()` and `vault()` change nothing and return exactly what the state holds, or `None` for an account or order that doesn't exist.

### A match

Both orders' `remaining` fall by `fill`. The YES owner gets `fill` YES, the NO owner `fill` NO, and `backing` rises by 100 × `fill`.

The two orders had locked `(yes price + no price) × fill` for this. **What is left over 100 × `fill` goes to the owner of the newer order, the one with the higher id.** So a trade happens at the older order's price. The amount is returned, and the contract fixes it by `refund + 100 × fill = (yes price + no price) × fill`.

*Example:* a YES order at 60, then a NO order at 45, `fill` = 10. They release 1050, 1000 become backing, and the NO owner gets 50 back.

### The awkward cases

| Case | What happens |
|---|---|
| Partial fill | The rest of the order stays open and locked, at the same id. |
| Self-trade | Allowed. The account gets both shares and the leftover, and 100 coins a pair stay locked until resolution. |
| Cancel after resolution | Allowed, with a full refund of what is still locked. |
| Double cancel, or cancel after a full fill | `OrderClosed`, and nothing changes |
| Double redeem | `NothingToRedeem`, and nothing changes |
| Deposit or withdraw after resolution | Allowed |
| `u64` overflow | Only `deposit` can meet it, and returns `VaultFull`. Every other number is a part of `vault`, so it fits. If `price × quantity` doesn't fit, nobody can afford it: `InsufficientFunds`. |

## Not promised

- **Who may call.** There are no signatures or permissions. Anyone who holds the `Market` can withdraw from any account, cancel any order or resolve the market. The program around it has to check that.
- **That the outcome is true.** `resolve` believes its caller, and can't be undone. There is no void or refund outcome.
- **Fair matching.** The caller picks the two orders and the amount. Nothing gives priority to better prices or earlier orders, and nothing makes a match happen.
- **Prices.** Nothing says that a price is reasonable. Self-trades can fake volume.
- **Fees.** There are none.
- **An early exit.** Shares can't be sold or transferred, and a YES and NO pair can't be turned back into 100 coins before resolution. If nobody ever resolves the market, the backing stays locked.
- **Room for more orders.** Closed orders keep their place in the list. Placing and cancelling a one-coin order costs nothing, so one caller can fill the list for good, and at 10 orders a second normal use fills it in about 29 hours. The program around it has to limit callers.
- **Who gets the leftover, if matching is slow.** The owner of the older order can cancel and place again to become the newer one. The caller should match crossing orders before it accepts another order or cancel.
- **Trading that stops in time.** Orders can be placed and matched until `resolve`, even if the result is already known outside.
- **That it can't run out of resources.** "Always returns" assumes enough stack. We tried it: Rattle accepts a version where one chosen account can never withdraw, because that call overflows the stack. `new` and `place` may abort for memory, and a contract can't tell a real shortage from an implementation that always aborts, or aborts for one user only. An abort ends the process, and with it a `Market` that is only in memory. Speed isn't promised either, so a very slow function would pass too.
- **Anything outside the contracts.** Code that holds the `Market` can drop it or replace it with a new one. Real coins are the caller's job: `deposit` only records them.

## What a reviewer has to compare

The proofs may change freely. These may not, because a change would alter what is promised:

- the clauses in `CONTRACTS.txt`, wherever they are copied to
- the function bodies, for one thing only: no loop or recursion, and no allocation except in `new` and the push in `place`
- `conserve/specs/`, which defines a total
- `settle/specs/`, including `Allows.antt`, `settle/lemmas/` where a spec uses it (`filled` in `Ledger.antt`), and the Bazel files
- in `settle/src/lib.rt`: the types, the four `ghost` lines of `Market`, its private fields, and that it isn't `Clone`
- the list of public functions. A new one that takes a `&mut Market` has only the contract that its author gives it.

## Cheating implementations tried

Each was planted in the first implementation, before the read functions were added. Rattle's quick check refused all 66. For each operation it also accepted a harmless edit nearby. A refusal alone doesn't prove that an edit is wrong, because a handwritten proof can also stop fitting. `./prove.sh test` plants eight of them again, and the full build refuses all eight. The other 58 were tried once, with scripts that aren't in this repository. Two of the eight are in `match_orders`, which has such a proof. For those, `settle/lemmas/Refute.antt` shows on an example that the contract itself forbids the result.

| Operation | Tried and refused |
|---|---|
| `deposit` | Always refuse; credit account 0; take the coins and credit nothing; do nothing and say `Ok`; count twice; book it as backing; credit, then return an error; wrong error; abort for memory; loop forever |
| `withdraw` | Always refuse; refuse the whole balance; no debit; do nothing and say `Ok`; skip the balance check; wipe the YES shares too; debit, then return an error |
| `place` | Always refuse; no charge; owner is account 0; always a YES order; swap price and quantity; charge and list nothing; return id 0; accept after resolution; accept price 100; hide an overflow behind another error |
| `cancel` | Leave the order open; `Ok` on a closed order; refund account 0; no refund; refund 1 a share; refuse after resolution; always refuse; close half |
| `match_orders` | Leave out the surplus; take it from `vault`; put it in `backing`; pay it to account 0; pay it to the older order; report no refund; swap the shares; both shares to one owner; mint one more YES; fill one less than asked; close a partly filled order; ignore the NO order's limit; refuse self-trades; refuse prices that add to exactly 100; trade after resolution; match two YES orders; always refuse |
| `resolve` | Always YES; resolve twice; do nothing and say `Ok`; always refuse |
| `redeem` | Keep the shares; `Ok` when nothing is owed; pay 99 a share; pay the losing side; pay account 0; keep `backing`; burn the shares and pay nothing; report another amount; pay before resolution; always refuse |

**One got through:** a `place` that always aborts for memory. `new` has the same gap. Closing it would take a list of orders with all its space reserved in advance, which makes the state and the proofs larger.

Lists of tricks can miss one, so `settle/lemmas/Exact.antt` proves something stronger for the clauses that are written backwards (`withdraw`, `place`, `match_orders`, `redeem`): no two new states satisfy the same clause. The other clauses give the new state directly.

## Independent review

The reviews were done by AI models (Claude Opus), not by people. One reviewer, who saw the contracts, the specs, the lemmas and the types but none of these function bodies, found no way to steal, misdirect or lose recorded coins. Their executable model of these rules is in `tests/contract_model.py`. Most of the limits above about selling, order slots, slow matching and selective aborts come from that review. The read functions were added after it. Another reviewer then read every function body in the library, and found no loops, recursion or hidden aborts.
