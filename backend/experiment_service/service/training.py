"""Subject-independent model training and evaluation."""

from __future__ import annotations

import time

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, ClassifierMixin, clone
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import GroupKFold, GroupShuffleSplit, LeaveOneGroupOut
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from experiment_service.service.errors import ExperimentError


class TorchMLPClassifier(BaseEstimator, ClassifierMixin):
    """Compact PyTorch classifier. Torch is imported only when this model is trained."""

    def __init__(self, hidden: int = 32, epochs: int = 40, lr: float = 0.01, seed: int = 0):
        self.hidden = hidden
        self.epochs = epochs
        self.lr = lr
        self.seed = seed

    def fit(self, X, y):
        try:
            import torch
            import torch.nn as nn
        except ImportError as exc:
            raise ExperimentError(
                "PyTorch is not installed. Use compact_nn, or install torch to train torch_mlp."
            ) from exc

        torch.manual_seed(int(self.seed))
        x_array = np.asarray(X, dtype=np.float32)
        y_array = np.asarray(y)
        classes = np.unique(y_array)
        class_to_index = {label: index for index, label in enumerate(classes)}
        y_index = np.array([class_to_index[label] for label in y_array], dtype=np.int64)
        model = nn.Sequential(
            nn.Linear(x_array.shape[1], int(self.hidden)),
            nn.ReLU(),
            nn.Linear(int(self.hidden), len(classes)),
        )
        optimizer = torch.optim.Adam(model.parameters(), lr=float(self.lr))
        loss_fn = nn.CrossEntropyLoss()
        xt = torch.from_numpy(x_array)
        yt = torch.from_numpy(y_index)
        model.train()
        for _ in range(int(self.epochs)):
            optimizer.zero_grad()
            loss = loss_fn(model(xt), yt)
            loss.backward()
            optimizer.step()
        self.classes_ = classes
        self.n_features_in_ = x_array.shape[1]
        self.state_dict_ = {key: value.detach().cpu().clone() for key, value in model.state_dict().items()}
        return self

    def _network(self):
        import torch.nn as nn

        model = nn.Sequential(
            nn.Linear(self.n_features_in_, int(self.hidden)),
            nn.ReLU(),
            nn.Linear(int(self.hidden), len(self.classes_)),
        )
        model.load_state_dict(self.state_dict_)
        model.eval()
        return model

    def predict_proba(self, X):
        import torch

        model = self._network()
        xt = torch.from_numpy(np.asarray(X, dtype=np.float32))
        with torch.no_grad():
            logits = model(xt)
            probs = torch.softmax(logits, dim=1).cpu().numpy()
        return probs

    def predict(self, X):
        probabilities = self.predict_proba(X)
        return self.classes_[np.argmax(probabilities, axis=1)]


def require_model_runtime(model_type: str) -> None:
    if model_type != "torch_mlp":
        return
    try:
        import torch  # noqa: F401
    except ImportError as exc:
        raise ExperimentError(
            "PyTorch is not installed. Use compact_nn, or install torch to train torch_mlp."
        ) from exc


def _bounded_int(value, default: int, low: int, high: int, field: str) -> int:
    if value is None:
        value = default
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ExperimentError(f"{field} must be an integer.") from exc
    if not low <= number <= high:
        raise ExperimentError(f"{field} must be between {low} and {high}.")
    return number


