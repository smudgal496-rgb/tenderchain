"""The smart contract: the rules of tendering written as code.

Every node runs every transaction through TenderContract.apply(). If a rule is
broken a ContractError is raised and the transaction never enters the chain, so
even a government officer cannot, for example, award a tender before it closes.

The contract keeps no separate storage. Its state (users, tenders, bids) is
rebuilt by replaying the chain from the first block.

Life of a tender:

  bidding -> opening -> evaluation -> awarded -> completed
  (it can be cancelled at any point before the award)
"""
from .crypto import make_commitment


class ContractError(Exception):
    """A rule of the smart contract was broken."""


def require(condition, message):
    if not condition:
        raise ContractError(message)


class TenderContract:
    def __init__(self):
        self.users = {}
        self.tenders = {}
        self.seen_transactions = set()

    # ---------- entry point ----------

    def apply(self, tx, block_index):
        """Check one transaction against all the rules, then update the state."""
        require(tx.tx_id not in self.seen_transactions, "This transaction was already recorded.")

        if tx.type == "REGISTER_USER":
            public_key = tx.data["public_key"]
        else:
            require(tx.sender in self.users, f"{tx.sender} is not registered on the blockchain.")
            public_key = self.users[tx.sender]["public_key"]
        require(tx.is_signed_by(public_key), f"The digital signature of {tx.sender} is not valid.")

        if tx.type == "REGISTER_USER":
            self._register_user(tx, block_index)
        else:
            actions = {
                "VERIFY_BIDDER": self._verify_bidder,
                "CREATE_TENDER": self._create_tender,
                "SUBMIT_BID": self._submit_bid,
                "OPEN_BID": self._open_bid,
                "AWARD_TENDER": self._award_tender,
                "CANCEL_TENDER": self._cancel_tender,
                "SUBMIT_MILESTONE": self._submit_milestone,
                "APPROVE_MILESTONE": self._approve_milestone,
            }
            require(tx.type in actions, f"Unknown transaction type: {tx.type}.")
            actions[tx.type](tx)
        self.seen_transactions.add(tx.tx_id)

    # ---------- users ----------

    def _register_user(self, tx, block_index):
        role = tx.data["role"]
        require(tx.sender not in self.users, "This username is already registered.")
        require(role in ("officer", "auditor", "bidder"), "Unknown role.")
        # Stops anyone from signing up later and calling themselves an officer.
        require(role == "bidder" or block_index == 1,
                "Officer and auditor accounts can only be created in the founding block.")
        self.users[tx.sender] = {
            "username": tx.sender,
            "role": role,
            "organisation": tx.data["organisation"],
            "public_key": tx.data["public_key"],
            "profile_hash": tx.data.get("profile_hash", ""),
            "verified": role != "bidder",
        }

    def _verify_bidder(self, tx):
        self._require_role(tx, "auditor")
        bidder = self.users.get(tx.data["username"])
        require(bidder and bidder["role"] == "bidder", "No such bidder.")
        require(not bidder["verified"], "This bidder is already verified.")
        require(bidder["profile_hash"] == tx.data["profile_hash"],
                "The bidder's profile was changed after registration.")
        bidder["verified"] = True

    # ---------- tender and bids ----------

    def _create_tender(self, tx):
        self._require_role(tx, "officer")
        d = tx.data
        require(d["tender_id"] not in self.tenders, "This tender ID already exists.")
        require(d["estimated_value"] > 0, "The estimated value must be more than zero.")
        require(d["expected_days"] > 0, "The expected duration must be more than zero.")
        require(d["deadline"] > tx.timestamp, "The bidding deadline must be in the future.")
        require(d["opening_deadline"] > d["deadline"], "The bid opening period must end after the deadline.")
        require(d["milestones"] and all(m["percent"] > 0 for m in d["milestones"]),
                "Every milestone needs a payment share above zero.")
        require(sum(m["percent"] for m in d["milestones"]) == 100, "Milestone payments must add up to 100%.")
        self.tenders[d["tender_id"]] = {
            **d,
            "officer": tx.sender,
            "created_at": tx.timestamp,
            "status": "open",
            "bids": {},
            "award": None,
            "cancel_reason": "",
            "milestones": [
                {"title": m["title"], "percent": m["percent"], "status": "pending", "evidence": "", "paid": 0}
                for m in d["milestones"]
            ],
        }

    def _submit_bid(self, tx):
        self._require_role(tx, "bidder")
        require(self.users[tx.sender]["verified"], "An auditor must verify your company before you can bid.")
        tender = self._tender(tx)
        require(self.stage(tender, tx.timestamp) == "bidding", "Bidding for this tender is closed.")
        require(all(b["bidder"] != tx.sender for b in tender["bids"].values()),
                "You have already submitted a bid for this tender.")
        require(tx.data["bid_id"] not in tender["bids"], "This bid ID already exists.")
        tender["bids"][tx.data["bid_id"]] = {
            "bid_id": tx.data["bid_id"],
            "bidder": tx.sender,
            "commitment": tx.data["commitment"],
            "submitted_at": tx.timestamp,
            "opened": False,
            "amount": None,
            "days": None,
            "proposal_hash": None,
        }

    def _open_bid(self, tx):
        tender = self._tender(tx)
        bid = self._bid(tender, tx)
        d = tx.data
        require(bid["bidder"] == tx.sender, "You can only open your own bid.")
        require(not bid["opened"], "This bid is already open.")
        require(self.stage(tender, tx.timestamp) == "opening",
                "Bids can only be opened after the deadline and before the opening period ends.")
        require(make_commitment(d["amount"], d["days"], d["proposal_hash"], d["salt"]) == bid["commitment"],
                "The opened bid does not match the sealed bid.")
        require(d["amount"] > 0 and d["days"] > 0, "The price and duration must be more than zero.")
        bid.update(opened=True, amount=d["amount"], days=d["days"], proposal_hash=d["proposal_hash"])

    # ---------- award and contract ----------

    def _award_tender(self, tx):
        tender = self._own_tender(tx)
        bid = self._bid(tender, tx)
        require(self.stage(tender, tx.timestamp) == "evaluation",
                "A tender can only be awarded once all bids are open or the opening period is over.")
        require(bid["opened"], "A bid that was never opened cannot win.")
        require(tx.data["recommended_bid"] == bid["bid_id"] or tx.data["reason"].strip(),
                "You chose a different bidder from the AI recommendation, so a written reason is required.")
        tender["status"] = "awarded"
        tender["award"] = {
            "bid_id": bid["bid_id"],
            "bidder": bid["bidder"],
            "amount": bid["amount"],
            "reason": tx.data["reason"],
            "recommended_bid": tx.data["recommended_bid"],
            "report_hash": tx.data["report_hash"],
            "awarded_at": tx.timestamp,
        }

    def _cancel_tender(self, tx):
        tender = self._own_tender(tx)
        require(tender["status"] == "open", "Only a tender that is not yet awarded can be cancelled.")
        require(tx.data["reason"].strip(), "A written reason is required to cancel a tender.")
        tender["status"] = "cancelled"
        tender["cancel_reason"] = tx.data["reason"]

    def _submit_milestone(self, tx):
        tender = self._tender(tx)
        require(tender["status"] == "awarded", "This contract is not active.")
        require(tender["award"]["bidder"] == tx.sender, "Only the winning contractor can do this.")
        number, milestone = self._milestone(tender, tx)
        require(milestone["status"] == "pending", "This milestone was already submitted.")
        require(all(m["status"] == "paid" for m in tender["milestones"][:number]),
                "Earlier milestones must be approved first.")
        require(tx.data["evidence"].strip(), "Describe the completed work.")
        milestone.update(status="submitted", evidence=tx.data["evidence"])

    def _approve_milestone(self, tx):
        tender = self._own_tender(tx)
        require(tender["status"] == "awarded", "This contract is not active.")
        _, milestone = self._milestone(tender, tx)
        require(milestone["status"] == "submitted", "The contractor has not submitted this milestone.")
        # The contract works out the payment itself, so nobody can type in a different amount.
        milestone.update(status="paid", paid=round(tender["award"]["amount"] * milestone["percent"] / 100, 2))
        if all(m["status"] == "paid" for m in tender["milestones"]):
            tender["status"] = "completed"

    # ---------- helpers ----------

    @staticmethod
    def stage(tender, now):
        """Work out the current stage from the clock and the bids."""
        if tender["status"] != "open":
            return tender["status"]
        if now < tender["deadline"]:
            return "bidding"
        all_open = all(b["opened"] for b in tender["bids"].values())
        if now < tender["opening_deadline"] and not all_open:
            return "opening"
        return "evaluation"

    def _require_role(self, tx, role):
        require(self.users[tx.sender]["role"] == role, f"This action needs the {role} role.")

    def _tender(self, tx):
        require(tx.data["tender_id"] in self.tenders, "No such tender.")
        return self.tenders[tx.data["tender_id"]]

    def _own_tender(self, tx):
        self._require_role(tx, "officer")
        tender = self._tender(tx)
        require(tender["officer"] == tx.sender, "Only the officer who created this tender can do this.")
        return tender

    @staticmethod
    def _bid(tender, tx):
        require(tx.data["bid_id"] in tender["bids"], "No such bid.")
        return tender["bids"][tx.data["bid_id"]]

    @staticmethod
    def _milestone(tender, tx):
        number = tx.data["milestone"]
        require(0 <= number < len(tender["milestones"]), "No such milestone.")
        return number, tender["milestones"][number]
