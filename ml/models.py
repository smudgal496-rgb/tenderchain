"""Two machine learning models written from scratch with NumPy, plus the scores used to judge them.

LogisticRegression  a weighted sum of the features, squeezed into a probability
RandomForest        many small decision trees that vote

Models are saved as readable JSON, so you can open the file and see what was learned.
"""
import numpy as np


def sigmoid(z):
    return 1 / (1 + np.exp(-np.clip(z, -35, 35)))


class LogisticRegression:
    """probability = sigmoid(w1*x1 + w2*x2 + ... + bias), trained with gradient descent."""

    def __init__(self, learning_rate=0.3, steps=1500, penalty=0.01):
        self.learning_rate, self.steps, self.penalty = learning_rate, steps, penalty

    def fit(self, X, y):
        X, y = np.asarray(X, float), np.asarray(y, float)
        self.mean, self.spread = X.mean(axis=0), X.std(axis=0)
        self.spread[self.spread == 0] = 1
        X = (X - self.mean) / self.spread
        self.weights, self.bias = np.zeros(X.shape[1]), 0.0
        for _ in range(self.steps):
            error = sigmoid(X @ self.weights + self.bias) - y
            # The penalty keeps weights small, which reduces overfitting.
            self.weights -= self.learning_rate * (X.T @ error / len(y) + self.penalty * self.weights)
            self.bias -= self.learning_rate * error.mean()
        return self

    def predict(self, X):
        X = (np.asarray(X, float) - self.mean) / self.spread
        return sigmoid(X @ self.weights + self.bias)

    def to_dict(self):
        return {"kind": "logistic", "mean": self.mean.tolist(), "spread": self.spread.tolist(),
                "weights": self.weights.tolist(), "bias": float(self.bias)}

    @classmethod
    def from_dict(cls, data):
        model = cls()
        model.mean, model.spread = np.array(data["mean"]), np.array(data["spread"])
        model.weights, model.bias = np.array(data["weights"]), data["bias"]
        return model


class RandomForest:
    """Each tree sees a random sample of rows, and random features at every split. Their average is the answer."""

    def __init__(self, trees=40, max_depth=7, min_leaf=8, seed=0):
        self.tree_count, self.max_depth, self.min_leaf, self.seed = trees, max_depth, min_leaf, seed

    def fit(self, X, y):
        X, y = np.asarray(X, float), np.asarray(y, float)
        self.rng = np.random.default_rng(self.seed)
        self.features_per_split = max(1, round(np.sqrt(X.shape[1])))
        self.trees = []
        for _ in range(self.tree_count):
            sample = self.rng.integers(len(y), size=len(y))
            self.trees.append(self._grow(X[sample], y[sample], depth=0))
        return self

    def _grow(self, X, y, depth):
        leaf = {"value": round(float(y.mean()), 4)}
        if depth == self.max_depth or len(y) < 2 * self.min_leaf or y.min() == y.max():
            return leaf
        best = None
        for feature in self.rng.choice(X.shape[1], self.features_per_split, replace=False):
            column = X[:, feature]
            for threshold in np.unique(np.quantile(column, np.linspace(0.03, 0.97, 20))):
                left = column <= threshold
                n_left = left.sum()
                n_right = len(y) - n_left
                if min(n_left, n_right) < self.min_leaf:
                    continue
                p_left, p_right = y[left].mean(), y[~left].mean()
                # Gini impurity: 0 when a side holds only one class. We want the lowest total.
                impurity = n_left * p_left * (1 - p_left) + n_right * p_right * (1 - p_right)
                if best is None or impurity < best[0]:
                    best = (impurity, int(feature), float(threshold))
        if best is None:
            return leaf
        _, feature, threshold = best
        left = X[:, feature] <= threshold
        return {"feature": feature, "threshold": threshold,
                "left": self._grow(X[left], y[left], depth + 1),
                "right": self._grow(X[~left], y[~left], depth + 1)}

    def _tree_predict(self, tree, X):
        if "value" in tree:
            return np.full(len(X), tree["value"])
        left = X[:, tree["feature"]] <= tree["threshold"]
        result = np.empty(len(X))
        result[left] = self._tree_predict(tree["left"], X[left])
        result[~left] = self._tree_predict(tree["right"], X[~left])
        return result

    def predict(self, X):
        X = np.asarray(X, float)
        return np.mean([self._tree_predict(tree, X) for tree in self.trees], axis=0)

    def to_dict(self):
        return {"kind": "forest", "trees": self.trees}

    @classmethod
    def from_dict(cls, data):
        model = cls()
        model.trees = data["trees"]
        return model


def load_model(data):
    return {"logistic": LogisticRegression, "forest": RandomForest}[data["kind"]].from_dict(data)


# ---------- scores ----------

def roc_auc(y, scores):
    """Chance that a random positive case gets a higher score than a random negative one. 0.5 is guessing."""
    y, scores = np.asarray(y, bool), np.asarray(scores, float)
    _, position, counts = np.unique(scores, return_inverse=True, return_counts=True)
    ranks = (np.cumsum(counts) - (counts - 1) / 2)[position]
    positives, negatives = y.sum(), (~y).sum()
    return float((ranks[y].sum() - positives * (positives + 1) / 2) / (positives * negatives))


def precision_recall_f1(y, flagged):
    """Precision: how many flags were right. Recall: how many real cases were found. F1: the balance."""
    y, flagged = np.asarray(y, bool), np.asarray(flagged, bool)
    hits = (y & flagged).sum()
    precision = hits / flagged.sum() if flagged.sum() else 0.0
    recall = hits / y.sum() if y.sum() else 0.0
    f1 = 2 * precision * recall / (precision + recall) if hits else 0.0
    return float(precision), float(recall), float(f1)


def best_f1_threshold(y, scores):
    options = np.linspace(0.05, 0.95, 91)
    return round(float(max(options, key=lambda t: precision_recall_f1(y, scores >= t)[2])), 2)
