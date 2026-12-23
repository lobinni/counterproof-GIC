"""Guards and happy path for CounterProof.post_claim."""

import pytest

from conftest import contract_module

POSTER = "0x00000000000000000000000000000000000000aa"


def _faucet(court, sender, address):
    with sender(address):
        court.claim_faucet()


def _post(court, sender, **overrides):
    args = {
        "claim": "The dataset was cleaned and validated before training.",
        "criteria": "The evidence page must describe a validation step and its result.",
        "evidence_url": "https://example.org/report",
        "evidence_snapshot": "",
        "bounty": 500,
        "window_seconds": 300,
    }
    args.update(overrides)
    with sender(POSTER):
        return court.post_claim(**args)


# --------------------------------------------------------------------------- guards


def test_post_rejects_a_caller_with_no_points(court, sender, clock):
    with pytest.raises(Exception, match="insufficient points"):
        _post(court, sender)


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"claim": "   "}, "claim must be non-empty"),
        ({"criteria": ""}, "criteria must be non-empty"),
        ({"evidence_url": "http://insecure.example"}, "must start with https://"),
        ({"evidence_url": "https://example.org/" + "x" * 600}, "at most 500"),
        ({"bounty": 0}, "bounty must be at least 1"),
        ({"bounty": 100001}, "bounty must be at most 100000"),
        ({"window_seconds": 59}, "window_seconds must be at least 60"),
        ({"window_seconds": 2592001}, "window_seconds must be at most 2592000"),
        ({"claim": "c" * 301}, "claim must be at most 300 characters"),
        ({"criteria": "x" * 1001}, "criteria must be at most 1000 characters"),
    ],
)
def test_post_validates_every_input(court, sender, clock, overrides, message):
    _faucet(court, sender, POSTER)
    with pytest.raises(Exception, match=message):
        _post(court, sender, **overrides)


def test_post_rejects_an_oversized_refutation_style_snapshot_only_by_truncation(court, sender, clock):
    """Snapshots are not rejected, they are bounded: the stored text can never exceed the
    fence the prompt assumes."""
    _faucet(court, sender, POSTER)
    claim_id = _post(court, sender, evidence_snapshot="s" * 9000)
    stored = court.claims[claim_id]
    assert len(stored.evidence_snapshot) == contract_module.MAX_CLAIM_SNAPSHOT_CHARS


# --------------------------------------------------------------------------- happy path


def test_post_escrows_the_bounty_and_assigns_a_sequential_id(court, sender, clock):
    _faucet(court, sender, POSTER)
    assert court.total_claims() == 0
    assert court.escrowed_points() == 0

    first = _post(court, sender, bounty=500)
    second = _post(court, sender, bounty=1000)

    assert (first, second) == (0, 1)
    assert court.total_claims() == 2
    assert court.points_of(POSTER) == 100000 - 1500
    assert court.escrowed_points() == 1500
    assert court.faucet_remaining(POSTER) == 0


def test_post_stores_criteria_and_deadline_frozen_at_submission(court, sender, clock):
    _faucet(court, sender, POSTER)
    claim_id = _post(
        court,
        sender,
        criteria="Evidence must state the validation result explicitly.",
        window_seconds=600,
    )
    stored = court.claims[claim_id]
    assert stored.status == "OPEN"
    assert stored.outcome == ""
    assert stored.winner == ""
    assert stored.challenge_count == 0
    assert stored.deadline == clock.now + 600
    assert stored.created_at == clock.now
    assert stored.criteria == "Evidence must state the validation result explicitly."


def test_post_strips_the_claim_text(court, sender, clock):
    _faucet(court, sender, POSTER)
    claim_id = _post(court, sender, claim="   padded claim   ")
    assert court.claims[claim_id].claim == "padded claim"
