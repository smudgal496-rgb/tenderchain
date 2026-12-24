"""Real data: contracts of the City of Asheville, USA (archive/Munis_Contracts_Asheville.csv).

Each row is a signed contract with its original amount and its revised (final) amount.
From these we build a real label: did the contract cost over 10% more than agreed?

What this dataset cannot do: it has no losing bids and no fraud labels, so the fraud and
collusion models use simulated data instead (see simulate.py).
"""
from pathlib import Path

import numpy as np
import pandas as pd

CSV_PATH = Path(__file__).resolve().parent.parent / "archive" / "Munis_Contracts_Asheville.csv"
OVERRUN_LIMIT = 1.10
# Used as the starting guess for a vendor with no history. It is close to the average in the data.
AVERAGE_OVERRUN = 0.20

# The city's codes, grouped into the categories used on our website.
CATEGORIES = {
    "CON": "Construction",
    "GS": "General services",
    "GENERAL": "General services",
    "PRO": "Professional services",
    "IT/TECH": "IT and technology",
    "LS": "Lease and rental",
    "RNT": "Lease and rental",
}
CATEGORY_NAMES = ["Construction", "General services", "Professional services", "IT and technology",
                  "Lease and rental", "Other"]
OVERRUN_FEATURES = ["contract_size", "round_amount", "past_contracts", "past_overrun_rate",
                    "new_vendor"] + CATEGORY_NAMES


def overrun_features(amount, category, past_contracts, past_overruns):
    """Describe one contract using only facts known on the day it is signed."""
    row = {
        "contract_size": float(np.log10(amount)),
        "round_amount": float(amount % 1000 == 0),
        "past_contracts": float(np.log1p(past_contracts)),
        # Two imaginary average contracts are added, so one bad contract does not mean a 100% rate.
        "past_overrun_rate": (past_overruns + 2 * AVERAGE_OVERRUN) / (past_contracts + 2),
        "new_vendor": float(past_contracts == 0),
    }
    row.update({name: float(name == category) for name in CATEGORY_NAMES})
    return row


def load_contracts(path=CSV_PATH):
    data = pd.read_csv(path)
    # Contract numbers look like 91800268: a 9, the year (18), then a serial number.
    data["year"] = 2000 + data["contract_number"] // 100000 - 900
    data["category"] = data["contract_type"].str.split().str[0].map(CATEGORIES).fillna("Other")
    # Tiny original amounts such as 25 dollars are placeholders, not real prices.
    data = data[(data["original_amount"] >= 500) & data["revised_amount"].notna()]
    data = data.sort_values(["contract_number", "OBJECTID"]).reset_index(drop=True)
    data["overrun"] = (data["revised_amount"] / data["original_amount"] > OVERRUN_LIMIT).astype(int)
    return data


def overrun_table(data):
    """overrun_features for every contract, counting only the vendor's earlier contracts.

    Limitation: an earlier contract may still have been running when the next one was signed,
    so its final amount might not have been known yet.
    """
    by_vendor = data.groupby("vendor_id")["overrun"]
    earlier = by_vendor.cumcount()
    earlier_overruns = by_vendor.cumsum() - data["overrun"]
    rows = [overrun_features(*values) for values in
            zip(data["original_amount"], data["category"], earlier, earlier_overruns)]
    return pd.DataFrame(rows, columns=OVERRUN_FEATURES)
