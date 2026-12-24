"""Fills the system with example data, so there is something to show in a presentation.

All companies are invented. Three of them (Shakti, Trimurti and Navbharat) act as a
bid-rigging ring: they take turns to win and the other two bid slightly higher.
The AI is not told about this.
"""
import random
import shutil
from datetime import datetime, timedelta
from pathlib import Path

from werkzeug.security import generate_password_hash

from blockchain.network import Network
from ml.engine import Engine

from .service import Service
from .store import Store

PASSWORD = "demo123"
OFFICER, AUDITOR = "officer", "auditor"
RING = ["shakti", "trimurti", "navbharat"]
COMPANIES = {  # username: (company, past contracts, past contracts over budget)
    "shakti": ("Shakti Infra", 14, 5),
    "trimurti": ("Trimurti Constructions", 11, 4),
    "navbharat": ("Navbharat Roads", 9, 3),
    "deccan": ("Deccan Builders", 22, 2),
    "sahyadri": ("Sahyadri Engineering", 16, 2),
    "coastal": ("Coastal Works", 7, 3),
    "greenline": ("Greenline Projects", 12, 1),
    "metro": ("Metro Civil", 5, 1),
}
PLACES = ["Ward 3", "Lake Road", "Station Road", "Market Yard", "Hill View", "River Bank", "Old Town",
          "College Road", "Ward 9", "Temple Street", "Bus Depot", "Civil Lines"]
REQUIREMENTS = ["Use bitumen grade VG-30 for the road surface", "Build storm water drains on both sides",
                "Install LED street lights every 30 metres", "Appoint a qualified site safety officer"]
# Different ways to answer each requirement, so honest proposals do not look copied.
ANSWERS = [
    ["The road surface will be laid with VG-30 grade bitumen.",
     "For the surface we buy bitumen of VG-30 grade directly from the refinery.",
     "VG-30 bitumen is mixed in our own plant and rolled while hot."],
    ["Storm water drains will be constructed along both sides.",
     "Covered concrete drains on both sides carry storm water to the main channel.",
     "Before paving, we dig and line the storm drains on both sides."],
    ["LED street lights will be fixed at 30 metre spacing.",
     "Every 30 metres there will be a steel pole with an LED street light.",
     "Our electricians install the LED street lights, 30 metres apart, with underground cables."],
    ["A certified safety officer will be on site every day.",
     "Our qualified safety officer trains workers and keeps an accident register.",
     "Site safety is managed by a full time officer with ten years of experience."],
]
CLOSINGS = ["Our own machines are ready to start.", "Work begins within ten days of the order.",
            "We employ sixty trained local workers.", "Weekly progress photographs will be shared with the engineer."]


def create_demo(folder):
    folder = Path(folder)
    try:
        _create(folder)
    except BaseException:
        # Half-finished demo data would be confusing, so remove it and start again next time.
        shutil.rmtree(folder, ignore_errors=True)
        raise


