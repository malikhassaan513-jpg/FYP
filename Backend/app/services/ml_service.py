"""Loads the Phase-1 trained bundle and exposes a single classify() entry point.

The bundle (`model_bundle.pkl`) contains:
    vectorizer         -> TF-IDF vectorizer
    sub_issue_classes  -> ordered list of 22 sub-issue labels
    clf_sub            -> Logistic Regression sub-issue classifier
    clf_pri            -> two-stage priority classifier (text + one-hot sub-issue)
    category_map       -> {sub_issue: {category, department}}

The model is loaded once and cached (thread-safe).
"""
from __future__ import annotations

import importlib.util
import pickle
import threading
from functools import lru_cache
from pathlib import Path

import numpy as np
import scipy.sparse as sp

from app.core.config import settings


class MLServiceError(RuntimeError):
    """Raised when the model bundle is unavailable or inconsistent."""


class MLService:
    def __init__(self, bundle_path: Path, preprocess_path: Path, model_version: str):
        self._bundle_path = bundle_path
        self._preprocess_path = preprocess_path
        self._model_version = model_version
        self._lock = threading.Lock()
        self._bundle: dict | None = None
        self._preprocess = None
        self._sub_index: dict[str, int] = {}

    # -- loading --------------------------------------------------------------

    def load(self) -> None:
        with self._lock:
            if self._bundle is not None:
                return
            if not self._bundle_path.exists():
                raise MLServiceError(f"Model bundle not found: {self._bundle_path}")
            if not self._preprocess_path.exists():
                raise MLServiceError(f"Preprocess module not found: {self._preprocess_path}")

            preprocess = self._load_module("fyp_urdu_preprocess", self._preprocess_path)
            with open(self._bundle_path, "rb") as fh:
                bundle = pickle.load(fh)

            required = {"vectorizer", "sub_issue_classes", "clf_sub", "clf_pri", "category_map"}
            missing = required - set(bundle)
            if missing:
                raise MLServiceError(f"Model bundle missing keys: {sorted(missing)}")

            self._bundle = bundle
            self._preprocess = preprocess
            self._sub_index = {label: i for i, label in enumerate(bundle["sub_issue_classes"])}

    @staticmethod
    def _load_module(name: str, path: Path):
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            raise MLServiceError(f"Cannot load module from {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    @property
    def is_loaded(self) -> bool:
        return self._bundle is not None

    @property
    def sub_issue_labels(self) -> list[str]:
        if self._bundle is None:
            raise MLServiceError("Model not loaded")
        return list(self._bundle["sub_issue_classes"])

    # -- inference ------------------------------------------------------------

    def _one_hot(self, sub_issue: str) -> sp.csr_matrix:
        row = sp.lil_matrix((1, len(self._sub_index)), dtype=np.float64)
        row[0, self._sub_index[sub_issue]] = 1
        return row.tocsr()

    def classify(self, text: str) -> dict:
        """Urdu text -> {category, sub_issue, priority, department, confidence}."""
        if self._bundle is None:
            self.load()
        assert self._bundle is not None  # narrowed by load()

        clean = self._preprocess.preprocess(text)
        x_sub = self._bundle["vectorizer"].transform([clean])
        sub_issue = str(self._bundle["clf_sub"].predict(x_sub)[0])
        confidence = float(np.max(self._bundle["clf_sub"].predict_proba(x_sub)[0]))

        x_pri = sp.hstack([x_sub, self._one_hot(sub_issue)]).tocsr()
        priority = str(self._bundle["clf_pri"].predict(x_pri)[0])

        meta = self._bundle["category_map"][sub_issue]
        return {
            "category": meta["category"],
            "sub_issue": sub_issue,
            "priority": priority,
            "department": meta["department"],
            "confidence": round(confidence, 4),
        }

    def analysis_meta(self) -> dict:
        return {"model_version": self._model_version}


@lru_cache
def get_ml_service() -> MLService:
    return MLService(
        bundle_path=settings.model_bundle_path,
        preprocess_path=settings.model_preprocess_path,
        model_version=settings.model_version,
    )
