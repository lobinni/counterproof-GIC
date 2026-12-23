# API reference

`contracts/counterproof.py` — class `CounterProof`, no constructor arguments.
Every write method returns a value and reverts with a `gl.vm.UserError` whose message is
asserted verbatim by the test suite.

## Write methods

### `post_claim(claim, criteria, evidence_url, evidence_snapshot, bounty, window_seconds) -> u256`

Opens a claim and escrows the bounty from the caller's ledger.

| Argument | Type | Rules |
| --- | --- | --- |
| `claim` | `str` | non-empty after strip, ≤ 300 chars (stored stripped) |
| `criteria` | `str` | non-empty after strip, ≤ 1000 chars — **frozen here, never editable** |
| `evidence_url` | `str` | `https://`, ≤ 500 chars |
| `evidence_snapshot` | `str` | optional frozen copy of the page, truncated to 3000 chars; `""` means "fetch at settlement" |
| `bounty` | `u256` | 1 … 100 000, and ≤ the caller's `points_of` balance |
| `window_seconds` | `u256` | 60 … 2 592 000 (30 days); deadline = `now + window_seconds` |

Returns the new claim id. Reverts on any rule violation or on
`poster has insufficient points for this bounty`.

### `challenge(claim_id, refutation, counter_evidence_url, counter_snapshot) -> u256`

Files a refutation and escrows a bond of `bounty / 10`.

Rules: claim must be `OPEN`; `now < deadline`; `refutation` non-empty and ≤ 500 chars;
`counter_evidence_url` `https://` and ≤ 500 chars; caller ≠ poster; one challenge per
address per claim; one challenge per counter-evidence URL; ≤ 3 challenges; caller holds
the bond. `counter_snapshot` is truncated to 2000 chars.

Returns the challenge index (0-based).

### `settle(claim_id) -> str`

Judges the claim once. Reverts with `claim is not open` if already settled and with
`challenge window is still open` before the deadline. Callable by anyone.

* 0 challenges → `UNDECIDED`, reason `Challenge window closed with no challenges.`
* otherwise → one `gl.eq_principle.prompt_comparative` round, result parsed by
  `_parse_verdict`; anything unparseable degrades to `UNDECIDED`.

Stores `status = SETTLED`, `outcome`, `winner` (the challenger address, only when
`REFUTED`), `reason` (≤ 300 chars), `settled_at`. **Moves no points.**

### `claim_payout(claim_id) -> u256`

Pulls the caller's entitlement into `points`. Reverts with
`payout already claimed for this address` on a second call for the same claim, and with
`nothing to claim for this address` when the entitlement is 0 (a losing challenger, or the
poster after `REFUTED`). Reduces `escrow` by the amount paid.

### `claim_faucet() -> u256`

Development affordance: tops the caller up to 100 000 points, once. Reverts with
`faucet already claimed by this address` on a second call or when the balance already
reaches the cap.

## View methods

| Method | Returns |
| --- | --- |
| `get_claim(claim_id) -> str` | JSON record: `id, poster, claim, criteria, evidence_url, has_snapshot, bounty, status, outcome, winner, reason, challenge_count, bond_total, deadline, created_at, settled_at` |
| `get_challenge(claim_id, index) -> str` | JSON record: `claim_id, index, challenger, refutation, counter_evidence_url, has_snapshot, bond` |
| `list_claims(offset, limit) -> str` | `{"total": n, "items": [...]}` — `limit` clamped to 1…50, `items` carry `id, poster, status, outcome, bounty, challenge_count, deadline` |
| `payout_for(claim_id, address) -> u256` | entitlement still pullable by `address`; 0 once pulled, 0 while `OPEN` |
| `points_of(address) -> u256` | spendable balance |
| `escrowed_points() -> u256` | points currently held by the contract |
| `faucet_remaining(address) -> u256` | 0 after the one-time top-up |
| `total_claims() -> u256` | next claim id |

## Payout rules (all verified in `tests/test_settle.py`)

| Outcome | Poster | Winning challenger | Other challengers |
| --- | --- | --- | --- |
| `SURVIVES` | bounty + every bond | 0 | 0 |
| `REFUTED` | 0 | bounty + own bond | own bond back |
| `UNDECIDED` | bounty | own bond back | own bond back |

The sum over all addresses equals `bounty + Σ bonds` in every row.

## Constants

```
MAX_CLAIM_CHARS 300        MAX_URL_CHARS            500
MAX_CRITERIA_CHARS 1000    MAX_CLAIM_SNAPSHOT_CHARS  3000
MAX_REFUTATION_CHARS 500   MAX_COUNTER_SNAPSHOT_CHARS 2000
MAX_REASON_CHARS 300       MAX_BOUNTY               100000
MIN_WINDOW_SECONDS 60      MAX_WINDOW_SECONDS        2592000
MAX_CHALLENGES 3           BOND_DIVISOR 10
FAUCET_TOPUP 100000        MAX_PAGE_LIST_LIMIT 50
VERSION "1.0.0"
```

## Pure helpers (unit-testable without a VM)

`_validate_post`, `_validate_challenge`, `_parse_verdict`, `_resolve_evidence`,
`_build_prompt`, `_challenge_block`, `_fenced`, `_entitlement`, `_bond_for`,
`_challenge_key`, `_payout_key`, `_OUTCOME_ALIASES`.
