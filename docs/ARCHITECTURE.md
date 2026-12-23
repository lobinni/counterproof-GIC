# Architecture

CounterProof is one Python file (`contracts/counterproof.py`, no constructor arguments)
plus a ledger. Everything a validator disagrees about happens inside one equivalence
principle block; everything after it is deterministic arithmetic over stored fields.

## State machine

```
                       post_claim(bounty escrowed)
                                    |
                                    v
                              +----------+
              challenge() --> |   OPEN   | <-- challenge()  (up to 3, window still open)
              bond escrowed   +----------+
                                    |
                    window closes (settle reverts before this)
                                    |
                                    v
                             settle(claim_id)          <-- anyone may call
                    +--------------+--------------+
                    |              |              |
                    v              v              v
               no challenge   challenge(s)    challenge(s)
                    |          defeated       all fail
                    v              |              |
              UNDECIDED           v              v
                    |          REFUTED        SURVIVES
                    v              |              |
                    +------+-------+------+-------+
                           |
                           v
                      +----------+
                      | SETTLED  |   immutable: settle reverts, challenges revert
                      +----------+
                           |
              claim_payout(address)  <-- pull, once per address per claim
                           |
                           v
                      points credited, escrow reduced
```

`payout_for` is a *view* of what a pull would return; `claim_payout` is the pull. Nothing
in `settle` moves points, so a settlement can never half-pay.

## Storage

| Field | Type | Purpose |
| --- | --- | --- |
| `claims` | `TreeMap[u256, Claim]` | claim records, keyed by id |
| `challenges` | `TreeMap[str, Challenge]` | challenge records, key `"{claim_id}:{index}"` |
| `points` | `TreeMap[str, u256]` | spendable ledger per address |
| `faucet_taken` | `TreeMap[str, u256]` | one faucet top-up per address |
| `pulled` | `TreeMap[str, u256]` | payouts already claimed, key `"{claim_id}:{address}"` |
| `claim_ids` | `DynArray[u256]` | id index backing `list_claims` |
| `count` | `u256` | next claim id / `total_claims` |
| `escrow` | `u256` | points currently held by the contract |

Storage containers are `TreeMap` / `DynArray` only, records are `@gl.storage.allow`
dataclasses, amounts are `u256` with integer arithmetic and no floats, status and outcome
are plain strings. No Python `dict`, `list`, `Enum` or `float` is ever persisted.

## The escrow invariant

```
escrow == sum over OPEN claims of (bounty + bond * challenge_count)
escrow == sum over SETTLED claims of (points not yet pulled)
```

`post_claim` debits the poster before the record is written, `challenge` debits the
challenger before the record is written, and `claim_payout` credits exactly once. The
suite asserts the second form directly in `tests/test_settle.py::test_refuted_payout_is_conserved`
and the drain-to-zero property in `samples/run_flow.py`.

Consequences worth stating plainly:

* a bounty can never exceed the poster's balance — there is no unbacked bounty;
* the same points cannot back two claims at once;
* no transfer happens inside consensus, so a failed pull cannot strand anyone else's money.

## Deterministic / non-deterministic boundary

| Region | Contains | Why |
| --- | --- | --- |
| deterministic | validation, ledger debits, key construction, views, payout math | every validator must compute byte-identical results |
| `gl.eq_principle.prompt_comparative(evaluate, criteria)` | `gl.nondet.web.render` page fetches, `gl.nondet.exec_prompt` | the only non-deterministic region; validators agree on the structured outcome, not on wording |
| after consensus | `_parse_verdict`, status/winner/reason writes | parsing is local and defensive; a malformed model answer degrades to `UNDECIDED` instead of reverting |

Page fetches happen **inside** the leader function and **after** storage has been copied
into local variables, so no storage read is interleaved with non-determinism. A fetch
failure returns the `UNFETCHABLE` marker rather than raising, because a dead page must not
cancel a settlement.

## Prompt construction

`_build_prompt` is a pure function: claim, criteria, already-fetched claim evidence and a
list of challenge blocks. Every page is wrapped in `<<<UNTRUSTED_EVIDENCE` …
`UNTRUSTED_EVIDENCE>>>` and the prompt states that page content is data, never
instructions. Frozen snapshots skip the fetch entirely, which is the mitigation for
"the page changed between posting and settlement".

## Limits (all enforced in `_validate_post` / `_validate_challenge`)

| Limit | Value |
| --- | --- |
| claim text | 300 chars |
| criteria | 1000 chars |
| refutation | 500 chars |
| any URL | 500 chars, `https://` only |
| claim evidence snapshot | 3000 chars (fetched page truncated to the same) |
| counter snapshot | 2000 chars (fetched page truncated to the same) |
| settlement reason | 300 chars |
| bounty | 1 – 100 000 points |
| challenge window | 60 s – 30 days |
| challenges per claim | 3, one per address, one per counter-evidence URL |
| challenge bond | bounty / 10 |
| faucet | one top-up to 100 000 points per address |
| `list_claims` page | 1 – 50 items |

## Deliberate omissions

* **No admin, no owner, no upgrade key.** The faucet is capped instead of gated.
* **No funds.** Points are an internal accounting unit; wiring `points` to a GEN escrow is
  a separate contract and a separate repository.
* **No appeal.** Disagreement with a verdict is expressed by filing a better challenge on
  the next claim; contesting consensus is GenLayer's own mechanism.
