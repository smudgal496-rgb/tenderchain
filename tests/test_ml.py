"""Tests for the AI part."""
import numpy as np
import pytest

from ml.contracts import load_contracts, overrun_table
from ml.engine import Engine
from ml.features import connected_groups
from ml.models import LogisticRegression, RandomForest, load_model, roc_auc
from ml.nlp import match_requirements

REQUIREMENTS = ["Use bitumen grade VG-30", "Build storm water drains on both sides"]
GOOD = "We lay VG-30 grade bitumen. Storm water drains are built on both sides."


def evaluate(*bids):
    tender = {"estimated_value": 10_000_000, "expected_days": 180, "category": "Construction",
              "requirements": REQUIREMENTS}
    rows = [{"bid_id": n, "bidder": n, "amount": a, "days": d, "proposal": p} for n, a, d, p in bids]
    profiles = {b["bidder"]: {"past_contracts": 10, "past_overruns": 1} for b in rows}
    return {r["bidder"]: r for r in Engine().evaluate(tender, rows, profiles)}


@pytest.mark.parametrize("model", [LogisticRegression(), RandomForest(trees=10)])
def test_models_learn_and_survive_saving(model):
    X = np.random.default_rng(0).normal(size=(400, 3))
    y = (X[:, 1] > 0.3).astype(int)
    model.fit(X, y)
    assert roc_auc(y, model.predict(X)) > 0.95
    assert np.allclose(load_model(model.to_dict()).predict(X), model.predict(X))


def test_auc_counts_ties_as_half():
    assert roc_auc([0, 1, 0, 1], [1, 1, 1, 1]) == 0.5


def test_absurdly_cheap_bid_is_flagged_and_does_not_hurt_honest_bids():
    results = evaluate(("honest", 9_500_000, 175, GOOD), ("cheap", 4_800_000, 60, GOOD))
    assert any("Unusual bid" in f for f in results["cheap"]["flags"])
    assert results["honest"]["parts"]["price"] == 100
    assert not any("Unusual bid" in f for f in results["honest"]["flags"])


def test_copied_proposal_is_flagged():
    results = evaluate(("a", 9_500_000, 175, GOOD), ("b", 9_900_000, 180, GOOD + " Thank you."))
    assert any("similar" in f for f in results["a"]["flags"])


def test_missing_requirement_is_reported():
    score, details = match_requirements(REQUIREMENTS, "We lay VG-30 grade bitumen.")
    assert [d["matched"] for d in details] == [True, False]
    assert 0 < score < 100


def test_groups_join_linked_pairs():
    assert connected_groups([("a", "b"), ("b", "c"), ("x", "y")]) == [["a", "b", "c"], ["x", "y"]]


def test_vendor_history_only_uses_earlier_contracts():
    data = load_contracts()
    table = overrun_table(data)
    first = ~data["vendor_id"].duplicated()
    assert (table["past_contracts"][first] == 0).all()
    assert (table["past_contracts"][~first] > 0).all()
