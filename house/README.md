# house

A casino's book that can't lose more than its limit. The casino takes the other side of every bet. **However the markets
end, it never pays out more than its limit plus the stakes it took in.** The contracts are above each function in
`src/lib.rt`, in the terms of `specs/Lib.antt`; the design is in [`HOUSE.md`](../HOUSE.md).

**The loss limit** is the `ghost covered` line of `House`, which every operation that changes a `House` has to prove
again, and the clause `promise` of `paid`: `paid ≤ limit + taken`, so the casino loses at most `limit`.

[`house_client`](../house_client/src/lib.rt) states, about the real functions, that a winner is paid in full, that a
canceled bet gets its stake back, that any open market can be resolved or canceled, and that no house has paid more
than its limit plus its stakes. `lemmas/Promise.antt` holds the arguments, with the clauses that they need written
out as hypotheses; `house_client` fills them with the real clauses.

## What to check by eye

The proof says that `paid ≤ limit + taken`. That these two numbers mean *all* payouts and *all* stakes is said by the
`done` clauses of `place`, `cash_out` and `claim`, so read them, with `placed`, `cashed` and `claimed` in
`specs/Lib.antt`:

- `place` adds `stake` to `taken`, and records a bet with that stake.
- `cash_out` adds `amount`, what the caller is to pay out, to `paid`.
- `claim` returns `owed`, what the caller is to pay out, and adds the same to `paid`.

The `counted` line proves that `taken` is the sum of the recorded stakes. Nothing moves money: the caller has to take
each stake and pay what these operations say.

## Errors

An operation that fails changes nothing and returns the first of these that is true:

| Operation | Checks, in order |
|---|---|
| `place` | `NoSuchMarket`, `NotOpen`, `TakenFull` (`limit + taken + stake` over u64), `OverLimit` |
| `cash_out` | `NoSuchBet`, `BetClosed`, `NotOpen`, `OverLimit` |
| `resolve`, `cancel` | `NoSuchMarket`, `NotOpen` |
| `claim` | `NoSuchBet`, `BetClosed`, `StillOpen`, `NothingToClaim` (the bet lost) |

## What it doesn't promise

It doesn't set prices, or check that a cash-out price is fair, that the right side won or that the caller may act for a
bet's owner. A contract can't rule out running out of memory or stack. Bets are singles on YES/NO markets: no parlays,
fees or free bets.
