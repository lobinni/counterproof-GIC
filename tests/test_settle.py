"""Settlement: the window, the judge path, the verdict parser and the payout ledger."""

import json

import pytest

from conftest import contract_module

POSTER = "0x00000000000000000000000000000000000000aa"
CHALLENGER = "0x00000000000000000000000000000000000000bb"

parse = contract_module._parse_verdict


def _faucet(court, sender, address):
    with sender(address):
        court.claim_faucet()


def _post(court, sender, bounty=1000, window=120):
    with sender(POSTER):
        return court.post_claim(
            "The Eiffel Tower is located in London, England.",
            "The claim evidence must place the tower in the stated city.",
            "https://en.wikipedia.org/wiki/Eiffel_Tower",
            "",
            bounty,
            window,
        )


def _challenge(court, sender, claim_id, challenger=CHALLENGER, url="https://en.wikipedia.org/wiki/Paris"):
    with sender(challenger):
        return court.challenge(
            claim_id,
            "The evidence places the tower in Paris, France.",
            url,
            "",
        )


# --------------------------------------------------------------------------- window


def test_settle_reverts_before_the_window_closes(court, sender, clock):
    _faucet(court, sender, POSTER)
    claim_id = _post(court, sender, window=300)
    _faucet(court, sender, CHALLENGER)
    _challenge(court, sender, claim_id)

    with sender(POSTER):
        with pytest.raises(Exception, match="challenge window is still open"):
            court.settle(claim_id)
    assert court.claims[claim_id].status == "OPEN"
    assert court.escrowed_points() == 1000 + 100  # bounty + bond still held


def test_settle_reverts_twice(court, sender, clock, mock_llm):
    _faucet(court, sender, POSTER)
    claim_id = _post(court, sender, window=60)
    clock.close_window(60)
    with sender(POSTER):
        court.settle(claim_id)
    with sender(POSTER):
        with pytest.raises(Exception, match="claim is not open"):
            court.settle(claim_id)


# --------------------------------------------------------------------------- outcomes


def test_unchallenged_claim_settles_undecided_and_returns_the_bounty(court, sender, clock):
    _faucet(court, sender, POSTER)
    claim_id = _post(court, sender, bounty=700, window=60)
    clock.close_window(60)

    with sender("0x00000000000000000000000000000000000000ff"):
        outcome = court.settle(claim_id)  # anyone may settle

    stored = court.claims[claim_id]
    assert outcome == "UNDECIDED"
    assert stored.status == "SETTLED"
    assert stored.winner == ""
    assert stored.reason == "Challenge window closed with no challenges."
    assert court.payout_for(claim_id, POSTER) == 700
    assert court.escrowed_points() == 700


def test_refuted_claim_pays_the_named_challenger(court, sender, clock, mock_web, mock_llm):
    mock_web("wikipedia.org/wiki/Eiffel_Tower", "The Eiffel Tower is on the Champ de Mars in Paris, France.")
    mock_web("wikipedia.org/wiki/Paris", "Paris is the capital of France.")
    mock_llm(
        json.dumps(
            {
                "outcome": "REFUTED",
                "winning_challenge": 0,
                "reason": "The claim evidence places the tower in Paris, not London.",
            }
        )
    )

    _faucet(court, sender, POSTER)
    claim_id = _post(court, sender, bounty=1000, window=60)
    _faucet(court, sender, CHALLENGER)
    _challenge(court, sender, claim_id)
    clock.close_window(60)

    with sender("0x00000000000000000000000000000000000000ff"):
        outcome = court.settle(claim_id)

    stored = court.claims[claim_id]
    assert outcome == "REFUTED"
    assert stored.winner == CHALLENGER
    assert "Paris" in stored.reason
    assert court.payout_for(claim_id, CHALLENGER) == 1000 + 100
    assert court.payout_for(claim_id, POSTER) == 0
    assert court.payout_for(claim_id, "0x00000000000000000000000000000000000000ff") == 0


def test_refuted_payout_is_conserved(court, sender, clock, mock_web, mock_llm):
    """Escrow conservation: every point held by the contract is owed to exactly one party."""
    mock_web("wikipedia.org/wiki/Eiffel_Tower", "Paris, France.")
    mock_web("wikipedia.org/wiki/Paris", "Paris.")
    mock_llm('{"outcome": "REFUTED", "winning_challenge": 0, "reason": "Decisive page."}')

    _faucet(court, sender, POSTER)
    claim_id = _post(court, sender, bounty=900, window=60)
    _faucet(court, sender, CHALLENGER)
    _challenge(court, sender, claim_id)
    clock.close_window(60)
    with sender(POSTER):
        court.settle(claim_id)

    owed = (
        court.payout_for(claim_id, POSTER)
        + court.payout_for(claim_id, CHALLENGER)
        + court.payout_for(claim_id, "0x00000000000000000000000000000000000000ff")
    )
    assert owed == court.escrowed_points() == 990


def test_survives_forfeits_every_bond_to_the_poster(court, sender, clock, mock_llm):
    mock_llm('{"outcome": "SURVIVES", "winning_challenge": -1, "reason": "Criteria met."}')

    _faucet(court, sender, POSTER)
    claim_id = _post(court, sender, bounty=1000, window=60)
    _faucet(court, sender, CHALLENGER)
    _challenge(court, sender, claim_id)
    clock.close_window(60)
    with sender(POSTER):
        court.settle(claim_id)

    assert court.claims[claim_id].outcome == "SURVIVES"
    assert court.claims[claim_id].winner == ""
    assert court.payout_for(claim_id, CHALLENGER) == 0
    assert court.payout_for(claim_id, POSTER) == 1100

    with sender(CHALLENGER):
        with pytest.raises(Exception, match="nothing to claim"):
            court.claim_payout(claim_id)


