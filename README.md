# CounterProof

**Pay agents to prove you wrong: a falsification market for claims, settled by GenLayer
validator consensus.**

The agentic economy runs on claims. An agent says the work is done, the data is clean, the
model is safe. Checking every claim yourself defeats the point of delegating, and trusting
the claimant is not verification. Science solved this with falsification: a claim earns
trust by surviving serious attempts to refute it, and the refuter is rewarded for finding
the flaw.

CounterProof is a GenLayer Intelligent Contract that turns that into an on-chain market. A
poster records bounty points on a claim, with judging criteria fixed in advance and public
evidence. Challengers attack it with a written refutation, a counter-evidence page and a
bond. When the challenge window closes, GenLayer validators fetch both sides, apply the
criteria that were frozen at posting time, and commit one outcome. Points move only after
that, and only when the winner pulls them.

This folder is the **submission unit: contracts only.** Everything needed to lint, test,
deploy and verify the contract lives here, and nothing else is part of the submission.

## Outcomes

| Outcome | Meaning | Where the bounty and bonds go |
| --- | --- | --- |
| `SURVIVES` | every challenge fails, the claim evidence supports the claim | poster keeps the bounty and collects every forfeited bond |
| `REFUTED` | a challenge defeats the claim under the criteria | that challenger, **named on-chain**, pulls bounty + own bond |
| `UNDECIDED` | the evidence settles nothing either way | poster keeps the bounty, every bond is returned |

## Why GenLayer

Refutation is judgment over unstructured evidence and natural-language criteria. No
deterministic contract can read two web pages and decide which side the criteria support.
Validators fetch the claim evidence and every counter-evidence page with
`gl.nondet.web.render`, apply the criteria with their LLMs, and commit one outcome under
`gl.eq_principle.prompt_comparative`, agreeing on the outcome category, the winning
challenge and the decisive evidence without needing byte-identical reasoning.

## How it works

1. `post_claim(claim, criteria, evidence_url, evidence_snapshot, bounty, window_seconds)`
   opens a claim with a fixed challenge deadline (60 seconds to 30 days). The bounty is
   debited from the poster's ledger immediately and held in escrow. Criteria are frozen
   before any challenge exists, so the poster cannot move the goalposts, and `settle`
   reverts until the window closes.
2. `challenge(claim_id, refutation, counter_evidence_url, counter_snapshot)` files a
   refutation attempt with a bond of `bounty / 10`. Up to three per claim, one per
   address, no duplicate counter-evidence URL, only inside the window, never by the poster.
3. `settle(claim_id)` fetches both sides (or uses the frozen snapshots) and judges once.
   The outcome, the winner and the reason are stored; **nothing is paid here**.
4. `payout_for(claim_id, address)` reports what is still owed; `claim_payout(claim_id)`
   pulls it, once per address per claim, draining the escrow to zero.
5. `get_claim`, `get_challenge`, `list_claims`, `points_of`, `escrowed_points`,
   `faucet_remaining` and `total_claims` expose the record so escrow, reputation or payout
   contracts can wire to it.

## The contract

One file, [`contracts/counterproof.py`](contracts/counterproof.py), 691 lines,
`VERSION 1.0.0`, no constructor arguments. Escrowed bounty points, challenge bonds, frozen
evidence snapshots, a capped faucet and pull payments. It is the only contract in the
submission and the only one deployed.

## Live deployment