def build_estimator(model_type: str, hyperparameters: dict | None, seed: int, normalize: str) -> Pipeline:
    hyperparameters = hyperparameters or {}
    steps: list = [("imputer", SimpleImputer(strategy="median"))]
    if normalize == "zscore":
        steps.append(("scaler", StandardScaler()))
    elif normalize not in {"none", "zscore"}:
        raise ExperimentError(f"Unsupported normalization '{normalize}'.")

    if model_type == "logistic_regression":
        clf = LogisticRegression(
            C=float(hyperparameters.get("C", 1.0)),
            max_iter=_bounded_int(hyperparameters.get("max_iter"), 400, 1, 2000, "max_iter"),
            random_state=seed,
        )
    elif model_type == "random_forest":
        if "max_depth" in hyperparameters and hyperparameters.get("max_depth") is None:
            max_depth = None
        else:
            max_depth = _bounded_int(hyperparameters.get("max_depth"), 8, 1, 64, "max_depth")
        clf = RandomForestClassifier(
            n_estimators=_bounded_int(hyperparameters.get("n_estimators"), 80, 1, 500, "n_estimators"),
            max_depth=max_depth,
            random_state=seed,
            n_jobs=1,
        )
    elif model_type == "compact_nn":
        hidden = hyperparameters.get("hidden_layer_sizes", [32])
        if isinstance(hidden, int):
            hidden = (hidden,)
        elif isinstance(hidden, list):
            hidden = tuple(int(item) for item in hidden)
        else:
            raise ExperimentError("hidden_layer_sizes must be an integer or a list of integers.")
        if not hidden or any(int(item) < 1 or int(item) > 256 for item in hidden):
            raise ExperimentError("Each hidden layer must be between 1 and 256.")
        clf = MLPClassifier(
            hidden_layer_sizes=hidden,
            max_iter=_bounded_int(hyperparameters.get("max_iter"), 160, 1, 2000, "max_iter"),
            solver="lbfgs",
            random_state=seed,
        )
    elif model_type == "torch_mlp":
        clf = TorchMLPClassifier(
            hidden=_bounded_int(hyperparameters.get("hidden"), 32, 1, 256, "hidden"),
            epochs=_bounded_int(hyperparameters.get("epochs"), 40, 1, 200, "epochs"),
            lr=float(hyperparameters.get("lr", 0.01)),
            seed=seed,
        )
    else:
        raise ExperimentError(f"Unknown model type '{model_type}'.")
    steps.append(("clf", clf))
    return Pipeline(steps)


def _splitter(strategy: str, n_splits: int, n_groups: int, seed: int):
    if n_groups < 2:
        raise ExperimentError("Subject-independent splits require at least two participants.")
    if strategy == "group_kfold":
        folds = max(2, min(int(n_splits), n_groups))
        return GroupKFold(n_splits=folds), folds
    if strategy == "group_shuffle_split":
        return GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=seed), 1
    if strategy == "leave_one_subject_out":
        return LeaveOneGroupOut(), n_groups
    raise ExperimentError(f"Unknown split strategy '{strategy}'.")


def _safe_metric(fn, fallback=None):
    try:
        value = fn()
        if value is None or (isinstance(value, float) and not np.isfinite(value)):
            return fallback
        return float(value)
    except Exception:
        return fallback


def _plain_label(label):
    if isinstance(label, (int, np.integer)):
        return int(label)
    if isinstance(label, (float, np.floating)) and float(label).is_integer():
        return int(label)
    return str(label)


def _aligned_probabilities(y_proba, labels, proba_labels):
    """Place each probability column under the dataset's class order."""
    frame = np.asarray(y_proba, dtype=float)
    if frame.ndim != 2 or frame.shape[0] == 0 or frame.shape[1] == 0:
        raise ValueError("Probabilities must be a matrix.")
    known = [_plain_label(label) for label in labels]
    if proba_labels is None:
        if frame.shape[1] != len(known):
            raise ValueError("Probability columns do not match the class labels.")
        return frame
    order = [_plain_label(label) for label in list(proba_labels)]
    if len(order) != frame.shape[1]:
        raise ValueError("Probability columns do not match the model classes.")
    if order == known:
        return frame
    aligned = np.zeros((frame.shape[0], len(known)), dtype=float)
    index = {label: position for position, label in enumerate(known)}
    for column, label in enumerate(order):
        position = index.get(label)
        if position is not None:
            aligned[:, position] = frame[:, column]
    return aligned


def _weighted_average_precision(y_true, probabilities, labels) -> float:
    """One-vs-rest average precision, weighted by how many windows belong to each class."""
    truth = np.array([_plain_label(value) for value in np.asarray(y_true)])
    scores = []
    weights = []
    for position, label in enumerate(labels):
        binary = (truth == label).astype(int)
        positives = int(binary.sum())
        if positives == 0 or positives == len(binary):
            continue
        scores.append(float(average_precision_score(binary, probabilities[:, position])))
        weights.append(positives)
    if not scores:
        raise ValueError("Average precision needs a class with both outcomes.")
    return float(np.average(scores, weights=weights))


