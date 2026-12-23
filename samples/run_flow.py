#!/usr/bin/env python3
"""Drive the whole CounterProof lifecycle in memory and print a transcript.

    python3 samples/run_flow.py

No GenLayer toolchain, no network, no LLM bill: the GenVM surface is stubbed by
tests/conftest.py and the model response is scripted. This is the fastest way to see
what each transaction does to storage before you deploy anything.

The same flow, against a real network, is tests/integration/test_counterproof_studio.py.
"""

from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

import conftest  # noqa: E402  (installs the GenVM stub when the real SDK is missing)

import genlayer as gl  # noqa: E402
from genlayer.types import u256  # noqa: E402

CounterProof = conftest.CounterProof
SAMPLES = json.loads((ROOT / "samples" / "claims.json").read_text())

NOW = {"t": 1_800_000_000}
CounterProof._now = lambda self: u256(NOW["t"])  # type: ignore[method-assign]

ALICE = "0x00000000000000000000000000000000000000aa"  # poster
BOB = "0x00000000000000000000000000000000000000bb"  # challenger
CAROL = "0x00000000000000000000000000000000000000cc"  # third party / anyone


def as_sender(address: str):
    class _Ctx:
        def __enter__(self):
            self.previous = gl.message.sender_address
            gl.message.sender_address = address
            return address

        def __exit__(self, *exc):
            gl.message.sender_address = self.previous
            return False

    return _Ctx()


def heading(text: str) -> None:
    print("\n" + "=" * 72)
    print(text)
    print("=" * 72)


def readback(contract, claim_id: int) -> None:
    record = json.loads(contract.get_claim(claim_id))
    print(
        "  readback  status={status:<8} outcome={outcome:<10} challenges={challenge_count} "
        "bounty={bounty} escrow={escrow}".format(
            outcome=record["outcome"] or "-",
            escrow=contract.escrowed_points(),
            **{k: record[k] for k in ("status", "challenge_count", "bounty")},
        )
    )
    if record["winner"]:
        print("  winner    " + record["winner"])
        print("  reason    " + record["reason"])


def ledger(contract) -> None:
    print(
        "  ledger    alice={a}  bob={b}  escrow={e}".format(
            a=contract.points_of(ALICE), b=contract.points_of(BOB), e=contract.escrowed_points()
        )
    )


def expect_revert(label: str, fn) -> None:
    try:
        fn()
    except Exception as exc:  # noqa: BLE001
        print(f"  reverted  {label}: {exc}")
        return
    raise SystemExit(f"expected {label} to revert, but it succeeded")


def main() -> int:
    contract = CounterProof()
    sample = SAMPLES[0]
    post, chal = sample["post"], sample["challenge"]

    heading("1. faucet — each party tops its ledger up to the cap")
    with as_sender(ALICE):
        print("  alice granted", contract.claim_faucet())
    with as_sender(BOB):
        print("  bob   granted", contract.claim_faucet())
    ledger(contract)

    heading("2. post_claim — criteria frozen, bounty debited and escrowed")
    with as_sender(ALICE):
        claim_id = contract.post_claim(
            post["claim"],
            post["criteria"],
            post["evidence_url"],
            post["evidence_snapshot"],
            post["bounty"],
            post["window_seconds"],
        )
    print("  claim id ", claim_id)
    print("  claim    ", post["claim"])
    print("  criteria ", post["criteria"][:80] + "...")
    readback(contract, claim_id)
    ledger(contract)

    heading("3. challenge — bond escrowed, window still open")
    with as_sender(BOB):
        index = contract.challenge(
            claim_id,
            chal["refutation"],
            chal["counter_evidence_url"],
            chal["counter_snapshot"],
        )
    print("  challenge index", index)
    print("  refutation     ", chal["refutation"])
    readback(contract, claim_id)
    ledger(contract)

    heading("4. settle before the deadline must revert")
    with as_sender(ALICE):
        expect_revert("early settle", lambda: contract.settle(claim_id))

    heading("5. window closes, validators judge")
    NOW["t"] += post["window_seconds"] + 1
    stub = gl.__dict__["_stub"]
    stub["web_pages"]["wikipedia.org/wiki/Eiffel_Tower"] = (
        "The Eiffel Tower is a wrought-iron lattice tower on the Champ de Mars in Paris, France."
    )
    stub["web_pages"]["wikipedia.org/wiki/Paris"] = "Paris is the capital and largest city of France."
    stub["llm_responses"].append(
        json.dumps(
            {
                "outcome": "REFUTED",
                "winning_challenge": 0,
                "reason": "The claim evidence locates the tower on the Champ de Mars in Paris, "
                "a city other than London.",
            }
        )
    )
    with as_sender(CAROL):  # anyone may settle
        outcome = contract.settle(claim_id)
    print("  outcome  ", outcome)
    readback(contract, claim_id)

    heading("6. pull the payout — settlement itself pays nothing")
    print("  bob is owed  ", contract.payout_for(claim_id, BOB))
    print("  alice is owed", contract.payout_for(claim_id, ALICE))
    with as_sender(BOB):
        print("  bob pulled   ", contract.claim_payout(claim_id))
    with as_sender(BOB):
        expect_revert("second pull by the same address", lambda: contract.claim_payout(claim_id))
    with as_sender(ALICE):
        expect_revert("poster pull after REFUTED", lambda: contract.claim_payout(claim_id))
    ledger(contract)
    assert contract.escrowed_points() == 0, "escrow must drain to zero"
    print("  escrow drained to zero — every point is accounted for")

    heading("7. an unchallenged claim closes cleanly as UNDECIDED")
    unchallenged = SAMPLES[1]["post"]
    with as_sender(ALICE):
        second = contract.post_claim(
            unchallenged["claim"],
            unchallenged["criteria"],
            unchallenged["evidence_url"],
            unchallenged["evidence_snapshot"],
            unchallenged["bounty"],
            60,
        )
    NOW["t"] += 61
    with as_sender(CAROL):
        print("  outcome  ", contract.settle(second))
    with as_sender(ALICE):
        print("  alice pulled", contract.claim_payout(second))
    readback(contract, second)
    ledger(contract)

    heading("8. final state")
    print("  total claims", contract.total_claims())
    print("  escrow      ", contract.escrowed_points())
    print("  alice       ", contract.points_of(ALICE))
    print("  bob         ", contract.points_of(BOB))
    print("\ntranscript complete — 0 points unaccounted for.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