def _create(folder):
    rng = random.Random(7)
    clock = {"now": datetime.now().replace(microsecond=0) - timedelta(days=90)}
    network = Network(folder, clock=lambda: clock["now"].isoformat())
    service = Service(network, Store(folder / "private.db"), Engine())

    def wait(**time):
        clock["now"] += timedelta(**time)

    def proposal(company, skip=()):
        lines = [rng.choice(options) for i, options in enumerate(ANSWERS) if i not in skip]
        rng.shuffle(lines)
        return " ".join([f"{company} is pleased to submit this proposal.", *lines, *rng.sample(CLOSINGS, 2)])

    # ---------- accounts ----------
    hashed = generate_password_hash(PASSWORD)
    network.submit([
        service.new_account(OFFICER, PASSWORD, hashed, "officer", "Public Works Department"),
        service.new_account(AUDITOR, PASSWORD, hashed, "auditor", "State Audit Office")])
    for number, (username, (company, contracts, overruns)) in enumerate(COMPANIES.items(), start=101):
        service.register_bidder(username, PASSWORD, hashed, company, {
            "registration_no": f"DEMO-{number}", "past_contracts": contracts, "past_overruns": overruns})
        service.verify_bidder(AUDITOR, PASSWORD, username)
    # Left unverified, so the auditor's check can be shown live.
    service.register_bidder("newbuild", PASSWORD, hashed, "NewBuild Startups", {
        "registration_no": "DEMO-120", "past_contracts": 1, "past_overruns": 0})

    def create_tender(tender_id, title, estimate, days, open_for):
        deadline = clock["now"] + open_for
        service.send("CREATE_TENDER", OFFICER, PASSWORD, tender_id=tender_id, title=title,
                     category="Construction", description=f"{title}, including drainage, lighting and site safety.",
                     requirements=REQUIREMENTS, estimated_value=estimate, expected_days=days,
                     milestones=[{"title": "Base layer and drains", "percent": 40},
                                 {"title": "Road surface", "percent": 40},
                                 {"title": "Lights and handover", "percent": 20}],
                     deadline=deadline.isoformat(), opening_deadline=(deadline + timedelta(days=1)).isoformat())

    def bid_and_open(tender_id, bids):
        placed = [(who, service.submit_bid(who, PASSWORD, tender_id, *bid)) for who, bid in bids.items()]
        wait(days=1, hours=1)
        for who, bid_id in placed:
            service.open_bid(who, PASSWORD, tender_id, bid_id)

    # ---------- twelve finished tenders ----------
    turn = 0
    for number, place in enumerate(PLACES, start=1):
        tender_id, estimate, days = f"TND-{number:03}", rng.randrange(40, 400) * 100_000, rng.randrange(90, 300)
        create_tender(tender_id, f"Road repair at {place}", estimate, days, timedelta(days=1))
        honest = [c for c in COMPANIES if c not in RING]
        bids = {who: (round(estimate * rng.uniform(0.9, 1.08)), round(days * rng.uniform(0.88, 1.12)),
                      proposal(COMPANIES[who][0])) for who in rng.sample(honest, 2 if number % 3 else 4)}
        if number % 3:  # the ring attacks two of every three tenders
            price, chosen = estimate * rng.uniform(0.85, 0.89), RING[turn % 3]
            turn += 1
            for member in RING:
                extra = 1 if member == chosen else 1 + rng.uniform(0.02, 0.05)
                bids[member] = (round(price * extra), round(days * rng.uniform(0.95, 1.05)),
                                proposal(COMPANIES[member][0]))
        bid_and_open(tender_id, bids)
        tender = network.contract.tenders[tender_id]
        cheapest = min(tender["bids"].values(), key=lambda b: b["amount"])
        service.award(OFFICER, PASSWORD, tender, cheapest["bid_id"], "Lowest price.")
        if number <= 2:
            for milestone in range(3):
                service.send("SUBMIT_MILESTONE", cheapest["bidder"], PASSWORD, tender_id=tender_id,
                             milestone=milestone, evidence="Work completed and photographed.")
                service.send("APPROVE_MILESTONE", OFFICER, PASSWORD, tender_id=tender_id, milestone=milestone)
        wait(days=4)

    # ---------- ready to evaluate: a copied proposal, an absurdly cheap bid and an incomplete one ----------
    create_tender("TND-101", "Ring road widening, phase 2", 25_000_000, 200, timedelta(days=1))
    original = proposal("Deccan Builders")
    bid_and_open("TND-101", {
        "deccan": (23_900_000, 190, original),
        "metro": (24_600_000, 205, original.replace("Deccan Builders", "Metro Civil")),
        "coastal": (12_100_000, 75, "We are the best company and will finish very fast."),
        "greenline": (24_100_000, 185, proposal("Greenline Projects", skip=(2,)))})

    # ---------- open now, so a new bid can be shown live ----------
    clock["now"] = datetime.now().replace(microsecond=0) - timedelta(minutes=5)
    create_tender("TND-102", "New approach road to the college campus", 9_000_000, 120, timedelta(days=7))
