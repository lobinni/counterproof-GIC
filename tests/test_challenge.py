"""Guards, bonds and escrow accounting for CounterProof.challenge."""

import pytest

from conftest import contract_module

MAX_COUNTER_SNAPSHOT_CHARS = contract_module.MAX_COUNTER_SNAPSHOT_CHARS

POSTER = "0x00000000000000000000000000000000000000aa"
CHALLENGER = "0x00000000000000000000000000000000000000bb"
SECOND_CHALLENGER = "0x00000000000000000000000000000000000000cc"


def _open_claim(court, sender, clock, bounty=1000, window=300):
    with sender(POSTER):
        court.claim_faucet()
        return court.post_claim(
            "The Eiffel Tower is located in London, England.",
            "The claim evidence must place the tower in the stated city.",
            "https://en.wikipedia.org/wiki/Eiffel_Tower",
            "",
            bounty,
            window,
        )


def _fund(court, sender, address):
    with sender(address):
        court.claim_faucet()


def _challenge(court, sender, claim_id, challenger=CHALLENGER, **overrides):
    args = {
        "claim_id": claim_id,
        "refutation": "The evidence places the tower in Paris, not London.",
        "counter_evidence_url": "https://en.wikipedia.org/wiki/Paris",
        "counter_snapshot": "",
    }
    args.update(overrides)
    with sender(challenger):
        return court.challenge(**args)


# --------------------------------------------------------------------------- guards


def test_challenge_requires_the_window_to_be_open(court, sender, clock):
    claim_id = _open_claim(court, sender, clock)
    _fund(court, sender, CHALLENGER)
    clock.close_window(300)
    with pytest.raises(Exception, match="challenge window has closed"):
        _challenge(court, sender, claim_id)


def test_challenge_rejects_the_poster(court, sender, clock):
    claim_id = _open_claim(court, sender, clock)
    with pytest.raises(Exception, match="poster cannot challenge their own claim"):
        _challenge(court, sender, claim_id, challenger=POSTER)


def test_challenge_rejects_an_empty_or_oversized_refutation(court, sender, clock):
    claim_id = _open_claim(court, sender, clock)
    _fund(court, sender, CHALLENGER)
    with pytest.raises(Exception, match="refutation must be non-empty"):
        _challenge(court, sender, claim_id, refutation="   ")
    with pytest.raises(Exception, match="refutation must be at most 500 characters"):
        _challenge(court, sender, claim_id, refutation="x" * 501)


def test_challenge_requires_https_and_a_bounded_url(court, sender, clock):
    claim_id = _open_claim(court, sender, clock)
    _fund(court, sender, CHALLENGER)
    with pytest.raises(Exception, match="counter_evidence_url must start with https://"):
        _challenge(court, sender, claim_id, counter_evidence_url="http://wiki.example")
    with pytest.raises(Exception, match="at most 500"):
        _challenge(court, sender, claim_id, counter_evidence_url="https://e.example/" + "x" * 600)


def test_challenge_is_one_per_address_and_one_per_url(court, sender, clock):
    claim_id = _open_claim(court, sender, clock)
    _fund(court, sender, CHALLENGER)
    _fund(court, sender, SECOND_CHALLENGER)

    _challenge(court, sender, claim_id)
    with pytest.raises(Exception, match="one challenge per address per claim"):
        _challenge(court, sender, claim_id, refutation="a second attempt by the same party")
    with pytest.raises(Exception, match="duplicate counter-evidence url"):
        _challenge(
            court,
            sender,
            claim_id,
            challenger=SECOND_CHALLENGER,
            refutation="Different wording, same page.",
        )


def test_challenge_is_capped_at_three(court, sender, clock):
    claim_id = _open_claim(court, sender, clock)
    challengers = [CHALLENGER, SECOND_CHALLENGER, "0x00000000000000000000000000000000000000dd"]
    for index, challenger in enumerate(challengers):
        _fund(court, sender, challenger)
        got = _challenge(
            court,
            sender,
            claim_id,
            challenger=challenger,
            counter_evidence_url="https://example.org/evidence/" + str(index),
        )
        assert got == index

    _fund(court, sender, "0x00000000000000000000000000000000000000ee")
    with pytest.raises(Exception, match="challenge limit reached"):
        _challenge(
            court,
            sender,
            claim_id,
            challenger="0x00000000000000000000000000000000000000ee",
            counter_evidence_url="https://example.org/evidence/4",
        )


def test_challenge_requires_bond_points(court, sender, clock):
    claim_id = _open_claim(court, sender, clock, bounty=1000)
    with pytest.raises(Exception, match="insufficient points for the bond"):
        _challenge(court, sender, claim_id)  # challenger never used the faucet


def test_challenge_rejects_a_closed_claim(court, sender, clock, mock_llm):
    claim_id = _open_claim(court, sender, clock, window=60)
    _fund(court, sender, CHALLENGER)
    clock.close_window(60)
    with sender(POSTER):
        court.settle(claim_id)
    with pytest.raises(Exception, match="claim is not open"):
        _challenge(court, sender, claim_id)


# --------------------------------------------------------------------------- accounting


def test_challenge_escrows_the_bond_and_returns_the_index(court, sender, clock):
    claim_id = _open_claim(court, sender, clock, bounty=1000)
    _fund(court, sender, CHALLENGER)
    assert court.escrowed_points() == 1000

    index = _challenge(court, sender, claim_id)
    stored = court.claims[claim_id]

    assert index == 0
    assert stored.challenge_count == 1
    assert court.challenges["0:0"].challenger == CHALLENGER
    assert court.challenges["0:0"].bond == 100  # 10% of the bounty
    assert court.points_of(CHALLENGER) == 100000 - 100
    assert court.escrowed_points() == 1100
    assert court.payout_for(claim_id, CHALLENGER) == 0  # nothing is owed while OPEN


def test_challenge_freezes_the_counter_snapshot(court, sender, clock):
    claim_id = _open_claim(court, sender, clock)
    _fund(court, sender, CHALLENGER)
    _challenge(court, sender, claim_id, counter_snapshot="c" * 5000)
    assert len(court.challenges["0:0"].counter_snapshot) == MAX_COUNTER_SNAPSHOT_CHARS
