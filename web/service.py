"""The main actions of the system, shared by the website and the demo data.

This file joins the three parts: it signs transactions, sends them to the blockchain,
keeps private data in the store, and asks the AI engine for advice.
"""
import json
import secrets

from blockchain.block import Transaction
from blockchain.crypto import create_key_pair, decrypt, encrypt, hash_data, make_commitment, sha256
from ml.features import MIN_TENDERS_TOGETHER


class Service:
    def __init__(self, network, store, engine):
        self.network, self.store, self.engine = network, store, engine

    # ---------- accounts ----------

    def new_account(self, username, password, password_hash, role, organisation, profile=None):
        """Create keys and return a signed registration. The caller submits it to the network."""
        private_key, public_key = create_key_pair(password)
        profile = profile or {}
        tx = Transaction("REGISTER_USER", username, {
            "role": role, "organisation": organisation, "public_key": public_key,
            "profile_hash": hash_data(profile)}, self.network.clock()).sign(private_key, password)
        self.store.add_account(username, password_hash, private_key, profile)
        return tx

    def register_bidder(self, username, password, password_hash, organisation, profile):
        tx = self.new_account(username, password, password_hash, "bidder", organisation, profile)
        try:
            self.network.submit([tx])
        except Exception:
            self.store.remove_account(username)
            raise

    def send(self, kind, sender, password, **data):
        """Sign one action with the sender's private key and add it to the blockchain."""
        key = self.store.account(sender)["private_key"]
        tx = Transaction(kind, sender, data, self.network.clock()).sign(key, password)
        return self.network.submit([tx])

    def verify_bidder(self, auditor, password, bidder):
        # The hash is computed from the profile the auditor is looking at. If the profile was
        # edited after registration, the smart contract refuses.
        profile = self.store.account(bidder)["profile"]
        return self.send("VERIFY_BIDDER", auditor, password, username=bidder, profile_hash=hash_data(profile))

    # ---------- bids ----------

    def submit_bid(self, username, password, tender_id, amount, days, proposal):
        bid_id = "BID-" + secrets.token_hex(4).upper()
        secret = {"amount": amount, "days": days, "proposal": proposal, "salt": secrets.token_hex(16)}
        self.store.save("sealed:" + bid_id, encrypt(json.dumps(secret), password))
        self.send("SUBMIT_BID", username, password, tender_id=tender_id, bid_id=bid_id,
                  commitment=make_commitment(amount, days, sha256(proposal), secret["salt"]))
        return bid_id

    def open_bid(self, username, password, tender_id, bid_id):
        secret = json.loads(decrypt(self.store.load("sealed:" + bid_id), password))
        self.send("OPEN_BID", username, password, tender_id=tender_id, bid_id=bid_id, amount=secret["amount"],
                  days=secret["days"], proposal_hash=sha256(secret["proposal"]), salt=secret["salt"])
        self.store.save("proposal:" + bid_id, secret["proposal"])

    # ---------- AI ----------

    def evaluate(self, tender):
        """AI ranking of the opened bids. Proposals that no longer match their hash are refused."""
        bids, profiles, problems = [], {}, []
        for bid in tender["bids"].values():
            if not bid["opened"]:
                continue
            proposal = self.store.load("proposal:" + bid["bid_id"]) or ""
            if sha256(proposal) != bid["proposal_hash"]:
                problems.append(f"The proposal of {bid['bidder']} does not match its blockchain hash.")
                proposal = ""
            bids.append({"bid_id": bid["bid_id"], "bidder": bid["bidder"], "amount": bid["amount"],
                         "days": bid["days"], "proposal": proposal})
            profiles[bid["bidder"]] = self.store.account(bid["bidder"])["profile"]
        return self.engine.evaluate(tender, bids, profiles), problems

    def award(self, officer, password, tender, bid_id, reason):
        results, problems = self.evaluate(tender)
        report = json.dumps({"tender_id": tender["tender_id"], "results": results, "problems": problems})
        self.send("AWARD_TENDER", officer, password, tender_id=tender["tender_id"], bid_id=bid_id,
                  recommended_bid=results[0]["bid_id"] if results else "", reason=reason,
                  report_hash=sha256(report))
        self.store.save("report:" + tender["tender_id"], report)

    def saved_report(self, tender):
        """Return (results, is_genuine) for an awarded tender."""
        text = self.store.load("report:" + tender["tender_id"])
        if text is None:
            return [], False
        return json.loads(text)["results"], sha256(text) == tender["award"]["report_hash"]

    def collusion(self):
        """Run ring detection over every tender that has been awarded."""
        bids = []
        for tender in self.network.contract.tenders.values():
            if tender["award"]:
                bids += [{"tender_id": tender["tender_id"], "bidder": b["bidder"], "amount": b["amount"],
                          "won": b["bid_id"] == tender["award"]["bid_id"]}
                         for b in tender["bids"].values() if b["opened"]]
        pairs, groups = self.engine.find_collusion(bids)
        return pairs, groups, MIN_TENDERS_TOGETHER
