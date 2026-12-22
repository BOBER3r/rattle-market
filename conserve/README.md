# conserve

Lemmas in [Rattle](https://github.com/anthropics/rattle) for proving that a ledger, pool or quota loses nothing. `total f xs` adds up `f x` over a list: any element type, any measure `f : A → ℕ`. It is defined in `specs/Lib.antt`, and the lemmas are in `lemmas/Total.antt`. There is no code.

## Depend on it

Copy `conserve/` to the root of your Bazel module, and add it to your crate: `deps = ["//conserve", "@rattle//library/std"]`. Then `from Rattle.conserve.specs use total` in specs and `from Rattle.conserve.specs.Lemmas.Total use total-add` in proofs.

## Lemmas

Each one starts with `{ℓ} : {A : Type ℓ} →`, left out here.

```
total-set : (f : A → ℕ) (xs : List A) (i : ℕ) (a v : A) → get_elem? xs i ≡ Some a → total f (set xs i v) + f a ≡ total f xs + f v
total-set-or : (f : A → ℕ) (xs : List A) (i : ℕ) (v : A) → total f (set xs i v) + f (get_or xs i v) ≡ total f xs + f v
total-add : (f : A → ℕ) (xs : List A) (i n : ℕ) (a b : A) → get_elem? xs i ≡ Some a → f b ≡ f a + n → total f (set xs i b) ≡ total f xs + n
total-take : (f : A → ℕ) (xs : List A) (i n : ℕ) (a b : A) → get_elem? xs i ≡ Some a → f b + n ≡ f a → total f (set xs i b) + n ≡ total f xs
total-move : (f : A → ℕ) (xs : List A) (i j n : ℕ) (a b less more : A) → i ≢ j → get_elem? xs i ≡ Some a → get_elem? xs j ≡ Some b → f less + n ≡ f a → f more ≡ f b + n → total f (set (set xs i less) j more) ≡ total f xs
total-append : (f : A → ℕ) (xs ys : List A) → total f (xs ++ ys) ≡ total f xs + total f ys
total-zeros : (f : A → ℕ) (n : ℕ) (a : A) → f a ≡ 0 → total f (replicate n a) ≡ 0
element-at-most-total : (f : A → ℕ) (xs : List A) (i : ℕ) {a : A} → get_elem? xs i ≡ Some a → f a ≤ total f xs
two-at-most-total : (f : A → ℕ) (xs : List A) (i j : ℕ) {a b : A} → i ≢ j → get_elem? xs i ≡ Some a → get_elem? xs j ≡ Some b → f a + f b ≤ total f xs
```

## Example

A pool keeps `used : Vec<u64>` and the invariant `unused + total (λ n. n) used ≡ capacity`. After `used[who] += n`, where `found : get_elem? used who ≡ Some had`:

```
total-add (λ n. n) used who n had (had + n) found refl
  : total (λ n. n) (set used who (had + n)) ≡ total (λ n. n) used + n
```

With `unused -= n`, that keeps the invariant. The whole crate is [`examples/pool`](../examples/pool).