def _multiclass_brier(y_true, probabilities, labels) -> float:
    """Mean squared error of the class probabilities, kept on the same 0–1 scale as the two-class score."""
    truth = np.array([_plain_label(value) for value in np.asarray(y_true)])
    one_hot = np.zeros_like(probabilities, dtype=float)
    index = {label: position for position, label in enumerate(labels)}
    for row, label in enumerate(truth):
        position = index.get(label)
        if position is None:
            raise ValueError("Label is missing from the probability columns.")
        one_hot[row, position] = 1.0
    squared = np.sum((probabilities - one_hot) ** 2, axis=1) / probabilities.shape[1]
    return float(np.mean(squared))


def score_predictions(y_true, y_pred, y_proba, labels, proba_labels=None) -> dict:
    y_true = np.asarray(y_true)
    y_pred = np.asarray(y_pred)
    known = [_plain_label(label) for label in labels]
    metrics = {
        "precision_macro": float(precision_score(y_true, y_pred, labels=known, average="macro", zero_division=0)),
        "recall_macro": float(recall_score(y_true, y_pred, labels=known, average="macro", zero_division=0)),
        "f1_macro": float(f1_score(y_true, y_pred, labels=known, average="macro", zero_division=0)),
        "balanced_accuracy": None,
        "roc_auc": None,
        "average_precision": None,
        "brier": None,
    }
    if y_proba is not None and len(np.unique(y_true)) == 2 and y_proba.shape[1] >= 2:
        positive = y_proba[:, 1]
        metrics["roc_auc"] = _safe_metric(lambda: roc_auc_score(y_true, positive))
        metrics["average_precision"] = _safe_metric(lambda: average_precision_score(y_true, positive))
        metrics["brier"] = _safe_metric(lambda: brier_score_loss(y_true, positive))
    elif y_proba is not None and len(np.unique(y_true)) > 2:
        try:
            aligned = _aligned_probabilities(y_proba, known, proba_labels)
        except (TypeError, ValueError):
            aligned = None
        probability_frame = aligned if aligned is not None else y_proba
        metrics["roc_auc"] = _safe_metric(
            lambda: roc_auc_score(y_true, probability_frame, multi_class="ovr", average="weighted", labels=known)
        )
        if aligned is not None:
            metrics["average_precision"] = _safe_metric(lambda: _weighted_average_precision(y_true, aligned, known))
            metrics["brier"] = _safe_metric(lambda: _multiclass_brier(y_true, aligned, known))
    matrix = confusion_matrix(y_true, y_pred, labels=known)
    recalls = []
    for index, row in enumerate(matrix):
        total = int(np.sum(row))
        if total:
            recalls.append(float(row[index]) / total)
    if recalls:
        metrics["balanced_accuracy"] = float(np.mean(recalls))
    metrics["confusion_matrix"] = [[int(value) for value in row] for row in matrix.tolist()]
    metrics["labels"] = known
    return metrics


def _mean_metrics(rows: list[dict]) -> dict:
    keys = [
        "precision_macro",
        "recall_macro",
        "f1_macro",
        "balanced_accuracy",
        "roc_auc",
        "average_precision",
        "brier",
    ]
    summary = {}
    for key in keys:
        values = [row[key] for row in rows if row.get(key) is not None]
        summary[key] = float(np.mean(values)) if values else None
    return summary


