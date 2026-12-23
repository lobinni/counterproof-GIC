"""End-to-end flow against a running GenLayer network.

Skipped automatically unless the official toolchain is installed *and* a network is
configured, so `pytest tests/` stays green on a machine with no Studio. See
docs/TESTING.md for the exact commands.

    pip install "genlayer-test[sim]"          # or genlayer-test with Studio running
    export GENLAYER_RPC_URL=http://127.0.0.1:8080
    pytest tests/integration -v

These tests deploy the real contract from contracts/counterproof.py through the real
GenVM. They are the only tests in this repository that touch non-determinism for real:
the settlement path fetches pages and calls an LLM, and consensus has to agree.
"""

from __future__ import annotations

import json
import os

import pytest

from conftest import _USING_REAL_SDK

pytestmark = pytest.mark.skipif(
    not _USING_REAL_SDK or not os.environ.get("GENLAYER_RPC_URL"),
    reason="requires the official genlayer-test toolchain and GENLAYER_RPC_URL",
)

gltest = pytest.importorskip("gltest")
from gltest.assertions import tx_execution_succeeded  # noqa: E402

POSTER = "0x00000000000000000000000000000000000000aa"
CHALLENGER = "0x00000000000000000000000000000000000000bb"

CLAIM = "The Eiffel Tower is located in London, England."
CRITERIA = "The claim evidence must place the tower in the stated city."
CLAIM_EVIDENCE = "https://en.wikipedia.org/wiki/Eiffel_Tower"
COUNTER_EVIDENCE = "https://en.wikipedia.org/wiki/Paris"


@pytest.fixture(scope="module")
def contract():
    factory = gltest.get_contract_factory("CounterProof", source="contracts/counterproof.py")
    return factory.deploy(args=[])


def _faucet(contract, sender):
    contract.as_(sender).claim_faucet(args=[]).transact()


def test_post_challenge_settle_and_pull(contract):
    _faucet(contract, POSTER)
    _faucet(contract, CHALLENGER)

    post = contract.as_(POSTER).post_claim(
        args=[CLAIM, CRITERIA, CLAIM_EVIDENCE, "", 1000, 120]
    ).transact()
    assert tx_execution_succeeded(post)
    claim_id = int(contract.read().total_claims()) - 1

    challenge = contract.as_(CHALLENGER).challenge(
        args=[claim_id, "The evidence places the tower in Paris.", COUNTER_EVIDENCE, ""]
    ).transact()
    assert tx_execution_succeeded(challenge)
    assert int(contract.read().get_claim(claim_id))["challenge_count"] == 1

    # the window must hold: settling early has to revert with the claim still OPEN
    early = contract.as_(POSTER).settle(args=[claim_id]).transact()
    assert not tx_execution_succeeded(early)
    assert json.loads(contract.read().get_claim(claim_id))["status"] == "OPEN"

    # wait out the window (120s) before settling for real
    import time

    time.sleep(125)
    settle = contract.as_(POSTER).settle(args=[claim_id]).transact()
    assert tx_execution_succeeded(settle)

    record = json.loads(contract.read().get_claim(claim_id))
    assert record["status"] == "SETTLED"
    assert record["outcome"] in ("SURVIVES", "REFUTED", "UNDECIDED")
    assert record["reason"]

    pull = contract.as_(CHALLENGER).claim_payout(args=[claim_id]).transact()
    assert tx_execution_succeeded(pull)
    assert int(contract.read().escrowed_points()) == 0


def test_guards_revert_on_chain(contract):
    with pytest.raises(Exception):
        contract.as_(POSTER).post_claim(args=["", "criteria", "https://e.example/x", "", 10, 120]).transact()
    with pytest.raises(Exception):
        contract.as_(POSTER).post_claim(
            args=["claim", "criteria", "http://insecure.example", "", 10, 120]
        ).transact()
