"""Three nodes that each keep a full copy of the chain and vote on every block.

In real life each node would run on a different organisation's server. Here all
three run on one computer and each saves its copy to its own JSON file, which is
enough to show why copies and majority voting make cheating visible.
"""
import copy
import json
import os
import threading
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from .block import DIFFICULTY, Block, genesis_block
from .smart_contract import ContractError, TenderContract

NODE_NAMES = {
    "department": "Government department",
    "auditor": "Audit office",
    "public": "Public observer",
}


class NetworkError(Exception):
    """The nodes could not agree."""


class InvalidBlock(Exception):
    """A block failed one of the integrity checks."""


def check_block(block, previous, contract):
    """Run every check on one block. `contract` moves forward by this block's transactions."""
    if block.index != previous.index + 1:
        raise InvalidBlock("The block number is out of order.")
    if block.previous_hash != previous.hash:
        raise InvalidBlock("The link to the previous block is broken.")
    if block.timestamp < previous.timestamp:
        raise InvalidBlock("The block is dated before the previous block.")
    if block.compute_merkle_root() != block.merkle_root:
        raise InvalidBlock("The transactions were edited: the Merkle root does not match.")
    if block.compute_hash() != block.hash:
        raise InvalidBlock("The block hash does not match its contents.")
    if not block.hash.startswith("0" * DIFFICULTY):
        raise InvalidBlock("The block was not mined: proof of work is missing.")
    for tx in block.transactions:
        if tx.timestamp != block.timestamp:
            raise InvalidBlock("A transaction has a different time from its block.")
        try:
            contract.apply(tx, block.index)
        except (KeyError, TypeError) as error:
            raise InvalidBlock("A transaction has missing or wrong data.") from error
        except ContractError as error:
            raise InvalidBlock(str(error)) from error


class Node:
    def __init__(self, key, folder):
        self.key = key
        self.name = NODE_NAMES[key]
        self.path = Path(folder) / f"node_{key}.json"
        self.blocks = []
        self.contract = TenderContract()
        self.problem = ""

    def load_and_check(self):
        """Read the file from disk and verify the whole chain from the first block."""
        self.blocks, self.contract, self.problem = [], TenderContract(), ""
        try:
            self.blocks = [Block.from_dict(b) for b in json.loads(self.path.read_text(encoding="utf-8"))]
        except (OSError, ValueError, KeyError, TypeError):
            self.problem = "The node's file is missing or unreadable."
            return
        if not self.blocks or self.blocks[0].to_dict() != genesis_block().to_dict():
            self.problem = "Block 0: The first block was changed."
            return
        for previous, block in zip(self.blocks, self.blocks[1:]):
            try:
                check_block(block, previous, self.contract)
            except InvalidBlock as error:
                self.problem = f"Block {block.index}: {error}"
                return

    def accept(self, block):
        """This node's vote: check the new block independently, and add it if it is valid."""
        contract = copy.deepcopy(self.contract)
        try:
            check_block(block, self.blocks[-1], contract)
        except InvalidBlock:
            return False
        self.blocks.append(block)
        self.contract = contract
        return True

    def save(self):
        text = json.dumps([b.to_dict() for b in self.blocks], indent=1, ensure_ascii=False)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(text, encoding="utf-8")
        # OneDrive or antivirus can hold the file for a moment, so try a few times.
        for attempt in range(10):
            try:
                os.replace(temporary, self.path)
                return
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.1)


