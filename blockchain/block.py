"""Transactions and blocks: the building pieces of the chain."""
import uuid
from dataclasses import asdict, dataclass, field

from .crypto import hash_data, is_signature_valid, sha256, sign, to_json

# A block hash must start with this many zeros. Each extra zero makes mining 16 times harder.
DIFFICULTY = 3


@dataclass
class Transaction:
    """One signed action, for example 'Deccan Builders submitted a bid'."""
    type: str
    sender: str
    data: dict
    timestamp: str
    tx_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    signature: str = ""

    def message(self):
        """The exact text that gets signed: everything except the signature itself."""
        content = asdict(self)
        content.pop("signature")
        return to_json(content)

    def sign(self, locked_private_key, password):
        self.signature = sign(self.message(), locked_private_key, password)
        return self

    def is_signed_by(self, public_key):
        return is_signature_valid(self.message(), self.signature, public_key)

    def hash(self):
        return hash_data(asdict(self))


def merkle_root(hashes):
    """Combine many transaction hashes into one by hashing them in pairs, level by level.

            root
           /    \\
        h12      h34
       /   \\    /   \\
      h1   h2  h3   h4
    """
    if not hashes:
        return sha256("")
    while len(hashes) > 1:
        if len(hashes) % 2:
            hashes = hashes + [hashes[-1]]
        hashes = [sha256(hashes[i] + hashes[i + 1]) for i in range(0, len(hashes), 2)]
    return hashes[0]


@dataclass
class Block:
    index: int
    timestamp: str
    transactions: list
    previous_hash: str
    merkle_root: str = ""
    nonce: int = 0
    hash: str = ""

    def compute_merkle_root(self):
        return merkle_root([tx.hash() for tx in self.transactions])

    def compute_hash(self):
        header = f"{self.index}|{self.timestamp}|{self.merkle_root}|{self.previous_hash}|{self.nonce}"
        return sha256(header)

    def mine(self):
        """Proof of work: keep changing the nonce until the hash starts with enough zeros."""
        self.merkle_root = self.compute_merkle_root()
        self.nonce = 0
        self.hash = self.compute_hash()
        while not self.hash.startswith("0" * DIFFICULTY):
            self.nonce += 1
            self.hash = self.compute_hash()
        return self

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        data = dict(data)
        data["transactions"] = [Transaction(**tx) for tx in data["transactions"]]
        return cls(**data)


def genesis_block():
    """The first block. It is identical on every node because nothing in it is random."""
    return Block(index=0, timestamp="2025-01-01T00:00:00", transactions=[], previous_hash="0" * 64).mine()
