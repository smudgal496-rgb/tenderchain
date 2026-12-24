"""Feature engineering: turning raw bids into numbers a model can learn from.

The same functions are used for training and inside the website, so the models
always see data prepared in exactly the same way.
"""
from itertools import combinations

import numpy as np
import pandas as pd

BID_FEATURES = ["price_vs_estimate", "closest_price_gap", "time_vs_expected"]
PAIR_FEATURES = ["together_rate", "price_difference", "price_spread", "shared_wins", "turn_taking"]

# Two companies must meet in at least this many tenders before we judge them.
MIN_TENDERS_TOGETHER = 3


def bid_features(amount, days, estimate, expected_days, other_amounts):
    """Describe one bid. Ratios are used so a small tender and a huge one can be compared."""
    # Only near-identical prices are suspicious, so every gap above 5% counts as 5%.
    gap = min([abs(amount - other) / amount for other in other_amounts] + [0.05])
    return {
        "price_vs_estimate": amount / estimate,
        # The log scale spreads out tiny gaps, so 0.01% and 2% look clearly different.
        "closest_price_gap": float(np.log10(gap + 0.0001)),
        "time_vs_expected": days / expected_days,
    }


def bid_table(bids):
    """bid_features for every row of a table of bids."""
    rows = []
    for _, group in bids.groupby("tender_id", sort=False):
        amounts = group["amount"].tolist()
        for i, bid in enumerate(group.itertuples()):
            rows.append(bid_features(bid.amount, bid.days, bid.estimate, bid.expected_days,
                                     amounts[:i] + amounts[i + 1:]))
    return pd.DataFrame(rows, columns=BID_FEATURES, index=bids.index)


def pair_table(bids):
    """Describe how every two companies behave when they bid in the same tenders.

    together_rate     how often they appear together
    price_difference  average gap between their prices
    price_spread      how much that gap changes (cover bids keep a steady gap)
    shared_wins       how often one of the two wins
    turn_taking       1.0 means they win equally often, 0.0 means only one of them wins
    """
    tenders_of = bids.groupby("bidder")["tender_id"].nunique()
    meetings = {}
    for _, group in bids.groupby("tender_id", sort=False):
        entries = sorted(zip(group["bidder"], group["amount"], group["won"]))
        for (a, price_a, won_a), (b, price_b, won_b) in combinations(entries, 2):
            gap = abs(price_a - price_b) / min(price_a, price_b)
            meetings.setdefault((a, b), []).append((gap, bool(won_a), bool(won_b)))

    rows = []
    for (a, b), records in meetings.items():
        if len(records) < MIN_TENDERS_TOGETHER:
            continue
        gaps = [r[0] for r in records]
        wins_a, wins_b = sum(r[1] for r in records), sum(r[2] for r in records)
        rows.append({
            "a": a, "b": b, "tenders_together": len(records),
            "together_rate": len(records) / min(tenders_of[a], tenders_of[b]),
            "price_difference": float(np.mean(gaps)),
            "price_spread": float(np.std(gaps)),
            "shared_wins": (wins_a + wins_b) / len(records),
            "turn_taking": min(wins_a, wins_b) / max(wins_a, wins_b) if max(wins_a, wins_b) else 0.0,
        })
    return pd.DataFrame(rows, columns=["a", "b", "tenders_together"] + PAIR_FEATURES)


def connected_groups(pairs):
    """Join suspicious pairs into groups: if A-B and B-C are linked, then A, B, C are one group.

    This is the 'connected components' problem from graph theory, solved with a depth-first search.
    """
    neighbours = {}
    for a, b in pairs:
        neighbours.setdefault(a, set()).add(b)
        neighbours.setdefault(b, set()).add(a)
    groups, visited = [], set()
    for start in sorted(neighbours):
        if start in visited:
            continue
        group, stack = [], [start]
        while stack:
            company = stack.pop()
            if company in visited:
                continue
            visited.add(company)
            group.append(company)
            stack.extend(neighbours[company] - visited)
        groups.append(sorted(group))
    return groups
