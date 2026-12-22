# `house`: a casino's book that can't lose more than its limit

The casino takes the other side of every bet. The proof is about one
promise: **however the markets end, the casino never pays out more than its limit plus the stakes it took in.**

## State

- `limit`, `taken`, `paid`: u64. `limit` is fixed by `new`. `taken` is all stakes, `paid` is all money paid out.
- `markets`: each has `yes`, `no`, `stakes` (sums over its bets that are still unpaid) and a status: `Open`, `Won(Side)` or `Canceled`.
- `bets`: each has `owner`, `market`, `side`, `stake`, `payout` and whether it is still unpaid (`live`). The id is the index and is never reused.

`due market` is the most that the market can still cost:
- `Open`: the largest of `yes`, `no` and `stakes`. Cancelling pays every stake back, so it is a third way to end.
- `Won Yes`: `yes`. `Won No`: `no`. `Canceled`: `stakes`.

## Invariants (ghost lines)

1. `listed`: every bet names a market that exists.
2. `summed`: for each market, `yes`, `no` and `stakes` are the sums over its live bets.
3. `tallied`: the stored total `at_risk` is the total of `due` over the markets, so that no operation needs a loop.
4. `covered`: `paid + total due markets ≤ limit + taken`. This is the promise.
5. `counted`: `taken` is the sum of the stakes of all bets, paid or not.
6. `fits`: `limit + taken` fits in a u64, so that no payment can overflow.

**The loss limit** is the `covered` line of `House`, which every operation has to prove again, and the clause `promise` of
`paid`: `paid ≤ limit + taken`, so the loss is at most `limit`.

## Operations (all `#[total]`; an error changes nothing; each error is an iff, as in `settle`)

- `new(limit, count)`: `count` open markets, no bets.
- `place(owner, market, side, stake, payout)`: open markets only. Refused with `OverLimit` if `covered` would fail afterwards.
- `cash_out(bet, amount)`: live bet, open market. The amount is the caller's, any number: the proof must hold for every price.
  Refused with `OverLimit` if `covered` would fail afterwards.
- `resolve(market, winner)` and `cancel(market)`: open markets only. **No `OverLimit` here.** They can't be refused for money.
- `claim(bet)`: live bet on a market that ended. Pays `payout` if its side won, `stake` if cancelled, and 0 if it lost (then it is an
  error `NothingToClaim` and the bet stays as it is). **Never `OverLimit`**: a winner is always paid.
- Read-only: `bet`, `market`, `limit`, `taken`, `paid`, and `at_risk` (the total of `due`).

No operation has a loop.

## Theorems in `lemmas/`, in plain words in their comments

1. `winners_paid`: a live winning bet can always be claimed, for its full payout.
2. `refunds_paid`: a live bet on a cancelled market can always be claimed, for its stake.
3. `anyone_can_end`: `resolve` and `cancel` succeed on every open market.
4. `only_at_place_breaks`: a concrete small example, checked by the prover, where a rule that looks at the limit only when a bet
   is placed goes over it through a cash-out. Limit 300; NO, stake 281, payout 500; YES, stake 500, payout 1000; cash out NO for 160.
   Afterwards 160 + 1000 > 300 + 781.
5. `refunds_count`: a concrete example where leaving `stakes` out of `due` breaks the limit through a cancelled market.
   Limit 100. Market A: 1000 on YES to pay 1100 and 1000 on NO to pay 1100. Market B: 100 on YES to pay 1000. That rule
   allows all three; B's YES wins and is claimed, A is cancelled and both are refunded: 3000 paid against 2200.

A lemma can't name the clauses of `src/lib.rt`, so 1 to 3 write them out as hypotheses. The crate `house_client` calls the
real functions and hands their contracts to these lemmas: it states `winner_paid`, `refund_paid`, `always_canceled`,
`always_resolved` and `loss_limited`, and fails to build if a clause that one needs is dropped or weakened.

## What it doesn't promise

It doesn't set prices, or check that a cash-out price is fair, that the right side won or that the caller may act for a bet's owner. A contract can't
rule out running out of memory or stack. Bets are singles on YES/NO markets: no parlays, fees or free bets.