def _prepare_frame(frame: pd.DataFrame, group_by: str) -> pd.DataFrame:
    if "label" not in frame.columns:
        raise ExperimentError("Feature table must include a label column.")
    if group_by not in frame.columns:
        raise ExperimentError(f"Feature table has no '{group_by}' column for subject-independent splits.")
    work = frame.copy()
    work["label"] = pd.to_numeric(work["label"], errors="coerce")
    work = work.dropna(subset=["label"])
    groups = work[group_by].astype(str).str.strip()
    work = work.loc[groups.ne("") & groups.ne("nan")].copy()
    if work.empty:
        raise ExperimentError("No labelled windows are available for training.")
    labels = work["label"].to_numpy()
    if np.all(np.equal(labels, np.round(labels))):
        work["label"] = work["label"].round().astype(int)
    if work[group_by].astype(str).nunique() < 2:
        raise ExperimentError("Subject-independent splits require at least two participants.")
    if work["label"].nunique() < 2:
        raise ExperimentError("Training labels contain a single class.")
    return work


def cross_validate(frame: pd.DataFrame, feature_names: list[str], config: dict) -> dict:
    """Score one model with every subject kept wholly in train or wholly in test."""
    if not feature_names:
        raise ExperimentError("Feature table has no feature columns.")
    group_by = config.get("group_by") or "participant"
    work = _prepare_frame(frame, group_by)
    missing = [name for name in feature_names if name not in work.columns]
    if missing:
        raise ExperimentError(f"Feature table is missing columns: {', '.join(missing[:8])}.")
    groups = work[group_by].astype(str).to_numpy()
    unique_groups = np.unique(groups)
    y = work["label"].to_numpy()
    x = work[feature_names].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
    normalize = config.get("normalization", "zscore")
    estimator = build_estimator(config["model_type"], config.get("hyperparameters"), int(config["seed"]), normalize)
    splitter, folds = _splitter(config["split_strategy"], int(config.get("n_splits", 4)), len(unique_groups), int(config["seed"]))
    labels = sorted(np.unique(y).tolist(), key=_plain_label)
    fold_rows = []
    combined = None
    started = time.perf_counter()
    for split_index, (train_idx, test_idx) in enumerate(splitter.split(x, y, groups)):
        train_groups = set(groups[train_idx].tolist())
        test_groups = set(groups[test_idx].tolist())
        if train_groups & test_groups:
            raise ExperimentError("Split leaked a subject across train and test.")
        if len(np.unique(y[train_idx])) < 2 or len(test_idx) == 0:
            continue
        model = clone(estimator)
        model.fit(x[train_idx], y[train_idx])
        pred = model.predict(x[test_idx])
        proba = model.predict_proba(x[test_idx]) if hasattr(model, "predict_proba") else None
        proba_labels = getattr(model, "classes_", None)
        scored = score_predictions(y[test_idx], pred, proba, labels, proba_labels)
        scored["split_index"] = split_index
        scored["train_groups"] = sorted(str(group) for group in train_groups)
        scored["test_groups"] = sorted(str(group) for group in test_groups)
        fold_rows.append(scored)
        matrix = np.array(scored["confusion_matrix"])
        combined = matrix if combined is None else combined + matrix
    if not fold_rows:
        raise ExperimentError("No evaluation fold contained both classes in training. Add more participants.")
    final = clone(estimator)
    final.fit(x, y)
    elapsed = time.perf_counter() - started
    train_pred = final.predict(x)
    train_proba = final.predict_proba(x) if hasattr(final, "predict_proba") else None
    resubstitution = score_predictions(y, train_pred, train_proba, labels, getattr(final, "classes_", None))
    summary = _mean_metrics(fold_rows)
    summary["fit_seconds"] = float(elapsed)
    summary["n_rows"] = int(len(work))
    summary["n_participants"] = int(len(unique_groups))
    summary["n_splits_completed"] = len(fold_rows)
    summary["n_splits_requested"] = int(folds)
    return {
        "metrics": summary,
        "folds": fold_rows,
        "confusion_matrix": [[int(value) for value in row] for row in combined.tolist()] if combined is not None else [],
        "labels": [_plain_label(label) for label in labels],
        "resubstitution": {key: value for key, value in resubstitution.items() if key != "confusion_matrix"},
        "estimator": final,
        "feature_names": list(feature_names),
    }


def validate_training_frame(frame: pd.DataFrame, group_by: str) -> pd.DataFrame:
    """Raise when the table cannot support a subject-independent split."""
    return _prepare_frame(frame, group_by)
