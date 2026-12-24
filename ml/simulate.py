"""Creates simulated data for training.

Governments do not publish data labelled "this bid was fraud", so we simulate a
market from known patterns of bid rigging:

  - cover bidding: ring members bid slightly above the member chosen to win
  - rotation:      ring members take turns to win
  - abnormal bids: far too cheap, far too expensive, copied, or impossibly fast

It also contains honest neighbours: local companies that often bid for the same tenders
but set their prices independently. Without them, "they always appear together" would be
enough to catch every ring, which is not true in real life.

Because we create the data, we know the right answers and can measure the models.
The results show how the models do on simulated data, not on real tenders.
"""
import numpy as np
import pandas as pd

CATEGORY_COUNT = 5


def simulate_market(seed, tenders=400, bidders=120, rings=8, neighbour_groups=10):
    """Return (bids, ring_pairs).

    bids has one row per bid. ring_pairs is the set of (bidder, bidder) pairs that cheat together.
    """
    rng = np.random.default_rng(seed)
    category_of = {b: b % CATEGORY_COUNT for b in range(bidders)}

    # Pick the secret rings: three bidders from the same category.
    free = set(range(bidders))
    ring_list = []
    for r in range(rings):
        options = [b for b in sorted(free) if category_of[b] == r % CATEGORY_COUNT]
        members = [int(b) for b in rng.choice(options, size=3, replace=False)]
        free -= set(members)
        # Some rings cooperate almost every time, others only sometimes. That makes them harder to find.
        ring_list.append({"members": members, "category": r % CATEGORY_COUNT,
                          "strength": rng.choice([0.9, 0.6]), "turn": 0})

    neighbours = []
    for n in range(neighbour_groups):
        options = [b for b in sorted(free) if category_of[b] == n % CATEGORY_COUNT]
        members = [int(b) for b in rng.choice(options, size=3, replace=False)]
        free -= set(members)
        neighbours.append({"members": members, "category": n % CATEGORY_COUNT,
                           "attendance": rng.uniform(0.75, 1.0)})

    rows = []
    for tender in range(tenders):
        category = int(rng.integers(CATEGORY_COUNT))
        estimate = float(np.exp(rng.normal(16.5, 1.0)))
        expected_days = int(rng.integers(60, 540))
        bids = []

        def honest_bid(bidder):
            price = estimate * np.clip(rng.normal(0.97, 0.08), 0.72, 1.3)
            days = expected_days * np.clip(rng.normal(1.0, 0.12), 0.65, 1.5)
            bids.append({"bidder": bidder, "amount": price, "days": days, "abnormal": False})

        rivals = [b for b in sorted(free) if category_of[b] == category]
        for bidder in rng.choice(rivals, size=int(rng.integers(2, 7)), replace=False):
            honest_bid(int(bidder))

        for group in neighbours:
            if group["category"] == category and rng.random() < 0.45:
                for member in group["members"]:
                    if rng.random() < group["attendance"]:
                        honest_bid(member)

        for ring in ring_list:
            if ring["category"] != category:
                continue
            if rng.random() > 0.45:
                # Ring members also bid alone and honestly at times, which hides the ring.
                if rng.random() < 0.3:
                    honest_bid(ring["members"][int(rng.integers(3))])
                continue
            if rng.random() < ring["strength"]:
                winner = ring["members"][ring["turn"] % 3]
                ring["turn"] += 1
                winning_price = estimate * rng.uniform(0.88, 1.0)
                for member in ring["members"]:
                    cover = 1.0 if member == winner else 1 + rng.uniform(0.015, 0.06)
                    bids.append({"bidder": member, "amount": winning_price * cover,
                                 "days": expected_days * rng.normal(1.0, 0.08), "abnormal": False})
            else:
                for member in ring["members"]:
                    if rng.random() < 0.6:
                        honest_bid(member)

        # Turn a few bids into abnormal ones.
        for bid in bids:
            if rng.random() > 0.06:
                continue
            kind = rng.choice(["too_low", "too_high", "copied", "too_fast"])
            bid["abnormal"] = True
            if kind == "too_low":
                bid["amount"] = estimate * rng.uniform(0.45, 0.72)
            elif kind == "too_high":
                bid["amount"] = estimate * rng.uniform(1.3, 1.9)
            elif kind == "too_fast":
                bid["days"] = expected_days * rng.uniform(0.25, 0.6)
            else:
                other = bids[int(rng.integers(len(bids)))]
                if other is bid:
                    other = bids[0] if bid is not bids[0] else bids[1]
                bid["amount"] = other["amount"] * (1 + rng.uniform(-0.0005, 0.0005))

        lowest = min(bids, key=lambda b: b["amount"])
        for bid in bids:
            rows.append({"tender_id": tender, "estimate": estimate, "expected_days": expected_days,
                         "won": bid is lowest, **bid})

    pairs = {tuple(sorted((a, b))) for ring in ring_list
             for a in ring["members"] for b in ring["members"] if a != b}
    return pd.DataFrame(rows), pairs
