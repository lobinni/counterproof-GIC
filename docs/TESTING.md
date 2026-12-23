# Testing

Four tiers. Tier 1 runs anywhere in under a second and covers every rule in the contract;
tiers 2 and 3 need the GenLayer toolchain; tier 4 only needs network access to a deployed
address.

```bash
pip install pytest                     # tier 1 only
python3 -m pytest tests/ -q            # 69 passed
python3 samples/run_flow.py            # scripted lifecycle transcript
python3 samples/verify_deployment.py   # live deployment matches the source
```

## Tier 1 — direct tests, no network (`tests/`)

Plain pytest against `contracts/counterproof.py`. `tests/conftest.py` installs a minimal
in-memory stand-in for the GenVM API when the real `genlayer` package is absent, so the
suite exercises the *actual* contract file — not a copy — with:

| Stub | Behaviour |
| --- | --- |
| `gl.storage.TreeMap` / `DynArray` | `dict` / `list`, materialised from class annotations at construction |
| `gl.message.sender_address` | set per call through the `sender` context manager |
| `gl.nondet.web.render` | returns the body registered with `mock_web`, raises otherwise |
| `gl.nondet.exec_prompt` | returns the next scripted response from `mock_llm` |
| `gl.eq_principle.prompt_comparative` | runs the leader function once (one simulated validator) |
| `gl.vm.UserError` | plain `Exception` subclass, so `pytest.raises(Exception, match=...)` works |
| `u256` | `int` subclass — enough for these assertions, no overflow semantics |

Fixtures: `court` (a deployed contract), `sender` (context manager), `clock`
(deterministic chain time with `.advance()` / `.close_window()`), `mock_web`, `mock_llm`,
`funded` (poster + challenger already topped up), autouse `reset` (clears mocks).

```bash
python3 -m pytest tests/ -v                       # everything
python3 -m pytest tests/test_settle.py -k refuted  # one scenario
python3 -m pytest tests/ -x --tb=short             # stop at the first failure
```

What tier 1 covers: every revert message in `docs/API.md`, the escrow debits and credits,
the window, the three challenge caps, the outcome matrix, the payout conservation
property, double-pull protection, the verdict parser's aliases and failure modes, prompt
fencing, snapshot precedence and fetch-failure fallback.

## Tier 2 — lint before you deploy

```bash
pip install genvm-lint
genvm-lint check contracts/counterproof.py
```

The linter catches forbidden imports (`os`, `sys`, `subprocess`), non-deterministic calls
outside an equivalence principle block, invalid storage types (a Python `dict` or `list`
where a `TreeMap`/`DynArray` belongs), missing decorators or return annotations, and
floats used for money. GenLayer Studio runs the same checks on deploy. Fix anything it
flags before tier 3.

## Tier 3 — real network (`tests/integration/`)

```bash
pip install "genlayer-test[sim]"        # simulator, or point at a running Studio
export GENLAYER_RPC_URL=http://127.0.0.1:8080
pytest tests/integration -v
```

These deploy `contracts/counterproof.py` through the real GenVM and run the whole flow:
faucet → post → challenge → early settle must revert → wait out the window → settle →
pull. They are skipped automatically when the toolchain or `GENLAYER_RPC_URL` is missing,
so tier 1 stays green on a bare machine.

Run tier 3 in an environment where the **real** `genlayer` package is installed: the stub
in `tests/conftest.py` is only installed when the import fails, and a session that loaded
the stub first would shadow the SDK.

## Tier 4 — verify a live deployment

```bash
python3 samples/verify_deployment.py
GENLAYER_CONTRACT_ADDRESS=0x... GENLAYER_RPC_URL=https://studio.genlayer.com/api \
  python3 samples/verify_deployment.py
```

Stdlib only, read-only: it calls `gen_getContractSchema` on the deployed address, parses the
public methods out of `contracts/counterproof.py`, and diffs them — parameter names, order,
types, read/write, empty constructor. It fails if the file you are reading is not the file
that is deployed, which is the one check a test suite cannot do for you. Exit codes: `0`
match, `1` mismatch, `2` RPC unreachable.

The recorded deployment for this project is `0x2D1ec3973233aF0A331D860De8D26FE3CC56dc19`
on Studionet (chain 61999) — see [`DEPLOYMENT.md`](DEPLOYMENT.md).

## Samples as executable documentation

```bash
python3 samples/run_flow.py
```

Prints a transcript with a state readback after every transaction — the same discipline
used to verify a live deployment — and fails loudly if the escrow does not drain to zero.
`samples/claims.json` holds three complete scenarios with their expected outcomes for
feeding into Studio or into your own scripts.

## Suggested additions

* a fuzz pass over `_parse_verdict` with arbitrary strings;
* a second/third validator in the stub that returns a *different* answer, to assert that
  the equivalence criteria (not the model) decide agreement;
* an integration test for the `SURVIVES` bond-forfeiture path against Studio.
