"""Tests for the website: a whole tender through the real pages, and the access rules."""
import re

import pytest
from werkzeug.security import generate_password_hash

from web.app import create_app
from web.demo import create_demo

PASSWORD = "secret1"


class Browser:
    def __init__(self, app, username, password=PASSWORD):
        self.client = app.test_client()
        self.password = password
        self.post("/login", username=username)

    def get(self, path):
        return self.client.get(path)

    def post(self, path, **form):
        self.client.get("/login")
        with self.client.session_transaction() as session:
            token = session["token"]
        response = self.client.post(path, data={"token": token, "password": self.password, **form},
                                    follow_redirects=True)
        return response.get_data(as_text=True)


@pytest.fixture
def site(tmp_path):
    clock = {"now": "2025-03-01T10:00:00"}
    app = create_app(tmp_path, clock=lambda: clock["now"])
    service, hashed = app.service, generate_password_hash(PASSWORD)
    service.network.submit([service.new_account(n, PASSWORD, hashed, n, n) for n in ("officer", "auditor")])
    for name in ("alpha", "beta"):
        service.register_bidder(name, PASSWORD, hashed, name.title() + " Ltd",
                                {"registration_no": name, "past_contracts": 5, "past_overruns": 1})
    return app, clock


def test_a_tender_from_start_to_finish(site):
    app, clock = site
    officer, auditor, alpha, beta = [Browser(app, n) for n in ("officer", "auditor", "alpha", "beta")]
    for name in ("alpha", "beta"):
        assert "The bidder is verified" in auditor.post("/bidders", username=name)
    page = officer.post("/tenders/new", title="New school", category="Construction", description="A school",
                        requirements="Use M30 grade concrete", estimated_value=1000000, expected_days=100,
                        milestones="All work, 100", bidding_minutes=60, opening_minutes=60)
    assert "published on the blockchain" in page
    tender_id = re.search(r"TND-[0-9A-F]{6}", page).group()
    path = "/tenders/" + tender_id

    assert "Your bid is sealed" in alpha.post(path + "/bid", amount=950000, days=95,
                                              proposal="We use M30 grade concrete.")
    beta.post(path + "/bid", amount=990000, days=99, proposal="Trust us.")
    assert "950,000" not in officer.get(path).get_data(as_text=True)

    clock["now"] = "2025-03-01T11:30:00"
    for bidder in (alpha, beta):
        page = bidder.get(path).get_data(as_text=True)
        bid_id = re.search(r'name="bid_id" value="(BID-\w+)"', page).group(1)
        assert "matches its sealed hash" in bidder.post(path + "/open", bid_id=bid_id)

    page = officer.get(path).get_data(as_text=True)
    winner = re.search(r'<option value="(BID-\w+)">Alpha Ltd', page).group(1)
    assert "contract is awarded" in officer.post(path + "/award", bid_id=winner)
    assert "milestone is submitted" in alpha.post(path + "/submit-milestone", milestone=0, evidence="Built")
    assert "payment is recorded" in officer.post(path + "/approve-milestone", milestone=0)
    assert app.service.network.contract.tenders[tender_id]["status"] == "completed"


def test_pages_respect_roles(site):
    app, _ = site
    bidder = Browser(app, "alpha")
    assert bidder.get("/bidders").status_code == 403
    assert bidder.get("/tenders/new").status_code == 403
    assert app.test_client().get("/").status_code == 302


def test_forms_need_the_security_token(site):
    app, _ = site
    response = app.test_client().post("/login", data={"username": "officer", "password": PASSWORD})
    assert response.status_code == 400


def test_edited_profile_cannot_be_verified(site):
    app, _ = site
    store = app.service.store
    account = store.account("alpha")
    store.remove_account("alpha")
    store.add_account("alpha", account["password_hash"], account["private_key"],
                      {**account["profile"], "past_overruns": 0})
    assert "changed after registration" in Browser(app, "auditor").post("/bidders", username="alpha")


def test_demo_data_and_every_page(tmp_path):
    create_demo(tmp_path / "demo")
    app = create_app(tmp_path / "demo")
    _, groups, _ = app.service.collusion()
    assert ["navbharat", "shakti", "trimurti"] in groups
    auditor = Browser(app, "auditor", "demo123")
    for path in ("/", "/bidders", "/collusion", "/blockchain", "/integrity", "/models",
                 "/tenders/TND-001", "/tenders/TND-101", "/tenders/TND-102"):
        assert auditor.get(path).status_code == 200, path
    page = auditor.post("/integrity", node="public", action="remine")
    assert "Problem found" in page and "signature" in page