class Network:
    def __init__(self, folder, clock=None):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.clock = clock or (lambda: datetime.now().isoformat(timespec="seconds"))
        self.lock = threading.RLock()
        self.nodes = [Node(key, self.folder) for key in NODE_NAMES]
        self.majority_node = None
        if not any(node.path.exists() for node in self.nodes):
            for node in self.nodes:
                node.blocks = [genesis_block()]
                node.save()
        self.audit()

    # ---------- reading ----------

    def _trusted_node(self):
        if self.majority_node is None:
            raise NetworkError("Fewer than two nodes agree, so the blockchain cannot be trusted right now.")
        return self.majority_node

    @property
    def contract(self):
        """The state (users, tenders, bids) agreed by the majority of nodes."""
        return self._trusted_node().contract

    @property
    def blocks(self):
        return self._trusted_node().blocks

    def audit(self):
        """Re-check every node from disk and find the version that most of them agree on."""
        with self.lock:
            for node in self.nodes:
                node.load_and_check()
            healthy = [node for node in self.nodes if not node.problem]
            votes = Counter(node.blocks[-1].hash for node in healthy)
            self.majority_node = None
            if votes:
                winning_hash, count = votes.most_common(1)[0]
                if count > len(self.nodes) / 2:
                    self.majority_node = next(n for n in healthy if n.blocks[-1].hash == winning_hash)
                    for node in healthy:
                        if node.blocks[-1].hash != winning_hash:
                            node.problem = (
                                "This copy is valid on its own, but it differs from the majority "
                                f"({len(node.blocks)} blocks instead of {len(self.majority_node.blocks)}).")
            return self.nodes

    # ---------- writing ----------

    def submit(self, transactions):
        """Put transactions in a new block, mine it, and add it if most nodes accept it."""
        with self.lock:
            self.audit()
            blocks = self.blocks

            # Try the rules on a copy first, so the user gets a clear message before any mining.
            trial = copy.deepcopy(self.contract)
            for tx in transactions:
                trial.apply(tx, len(blocks))

            block = Block(len(blocks), transactions[0].timestamp, transactions, blocks[-1].hash).mine()
            healthy = [node for node in self.nodes if not node.problem]
            votes = [node for node in healthy if node.accept(copy.deepcopy(block))]
            if len(votes) <= len(self.nodes) / 2:
                self.audit()
                raise NetworkError("The nodes rejected this block. Check that the computer's clock is correct.")
            for node in votes:
                node.save()
            return block

    def repair(self, key):
        """Replace a damaged copy with the version the majority agrees on."""
        with self.lock:
            self.audit()
            node = self._node(key)
            node.blocks = copy.deepcopy(self.blocks)
            node.save()
            self.audit()

    # ---------- attack simulator (for the demonstration only) ----------

    def attack(self, key, kind):
        """Damage one node's copy on purpose. Returns a sentence saying what was done.

        edit    change a bid price in the file              -> caught by the Merkle root
        remine  change a price and re-mine all later blocks -> caught by the digital signature
        delete  remove the newest block completely          -> caught by comparing with the majority
        """
        with self.lock:
            self.audit()
            node = self._node(key)
            blocks = copy.deepcopy(self.blocks)
            if kind == "delete":
                if len(blocks) < 3:
                    raise NetworkError("There are not enough blocks to run this attack.")
                removed = blocks.pop()
                message = f"Deleted block {removed.index} from the copy held by: {node.name}."
            else:
                target = next((b for b in reversed(blocks)
                               if any(tx.type == "OPEN_BID" for tx in b.transactions)), None)
                if target is None:
                    raise NetworkError("There is no opened bid to attack yet.")
                tx = next(tx for tx in target.transactions if tx.type == "OPEN_BID")
                old = tx.data["amount"]
                tx.data["amount"] = old // 2
                message = f"Changed the bid price in block {target.index} from {old:,.0f} to {old // 2:,.0f}"
                if kind == "remine":
                    for i in range(target.index, len(blocks)):
                        blocks[i].previous_hash = blocks[i - 1].hash
                        blocks[i].mine()
                    message += f" and re-mined {len(blocks) - target.index} block(s) to hide it"
                message += f", in the copy held by: {node.name}."
            node.blocks = blocks
            node.save()
            self.audit()
            return message

    def _node(self, key):
        for node in self.nodes:
            if node.key == key:
                return node
        raise NetworkError("No such node.")