def test_undecided_returns_the_bounty_and_the_bonds(court, sender, clock, mock_llm):
    mock_llm('{"outcome": "UNDECIDED", "winning_challenge": -1, "reason": "Evidence is thin."}')

    _faucet(court, sender, POSTER)
    claim_id = _post(court, sender, bounty=500, window=60)
    _faucet(court, sender, CHALLENGER)
    _challenge(court, sender, claim_id)
    clock.close_window(60)
    with sender(POSTER):
        court.settle(claim_id)

    assert court.payout_for(claim_id, POSTER) == 500
    assert court.payout_for(claim_id, CHALLENGER) == 50


def test_unfetchable_evidence_still_settles(court, sender, clock, mock_llm):
    """No mock_web registered: both pages fail to fetch, the judge still returns a verdict."""
    mock_llm('{"outcome": "UNDECIDED", "winning_challenge": -1, "reason": "Pages unavailable."}')

    _faucet(court, sender, POSTER)
    claim_id = _post(court, sender, window=60)
    _faucet(court, sender, CHALLENGER)
    _challenge(court, sender, claim_id)
    clock.close_window(60)
    with sender(POSTER):
        assert court.settle(claim_id) == "UNDECIDED"


# --------------------------------------------------------------------------- pull payments


def test_payout_is_pulled_once_and_never_twice(court, sender, clock, mock_llm):
    mock_llm('{"outcome": "REFUTED", "winning_challenge": 0, "reason": "Decisive."}')

    _faucet(court, sender, POSTER)
    claim_id = _post(court, sender, bounty=1000, window=60)
    _faucet(court, sender, CHALLENGER)
    _challenge(court, sender, claim_id)
    clock.close_window(60)
    with sender(POSTER):
        court.settle(claim_id)

    before = court.points_of(CHALLENGER)
    with sender(CHALLENGER):
        assert court.claim_payout(claim_id) == 1100
    assert court.points_of(CHALLENGER) == before + 1100
    assert court.escrowed_points() == 0
    assert court.payout_for(claim_id, CHALLENGER) == 0

    with sender(CHALLENGER):
        with pytest.raises(Exception, match="payout already claimed"):
            court.claim_payout(claim_id)


def test_pull_closes_the_escrow_completely(court, sender, clock, mock_llm):
    mock_llm('{"outcome": "UNDECIDED", "winning_challenge": -1, "reason": "Open."}')
    _faucet(court, sender, POSTER)
    claim_id = _post(court, sender, bounty=800, window=60)
    _faucet(court, sender, CHALLENGER)
    _challenge(court, sender, claim_id)
    clock.close_window(60)
    with sender(POSTER):
        court.settle(claim_id)
        court.claim_payout(claim_id)
    with sender(CHALLENGER):
        court.claim_payout(claim_id)
    assert court.escrowed_points() == 0


# --------------------------------------------------------------------------- verdict parser


@pytest.mark.parametrize(
    "raw, expected_outcome, expected_index",
    [
        ('{"outcome": "REFUTED", "winning_challenge": 0, "reason": "x"}', "REFUTED", 0),
        ('{"outcome": "refuted", "winning_challenge": 1, "reason": "x"}', "REFUTED", 1),
        ('{"outcome": "DISPROVED", "winning_challenge": 0, "reason": "x"}', "REFUTED", 0),
        ('{"outcome": "SURVIVES", "winning_challenge": -1, "reason": "x"}', "SURVIVES", -1),
        ('{"outcome": "UPHELD", "winning_challenge": -1, "reason": "x"}', "SURVIVES", -1),
        ('{"outcome": "INCONCLUSIVE", "winning_challenge": -1, "reason": "x"}', "UNDECIDED", -1),
        ("```json\n{\"outcome\": \"REFUTED\", \"winning_challenge\": 0, \"reason\": \"x\"}\n```", "REFUTED", 0),
        ('noise {"outcome": "UNDECIDED", "winning_challenge": -1, "reason": "x"} noise', "UNDECIDED", -1),
    ],
)
def test_parse_accepts_realistic_model_output(raw, expected_outcome, expected_index):
    outcome, index, _reason = parse(raw, 2)
    assert outcome == expected_outcome
    assert index == expected_index


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "not json at all",
        '{"outcome": "MAYBE"}',
        '{"outcome": "REFUTED"}',  # no winning challenge
        '{"outcome": "REFUTED", "winning_challenge": 7, "reason": "x"}',  # out of range
        '{"outcome": "REFUTED", "winning_challenge": "zero", "reason": "x"}',
        "{broken json",
        "[]",
        None,
    ],
)
def test_parse_fails_safe_to_undecided(raw):
    outcome, index, reason = parse(raw, 2)
    assert outcome == "UNDECIDED"
    assert index == -1
    assert reason  # always explains itself


def test_parse_truncates_the_reason():
    _outcome, _index, reason = parse(
        '{"outcome": "SURVIVES", "winning_challenge": -1, "reason": "' + "r" * 900 + '"}', 1
    )
    assert len(reason) == contract_module.MAX_REASON_CHARS
