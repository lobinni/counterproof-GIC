# Deployment

`contracts/counterproof.py` is the whole submission: one file, no constructor arguments
and no environment variables.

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


## 0. Prerequisites

```bash
python3 --version                      # 3.11+
npm install -g genlayer                # GenLayer CLI
pip install -r requirements.txt        # pytest, genvm-lint, genlayer-test
```

Studio runs in the browser at https://studio.genlayer.com/ — no local install needed.

## 1. Check the contract first

```bash
genvm-lint check contracts/counterproof.py
python3 -m pytest tests/ -q            # 69 passed
python3 samples/run_flow.py            # lifecycle transcript
```

Do not skip the lint: it is the same check Studio runs when you deploy.

## 2. Deploy on GenLayer Studio (fastest)

1. New project → paste `contracts/counterproof.py` → deploy (no arguments).
2. Copy the address from the deploy receipt.
3. Exercise it from the Studio console, two accounts:

```
# account A
claim_faucet()
post_claim(
  "The Eiffel Tower is located in London, England.",
  "The claim evidence must place the tower in the stated city.",
  "https://en.wikipedia.org/wiki/Eiffel_Tower",
  "", 1000, 120
)

# account B
claim_faucet()
challenge(0, "The evidence places the tower on the Champ de Mars in Paris.",
          "https://en.wikipedia.org/wiki/Paris", "")

# after 120 seconds, either account
settle(0)
get_claim(0)                 # expect status SETTLED, outcome REFUTED
payout_for(0, "<account B>") # expect 1100
# account B again
claim_payout(0)
escrowed_points()            # expect 0
```

State should be read back after every transaction; that is what `samples/run_flow.py`
prints, and it is the fastest way to notice a rule you misread.

## 3. Deploy with the CLI

```bash
genlayer network               # pick studionet / localnet / testnet-*
genlayer deploy                # runs deploy/deployScript.ts, prints the address
```

Point the deploy script at `contracts/counterproof.py` and pass `args: []`.

## 4. Integration tests against that deployment

```bash
export GENLAYER_RPC_URL=<studio rpc url>
pytest tests/integration -v
```

## 5. Release checklist

- [ ] `genvm-lint check contracts/counterproof.py` clean
- [ ] `python3 -m pytest tests/ -q` — 69 passed
- [ ] `python3 samples/run_flow.py` — escrow drains to zero
- [ ] tier 3 integration test green against the target network
- [ ] a live `REFUTED` and a live `UNDECIDED` settlement read back from the explorer
- [ ] `VERSION` in the contract bumped and noted in `README.md`
