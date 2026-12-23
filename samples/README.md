# Samples

Three ready-to-post claims and a scripted end-to-end run, so a coder can exercise the
contract before touching a network.

| File | What it is |
| --- | --- |
| `claims.json` | Three complete scenarios: a claim that gets `REFUTED`, one that settles `UNDECIDED`, one that `SURVIVES`. Each entry carries the exact `post_claim` / `challenge` arguments and the outcome to expect. |
| `verify_deployment.py` | Reads `gen_getContractSchema` for a deployed address and diffs it against the methods parsed out of `contracts/counterproof.py`. Stdlib only, read-only, exits non-zero on drift. |
| `run_flow.py` | A scripted transcript of the full lifecycle in memory — faucet → post → challenge → early settle revert → window close → settle → pull → unchallenged close. Prints state readback after every step and asserts the escrow drains to zero. |

## Run the transcript

```bash
python3 samples/run_flow.py
python3 samples/verify_deployment.py   # live deployment matches the source
```

Requirements: Python 3.11+, `pytest` installed (it is imported by the shared harness).
No GenLayer toolchain, no network, no LLM cost. When the real `genlayer` package is
present the same script runs against it instead of the stub.

## Use `claims.json` from your own code

```python
import json, pathlib
sample = json.loads(pathlib.Path("samples/claims.json").read_text())[0]
sample["post"]       # -> args of post_claim
sample["challenge"]  # -> args of challenge
sample["expected_outcome"]
```

The entries are ordered by how much they prove:

1. **`geography-falsehood`** — the decisive path. Real public pages, one challenge,
   `REFUTED`, the challenger named on-chain and pulling bounty + bond.
2. **`clean-data-unverifiable`** — the honest failure. Frozen snapshots that do not settle
   the question, `UNDECIDED`, bounty back to the poster, bond returned.
3. **`healthy-claim-survives`** — the challenge fails against criteria fixed at posting,
   `SURVIVES`, the poster keeps the bounty and collects every forfeited bond.

## Copy a sample into GenLayer Studio

1. Open Studio, create a project, paste `contracts/counterproof.py`.
2. Deploy with no constructor arguments.
3. From a first account call `claim_faucet()`, then `post_claim(...)` with entry `post`.
4. From a second account call `claim_faucet()`, then `challenge(0, ...)` with entry `challenge`.
5. Wait out `window_seconds`, read `get_claim(0)`, then call `settle(0)`.
6. Read `payout_for(0, <address>)`, then `claim_payout(0)` from the winner.

The full command sequence, including CLI deployment and integration tests, is in
`docs/TESTING.md` and `docs/DEPLOYMENT.md`.