| | |
| --- | --- |
| Contract | `contracts/counterproof.py` (`CounterProof`, `VERSION 1.0.0`) |
| Address | [`0x2D1ec3973233aF0A331D860De8D26FE3CC56dc19`](https://explorer-studio.genlayer.com/address/0x2D1ec3973233aF0A331D860De8D26FE3CC56dc19) |
| Network | GenLayer Studionet (hosted Studio) · chain id **61999** · RPC `https://studio.genlayer.com/api` · currency GEN |
| Explorer | https://explorer-studio.genlayer.com/address/0x2D1ec3973233aF0A331D860De8D26FE3CC56dc19 |
| Deployed | 23 Dec 2026 |
| Constructor | none (`ctor.params == []`) |

Verified against the live chain with the repository's own script — no wallet, no SDK, only
stdlib JSON-RPC:

```bash
python3 samples/verify_deployment.py
# PASS deployed ABI matches contracts/counterproof.py exactly.
```

`gen_getContractSchema` on that address returns exactly the 13 methods declared in the
source, with matching parameter names, order, types and read/write flags:

```
post_claim(claim, criteria, evidence_url, evidence_snapshot, bounty, window_seconds) -> int   write
challenge(claim_id, refutation, counter_evidence_url, counter_snapshot) -> int               write
settle(claim_id) -> string                                                                   write
claim_payout(claim_id) -> int                                                                 write
claim_faucet() -> int                                                                         write
get_claim(claim_id) -> string                                                                 view
get_challenge(claim_id, index) -> string                                                      view
list_claims(offset, limit) -> string                                                          view
payout_for(claim_id, address) -> int                                                          view
points_of(address) -> int                                                                     view
escrowed_points() -> int                                                                      view
faucet_remaining(address) -> int                                                              view
total_claims() -> int                                                                         view
```

## Quick start

Run everything from this folder (`intelligent-contracts/`):

```bash
pip install -r requirements.txt
python3 -m pytest tests/ -q            # 69 passed — no network, no toolchain
python3 samples/run_flow.py            # full lifecycle transcript, escrow drains to zero
genvm-lint check contracts/counterproof.py
python3 samples/verify_deployment.py   # check the live deployment matches the source
```

Then deploy: [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

## Folder layout

```
intelligent-contracts/               <- this folder, the submission unit
contracts/counterproof.py            the contract — the whole submission (691 lines, no constructor args)
tests/conftest.py                    GenVM stand-in + fixtures (sender, clock, mock_web, mock_llm)
tests/test_*.py                      69 direct tests: guards, escrow, outcomes, parser, views, prompt
tests/integration/                   end-to-end flow against a real network (skipped without toolchain)
samples/claims.json                  three ready-to-post scenarios with expected outcomes
samples/run_flow.py                  scripted transcript of the whole lifecycle
docs/                                ARCHITECTURE, API, TESTING, DEPLOYMENT
README.md · requirements.txt · pytest.ini
```

## Design choices

* **Criteria before challenges.** The judging rule is committed at posting time, which is
  what makes a refutation meaningful.
* **No early settlement.** The challenge window is mandatory and `settle` reverts before it
  closes, so a poster cannot plant a weak challenge from a second address and settle before
  an honest refuter arrives.
* **Escrowed points, not promises.** A bounty is debited when it is posted, so a claim can
  never exceed the poster's balance and the same points can never back two claims.
* **Pull payments.** Settlement moves nothing; each winner pulls once, so a failed transfer
  cannot strand anybody else's money.
* **Named winner.** `REFUTED` records exactly which challenger won, so the reward and the
  reputation signal are unambiguous.
* **Bounded, untrusted evidence.** Claim evidence is truncated to 3,000 characters and each
  counter-evidence page to 2,000, fenced as untrusted data in the prompt, never instructions.
* **Snapshots.** Either side may freeze its evidence text at submission time; frozen text is
  judged as submitted instead of whatever the page says on settlement day.
* **No admin, no owner, no upgrade key.** The faucet is capped at one top-up per address
  instead of being gated.

## Honest scope

This is an adjudication primitive, not a production escrow. Points are an internal
accounting unit, not GEN: no funds can get stuck here, and moving real value is deliberately
left to a separate escrow contract. Known limits: pages without a snapshot are fetched at
settlement time, so a page edited after posting is judged as edited; three challenge slots
can still be filled by three addresses controlled by one party, which the window makes
visible but does not prevent; and settlement is a manual call, so someone has to call it
after the window closes.

## Documentation

| Doc | Contents |
| --- | --- |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | state machine, storage, the escrow invariant, the determinism boundary, limits |
| [`docs/API.md`](docs/API.md) | every method, argument rule, revert message and constant |
| [`docs/TESTING.md`](docs/TESTING.md) | the four test tiers and how to run them |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | Studio, CLI, integration tests, release checklist |
| [`samples/README.md`](samples/README.md) | the three scenarios and the transcript script |
