"""Tests for the blockchain. Run all tests with:  python -m pytest"""
import pytest

from blockchain.block import Transaction, merkle_root
from blockchain.crypto import create_key_pair, decrypt, encrypt, make_commitment, WrongPassword
from blockchain.network import Network, NetworkError
from blockchain.smart_contract import ContractError

PASSWORD = "secret1"
KEYS = {name: create_key_pair(PASSWORD) for name in ("officer", "auditor", "alpha", "beta")}


class World:
    """A small network with a clock we control."""

    def __init__(self, folder):
        self.now = "2025-03-01T10:00:00"
        self.net = Network(folder, clock=lambda: self.now)
        self.net.submit([self.tx("REGISTER_USER", n, role=n, organisation=n, public_key=KEYS[n][1])
                         for n in ("officer", "auditor")])
        for name in ("alpha", "beta"):
            self.send("REGISTER_USER", name, role="bidder", organisation=name, public_key=KEYS[name][1],
                      profile_hash="p")
            self.send("VERIFY_BIDDER", "auditor", username=name, profile_hash="p")

    def tx(self, kind, sender, **data):
        return Transaction(kind, sender, data, self.now).sign(KEYS[sender][0], PASSWORD)

    def send(self, kind, sender, **data):
        return self.net.submit([self.tx(kind, sender, **data)])

    def create_tender(self):
        self.send("CREATE_TENDER", "officer", tender_id="T1", estimated_value=1000, expected_days=10,
                  deadline="2025-03-02T10:00:00", opening_deadline="2025-03-03T10:00:00",
                  milestones=[{"title": "Half", "percent": 40}, {"title": "Rest", "percent": 60}])

    def bid(self, name, amount):
        self.send("SUBMIT_BID", name, tender_id="T1", bid_id=name, commitment=make_commitment(amount, 9, "h", "s"))

    def open(self, name, amount):
        self.send("OPEN_BID", name, tender_id="T1", bid_id=name, amount=amount, days=9, proposal_hash="h", salt="s")

    def award(self, name, recommended, reason=""):
        self.send("AWARD_TENDER", "officer", tender_id="T1", bid_id=name, recommended_bid=recommended,
                  reason=reason, report_hash="r")


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


@pytest.fixture
def opened(world):
    world.create_tender()
    world.bid("alpha", 900)
    world.bid("beta", 950)
    world.now = "2025-03-02T11:00:00"
    world.open("alpha", 900)
    world.open("beta", 950)
    return world


def test_full_life_of_a_tender(opened):
    opened.award("alpha", recommended="alpha")
    for number in (0, 1):
        opened.send("SUBMIT_MILESTONE", "alpha", tender_id="T1", milestone=number, evidence="done")
        opened.send("APPROVE_MILESTONE", "officer", tender_id="T1", milestone=number)
    tender = opened.net.contract.tenders["T1"]
    assert tender["status"] == "completed"
    assert [m["paid"] for m in tender["milestones"]] == [360, 540]


def test_price_cannot_change_after_sealing(world):
    world.create_tender()
    world.bid("alpha", 900)
    world.now = "2025-03-02T11:00:00"
    with pytest.raises(ContractError, match="does not match"):
        world.open("alpha", 800)


def test_bids_stay_closed_until_the_deadline(world):
    world.create_tender()
    world.bid("alpha", 900)
    with pytest.raises(ContractError, match="after the deadline"):
        world.open("alpha", 900)
    world.now = "2025-03-02T11:00:00"
    with pytest.raises(ContractError, match="closed"):
        world.bid("beta", 100)


def test_ignoring_the_ai_needs_a_reason(opened):
    with pytest.raises(ContractError, match="written reason"):
        opened.award("beta", recommended="alpha")
    opened.award("beta", recommended="alpha", reason="Alpha has no local office.")
    assert opened.net.contract.tenders["T1"]["award"]["bidder"] == "beta"


def test_nobody_can_become_an_officer_later(world):
    private, public = create_key_pair(PASSWORD)
    tx = Transaction("REGISTER_USER", "eve", {"role": "officer", "organisation": "x", "public_key": public},
                     world.now).sign(private, PASSWORD)
    with pytest.raises(ContractError, match="founding block"):
        world.net.submit([tx])


def test_forged_signature_is_rejected(world):
    tx = Transaction("CREATE_TENDER", "officer", {"tender_id": "T9"}, world.now).sign(KEYS["alpha"][0], PASSWORD)
    with pytest.raises(ContractError, match="signature"):
        world.net.submit([tx])


@pytest.mark.parametrize("attack, clue", [
    ("edit", "Merkle root"), ("remine", "signature"), ("delete", "differs from the majority")])
def test_attacks_are_detected_and_repaired(opened, attack, clue):
    height = len(opened.net.blocks)
    opened.net.attack("department", attack)
    damaged = opened.net.nodes[0]
    assert clue in damaged.problem
    assert len(opened.net.blocks) == height
    opened.net.repair("department")
    assert all(not node.problem for node in opened.net.nodes)


def test_no_majority_stops_the_network(opened):
    opened.net.attack("department", "edit")
    opened.net.attack("auditor", "edit")
    with pytest.raises(NetworkError):
        opened.award("alpha", recommended="alpha")


def test_chain_survives_a_restart(opened):
    again = Network(opened.net.folder)
    assert again.contract.tenders["T1"]["bids"]["alpha"]["amount"] == 900


def test_merkle_root_changes_with_order():
    assert merkle_root(["a", "b", "c"]) != merkle_root(["b", "a", "c"])


def test_sealed_text_needs_the_right_password():
    sealed = encrypt("900", PASSWORD)
    assert decrypt(sealed, PASSWORD) == "900"
    with pytest.raises(WrongPassword):
        decrypt(sealed, "wrong")
