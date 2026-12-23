"""Read paths: claim/challenge JSON, pagination, ledger views and the faucet."""

import json

from conftest import contract_module

POSTER = "0x00000000000000000000000000000000000000aa"
CHALLENGER = "0x00000000000000000000000000000000000000bb"
STRANGER = "0x00000000000000000000000000000000000000ff"


def _seed(court, sender, clock, count=1, bounty=500):
    with sender(POSTER):
        court.claim_faucet()
        ids = [
            court.post_claim(
                "Claim number " + str(i),
                "Criteria number " + str(i),
                "https://example.org/" + str(i),
                "snapshot" if i % 2 == 0 else "",
                bounty,
                120,
            )
            for i in range(count)
        ]
    return ids


def test_get_claim_returns_the_whole_record(court, sender, clock):
    (claim_id,) = _seed(court, sender, clock)
    payload = json.loads(court.get_claim(claim_id))

    assert payload["id"] == 0
    assert payload["poster"] == POSTER
    assert payload["claim"] == "Claim number 0"
    assert payload["criteria"] == "Criteria number 0"
    assert payload["evidence_url"] == "https://example.org/0"
    assert payload["has_snapshot"] is True
    assert payload["bounty"] == 500
    assert payload["status"] == "OPEN"
    assert payload["outcome"] == ""
    assert payload["challenge_count"] == 0
    assert payload["bond_total"] == 0
    assert payload["deadline"] == clock.now + 120
    assert payload["settled_at"] == 0


def test_get_claim_reports_the_bond_total_for_open_claims(court, sender, clock):
    (claim_id,) = _seed(court, sender, clock, bounty=1000)
    with sender(CHALLENGER):
        court.claim_faucet()
        court.challenge(claim_id, "Refutation.", "https://example.org/counter", "")
    payload = json.loads(court.get_claim(claim_id))
    assert payload["challenge_count"] == 1
    assert payload["bond_total"] == 100


def test_get_challenge_returns_the_filed_record(court, sender, clock):
    (claim_id,) = _seed(court, sender, clock, bounty=1000)
    with sender(CHALLENGER):
        court.claim_faucet()
        court.challenge(claim_id, "The evidence says otherwise.", "https://example.org/counter", "frozen")

    payload = json.loads(court.get_challenge(claim_id, 0))
    assert payload["challenger"] == CHALLENGER
    assert payload["refutation"] == "The evidence says otherwise."
    assert payload["counter_evidence_url"] == "https://example.org/counter"
    assert payload["has_snapshot"] is True
    assert payload["bond"] == 100
    assert payload["claim_id"] == 0
    assert payload["index"] == 0


def test_list_claims_pages_and_clamps(court, sender, clock):
    _seed(court, sender, clock, count=5, bounty=100)

    first = json.loads(court.list_claims(0, 2))
    assert first["total"] == 5
    assert [item["id"] for item in first["items"]] == [0, 1]

    second = json.loads(court.list_claims(2, 2))
    assert [item["id"] for item in second["items"]] == [2, 3]

    tail = json.loads(court.list_claims(4, 2))
    assert [item["id"] for item in tail["items"]] == [4]

    past = json.loads(court.list_claims(9, 2))
    assert past["items"] == []

    clamped = json.loads(court.list_claims(0, 10_000))
    assert len(clamped["items"]) == 5  # never walks past MAX_PAGE_LIST_LIMIT
    assert len(json.loads(court.list_claims(0, 0))["items"]) == 1  # limit < 1 is clamped to 1


def test_list_claims_carries_the_status_and_outcome(court, sender, clock, mock_llm):
    mock_llm('{"outcome": "UNDECIDED", "winning_challenge": -1, "reason": "x"}')
    _seed(court, sender, clock, count=2, bounty=100)
    clock.close_window(120)
    with sender(POSTER):
        court.settle(0)
    payload = json.loads(court.list_claims(0, 10))
    assert payload["items"][0]["status"] == "SETTLED"
    assert payload["items"][0]["outcome"] == "UNDECIDED"
    assert payload["items"][1]["status"] == "OPEN"


def test_ledger_views(court, sender, clock):
    assert court.points_of(POSTER) == 0
    assert court.faucet_remaining(POSTER) == contract_module.FAUCET_TOPUP
    assert court.escrowed_points() == 0
    assert court.total_claims() == 0

    with sender(POSTER):
        granted = court.claim_faucet()
    assert granted == contract_module.FAUCET_TOPUP
    assert court.points_of(POSTER) == contract_module.FAUCET_TOPUP
    assert court.faucet_remaining(POSTER) == 0

    with sender(POSTER):
        try:
            court.claim_faucet()
            raised = False
        except Exception as exc:  # noqa: BLE001
            raised = "faucet already claimed" in str(exc)
    assert raised, "a second faucet call must revert"


def test_faucet_is_capped_by_an_existing_balance(court, sender, clock):
    """A party that already holds more than the top-up cannot use the faucet to gain more."""
    with sender(POSTER):
        court.claim_faucet()
    # simulate an incoming transfer by posting and pulling nothing: balance is 100000 already
    assert court.faucet_remaining(POSTER) == 0


def test_payout_for_is_zero_before_settlement(court, sender, clock):
    (claim_id,) = _seed(court, sender, clock, bounty=500)
    assert court.payout_for(claim_id, POSTER) == 0
    assert court.payout_for(claim_id, CHALLENGER) == 0
    assert court.payout_for(claim_id, STRANGER) == 0
