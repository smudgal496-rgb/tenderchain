"""Uses the trained models inside the website.

The AI only advises. It ranks bids and raises flags with reasons, and a human officer decides.
"""
import json
from pathlib import Path

import pandas as pd

from .contracts import overrun_features
from .features import PAIR_FEATURES, bid_features, connected_groups, pair_table
from .models import load_model
from .nlp import copied_proposals, match_requirements

MODEL_FILE = Path(__file__).resolve().parent / "trained_models.json"

# How much each part counts in the final score. They add up to 100.
WEIGHTS = {"price": 40, "technical": 30, "reliability": 20, "time": 10}

# The overrun model was trained on US dollars and our tenders are in rupees. Approximate rate.
RUPEES_PER_DOLLAR = 85


class Engine:
    def __init__(self, path=MODEL_FILE):
        saved = json.loads(Path(path).read_text(encoding="utf-8"))
        self.reports = saved["reports"]
        self.models = {name: {**m, "model": load_model(m["model"])} for name, m in saved["models"].items()}

    def _predict(self, name, rows):
        entry = self.models[name]
        return entry["model"].predict(pd.DataFrame(rows)[entry["features"]].to_numpy(float)).tolist()

    def evaluate(self, tender, bids, profiles):
        """Score every opened bid of one tender. Returns the bids, best first.

        bids      [{bid_id, bidder, amount, days, proposal}]
        profiles  {bidder: {past_contracts, past_overruns}}
        """
        if not bids:
            return []
        estimate, expected_days = tender["estimated_value"], tender["expected_days"]
        bid_rows = [bid_features(b["amount"], b["days"], estimate, expected_days,
                                 [o["amount"] for o in bids if o is not b]) for b in bids]
        risk_rows = [overrun_features(b["amount"] / RUPEES_PER_DOLLAR, tender["category"],
                                      profiles[b["bidder"]]["past_contracts"],
                                      profiles[b["bidder"]]["past_overruns"]) for b in bids]
        copies = copied_proposals({b["bid_id"]: b["proposal"] for b in bids})
        name_of = {b["bid_id"]: b["bidder"] for b in bids}

        # The best normal bid sets the standard for price and time. Otherwise one absurdly
        # cheap bid would make every honest bid look expensive.
        abnormal_scores = self._predict("fraud", bid_rows)
        limit = self.models["fraud"]["threshold"]
        normal = [b for b, score in zip(bids, abnormal_scores) if score < limit] or bids
        lowest, fastest = min(b["amount"] for b in normal), min(b["days"] for b in normal)

        results = []
        for bid, row, abnormal, risk in zip(bids, bid_rows, abnormal_scores, self._predict("overrun", risk_rows)):
            technical, matches = match_requirements(tender["requirements"], bid["proposal"])
            parts = {
                "price": min(100, 100 * lowest / bid["amount"]),
                "technical": technical,
                "reliability": 100 * (1 - risk),
                "time": min(100, 100 * fastest / bid["days"]),
            }
            flags = []
            if abnormal >= limit:
                flags.append("Unusual bid: " + self._explain_bid(row))
            for first, second, similarity in copies:
                if bid["bid_id"] in (first, second):
                    other = name_of[second if bid["bid_id"] == first else first]
                    flags.append(f"The proposal text is {similarity:.0%} similar to the one from {other}.")
            missing = [m["requirement"] for m in matches if not m["matched"]]
            if missing:
                flags.append(f"{len(missing)} of {len(matches)} requirements were not found in the proposal.")
            results.append({
                "bid_id": bid["bid_id"], "bidder": bid["bidder"], "amount": bid["amount"], "days": bid["days"],
                "score": round(sum(WEIGHTS[k] * parts[k] for k in WEIGHTS) / 100, 1),
                "parts": {k: round(v, 1) for k, v in parts.items()},
                "abnormal_probability": round(abnormal, 3), "overrun_risk": round(risk, 3),
                "matches": matches, "flags": flags,
            })
        return sorted(results, key=lambda r: (-r["score"], r["bid_id"]))

    @staticmethod
    def _explain_bid(row):
        reasons = []
        if row["price_vs_estimate"] < 0.75:
            reasons.append(f"the price is {1 - row['price_vs_estimate']:.0%} below the estimate")
        if row["price_vs_estimate"] > 1.25:
            reasons.append(f"the price is {row['price_vs_estimate'] - 1:.0%} above the estimate")
        if row["time_vs_expected"] < 0.65:
            reasons.append(f"the duration is only {row['time_vs_expected']:.0%} of the expected time")
        if row["closest_price_gap"] < -3:
            reasons.append("the price is almost identical to another bid")
        return (", ".join(reasons) or "the combination of price and duration is rare in normal bids") + "."

    def find_collusion(self, bids):
        """Look for rings across all past tenders. `bids` rows: tender_id, bidder, amount, won."""
        columns = ["tender_id", "bidder", "amount", "won"]
        pairs = pair_table(pd.DataFrame(bids, columns=columns))
        if pairs.empty:
            return [], []
        pairs["probability"] = self._predict("collusion", pairs[PAIR_FEATURES])
        flagged = pairs[pairs["probability"] >= self.models["collusion"]["threshold"]]
        flagged = flagged.sort_values("probability", ascending=False)
        return flagged.to_dict("records"), connected_groups(zip(flagged["a"], flagged["b"]))
