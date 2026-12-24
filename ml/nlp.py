"""Text matching with TF-IDF and cosine similarity, written from scratch.

Used for two jobs:
  1. Does a proposal actually answer each requirement of the tender?
  2. Are two proposals so similar that one was copied from the other?

How it works:
  - Each word is cut into 4-letter pieces, so "constructed" and "construction" still share
    pieces ("cons", "onst", "nstr", ...).
  - TF (term frequency): how often a piece appears in this text.
  - IDF (inverse document frequency): rare pieces count more than common ones.
  - Each text becomes a list of TF x IDF numbers (a vector). The cosine of the angle between
    two vectors is 1 when the texts use the same pieces and 0 when they share nothing.
"""
import math
import re
from collections import Counter

from .nlp_pairs import TUNING_PAIRS

STOP_WORDS = set(
    "a all also an and any are as at be been before by can each every for from has have in into is it its "
    "of on or our per shall should so such that the their them then there this to use used using was we "
    "were which will with within you your must provide provided".split())

# Chosen by best_threshold(TUNING_PAIRS): the middle of the range with the best accuracy.
MATCH_THRESHOLD = 0.21
# At this similarity a requirement counts as fully answered.
FULL_MATCH = 0.45
# Two honest proposals for one tender share vocabulary. Above this level it looks like copying.
COPY_THRESHOLD = 0.80


def split_sentences(text):
    return [s.strip() for s in re.split(r"[.!?;\n]+", text) if len(s.strip()) > 3]


def pieces(text):
    found = []
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        if word in STOP_WORDS:
            continue
        if len(word) <= 4:
            found.append(word)
        else:
            found.extend(word[i:i + 4] for i in range(len(word) - 3))
    return found


class TfIdf:
    def __init__(self, documents):
        self.count = len(documents)
        self.document_frequency = Counter(p for doc in documents for p in set(pieces(doc)))

    def vector(self, text):
        frequency = Counter(pieces(text))
        weights = {p: n * (math.log((1 + self.count) / (1 + self.document_frequency[p])) + 1)
                   for p, n in frequency.items()}
        length = math.sqrt(sum(w * w for w in weights.values()))
        return {p: w / length for p, w in weights.items()} if length else {}

    def similarity(self, text_a, text_b):
        a, b = self.vector(text_a), self.vector(text_b)
        return sum(weight * b.get(piece, 0.0) for piece, weight in a.items())


# Everyday tender sentences, so that IDF makes sense even when a tender has only one or two bids.
REFERENCE_TEXTS = [text for requirement, sentence, _ in TUNING_PAIRS for text in (requirement, sentence)]


def match_requirements(requirements, proposal, tfidf=None):
    """Find the best sentence in the proposal for each requirement.

    Returns (score from 0 to 100, details for each requirement).
    """
    sentences = split_sentences(proposal)
    tfidf = tfidf or TfIdf(REFERENCE_TEXTS + requirements + sentences)
    details = []
    for requirement in requirements:
        best, best_sentence = 0.0, ""
        for sentence in sentences:
            similarity = tfidf.similarity(requirement, sentence)
            if similarity > best:
                best, best_sentence = similarity, sentence
        matched = best >= MATCH_THRESHOLD
        details.append({"requirement": requirement, "similarity": round(best, 3), "matched": matched,
                        "sentence": best_sentence if matched else ""})
    if not details:
        return 0.0, []
    score = sum(min(d["similarity"] / FULL_MATCH, 1.0) if d["matched"] else 0.0 for d in details)
    return round(100 * score / len(details), 1), details


def copied_proposals(proposals):
    """Compare every two proposals. `proposals` is {bid_id: text}. Returns [(id, id, similarity)]."""
    tfidf = TfIdf(REFERENCE_TEXTS + list(proposals.values()))
    ids = sorted(proposals)
    result = []
    for i, first in enumerate(ids):
        for second in ids[i + 1:]:
            similarity = tfidf.similarity(proposals[first], proposals[second])
            if similarity >= COPY_THRESHOLD:
                result.append((first, second, round(similarity, 3)))
    return result


def pair_scores(pairs):
    """Similarity of each labelled pair, used for tuning and testing."""
    tfidf = TfIdf(REFERENCE_TEXTS)
    return [tfidf.similarity(requirement, sentence) for requirement, sentence, _ in pairs]


def best_threshold(pairs):
    """Try thresholds from 0.02 to 0.60. Return the middle of the range that gives the best accuracy."""
    scores = pair_scores(pairs)
    accuracy = {t / 100: sum((s >= t / 100) == label for s, (_, _, label) in zip(scores, pairs))
                for t in range(2, 61)}
    best = max(accuracy.values())
    winners = [t for t, correct in accuracy.items() if correct == best]
    return round(winners[len(winners) // 2], 2)
