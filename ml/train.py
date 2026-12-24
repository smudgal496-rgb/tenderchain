"""Trains and tests every model. Run it with:  python -m ml.train

Every model follows the same steps:
  1. TRAIN on one part of the data.
  2. VALIDATE on a second part, to choose the better model and the alert threshold.
  3. TEST once on a third part that was never used before. Only this score is reported.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .contracts import OVERRUN_FEATURES, load_contracts, overrun_table
from .features import BID_FEATURES, PAIR_FEATURES, bid_table, pair_table
from .models import LogisticRegression, RandomForest, best_f1_threshold, precision_recall_f1, roc_auc
from .nlp import MATCH_THRESHOLD, best_threshold, pair_scores
from .nlp_pairs import TEST_PAIRS, TUNING_PAIRS
from .simulate import simulate_market

OUTPUT = Path(__file__).resolve().parent / "trained_models.json"


def scores(y, probability, flagged):
    precision, recall, f1 = precision_recall_f1(y, flagged)
    return {"auc": round(roc_auc(y, probability), 3), "precision": round(precision, 3),
            "recall": round(recall, 3), "f1": round(f1, 3)}


def permutation_importance(model, X, y, features):
    """Shuffle one column at a time. The more the AUC drops, the more the model relied on it."""
    rng = np.random.default_rng(0)
    base, result = roc_auc(y, model.predict(X)), {}
    for i, name in enumerate(features):
        drops = []
        for _ in range(5):
            shuffled = X.copy()
            shuffled[:, i] = rng.permutation(shuffled[:, i])
            drops.append(base - roc_auc(y, model.predict(shuffled)))
        result[name] = round(float(np.mean(drops)), 4)
    return dict(sorted(result.items(), key=lambda item: -item[1]))


def train_and_test(name, features, train, validate, test, baseline):
    """Each part is (X, y). `baseline` is a simple score the models have to beat."""
    (X1, y1), (X2, y2), (X3, y3) = [(np.asarray(X, float), np.asarray(y, int)) for X, y in (train, validate, test)]
    candidates = {"Logistic regression": LogisticRegression().fit(X1, y1),
                  "Random forest": RandomForest().fit(X1, y1)}
    validation_auc = {k: round(roc_auc(y2, m.predict(X2)), 3) for k, m in candidates.items()}
    chosen = max(validation_auc, key=validation_auc.get)

    results = {}
    for k, m in candidates.items():
        threshold = best_f1_threshold(y2, m.predict(X2))
        probability = m.predict(X3)
        results[k] = {**scores(y3, probability, probability >= threshold), "threshold": threshold}
    model, threshold = candidates[chosen], results[chosen]["threshold"]
    flagged = model.predict(X3) >= threshold
    limit = max(np.unique(baseline(X2)), key=lambda t: precision_recall_f1(y2, baseline(X2) >= t)[2])
    report = {
        "chosen": chosen, "validation_auc": validation_auc, "test": results,
        "baseline": scores(y3, baseline(X3), baseline(X3) >= limit),
        "rows": {"train": len(y1), "validate": len(y2), "test": len(y3)},
        "positive_rate_test": round(float(y3.mean()), 3),
        "confusion": {"true_alarm": int((flagged & (y3 == 1)).sum()), "false_alarm": int((flagged & (y3 == 0)).sum()),
                      "missed": int((~flagged & (y3 == 1)).sum()), "correct_clear": int((~flagged & (y3 == 0)).sum())},
        "importance": permutation_importance(model, X3, y3, features),
    }
    print(f"\n=== {name} ===\n{json.dumps(report, indent=2)}")
    return {"features": features, "threshold": threshold, "model": model.to_dict()}, report


def market_part(seeds, kind):
    tables, labels = [], []
    for seed in seeds:
        bids, rings = simulate_market(seed)
        if kind == "bids":
            tables.append(bid_table(bids))
            labels.extend(bids["abnormal"])
        else:
            pairs = pair_table(bids)
            tables.append(pairs[PAIR_FEATURES])
            labels.extend((a, b) in rings for a, b in zip(pairs["a"], pairs["b"]))
    return pd.concat(tables), labels


def main():
    models, reports = {}, {}

    models["fraud"], reports["fraud"] = train_and_test(
        "Abnormal bids (simulated data)", BID_FEATURES,
        market_part([1, 2, 3], "bids"), market_part([4], "bids"), market_part([5, 6], "bids"),
        baseline=lambda X: abs(X[:, BID_FEATURES.index("price_vs_estimate")] - 1))

    models["collusion"], reports["collusion"] = train_and_test(
        "Collusion between bidders (simulated data)", PAIR_FEATURES,
        market_part([11, 12, 13], "pairs"), market_part(range(14, 20), "pairs"),
        market_part(range(30, 60), "pairs"),  # few pairs cheat, so many markets are needed for a stable score
        baseline=lambda X: X[:, PAIR_FEATURES.index("together_rate")])

    # Real data is split by time: learn from the past, test on the future.
    # 2022 is left out because those contracts were too new to have a final amount.
    contracts = load_contracts()
    table, year = overrun_table(contracts), contracts["year"]
    part = lambda years: (table[years], contracts["overrun"][years])
    models["overrun"], reports["overrun"] = train_and_test(
        "Cost overrun (real Asheville contracts)", OVERRUN_FEATURES,
        part(year <= 2016), part(year.isin([2017, 2018])), part(year.isin([2019, 2020, 2021])),
        baseline=lambda X: X[:, OVERRUN_FEATURES.index("past_overrun_rate")])

    labels = [label for _, _, label in TEST_PAIRS]
    flagged = [s >= MATCH_THRESHOLD for s in pair_scores(TEST_PAIRS)]
    precision, recall, f1 = precision_recall_f1(labels, flagged)
    reports["nlp"] = {"best_threshold_on_tuning_pairs": best_threshold(TUNING_PAIRS),
                      "threshold_used": MATCH_THRESHOLD, "test_pairs": len(labels),
                      "accuracy": round(float(np.mean(np.array(labels) == np.array(flagged))), 3),
                      "precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3)}
    print(f"\n=== Requirement matching (hand-written pairs) ===\n{json.dumps(reports['nlp'], indent=2)}")

    OUTPUT.write_text(json.dumps({"models": models, "reports": reports}), encoding="utf-8")
    print(f"\nSaved {OUTPUT.name}")


if __name__ == "__main__":
    main()
