"""Loads the Phase-1 trained bundle and exposes a single classify() entry point.

The bundle (`model_bundle.pkl`) contains:
    vectorizer         -> TF-IDF vectorizer
    sub_issue_classes  -> ordered list of 22 sub-issue labels
    clf_sub            -> Logistic Regression sub-issue classifier
    clf_pri            -> two-stage priority classifier (text + one-hot sub-issue)
    category_map       -> {sub_issue: {category, department}}

Priority can be served by `final_model.joblib` (char TF-IDF + LinearSVC, text-only)
when PRIORITY_MODEL=svm, while sub-issue/category/confidence still come from the bundle.
The model is loaded once and cached (thread-safe).
"""
from __future__ import annotations

import importlib.util
import logging
import pickle
import threading
import warnings
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np
import scipy.sparse as sp

from app.core.config import settings

logger = logging.getLogger("fyp.ml")


class MLServiceError(RuntimeError):
    """Raised when the model bundle is unavailable or inconsistent."""


class MLService:
    def __init__(
        self,
        bundle_path: Path,
        preprocess_path: Path,
        model_version: str,
        priority_model_path: Path | None = None,
        priority_model_mode: str = "svm",
    ):
        self._bundle_path = bundle_path
        self._preprocess_path = preprocess_path
        self._model_version = model_version
        self._priority_model_path = priority_model_path
        self._priority_model_mode = (priority_model_mode or "svm").lower()
        self._lock = threading.Lock()
        self._bundle: dict | None = None
        self._priority_model = None
        self._priority_model_version: str | None = None
        self._preprocess = None
        self._sub_index: dict[str, int] | None = None

    # --- loading -------------------------------------------------------------

    @property
    def is_loaded(self) -> bool:
        return self._bundle is not None

    def load(self) -> None:
        with self._lock:
            if self._bundle is not None:
                return

            if not self._bundle_path.exists():
                raise MLServiceError(
                    f"Model bundle not found at {self._bundle_path}. "
                    "Place model_bundle.pkl in the Model Training/ folder."
                )
            if not self._preprocess_path.exists():
                raise MLServiceError(
                    f"preprocess.py not found at {self._preprocess_path}."
                )

            # Load preprocess module by file path (keeps it decoupled from the app package)
            spec = importlib.util.spec_from_file_location("fyp_preprocess", self._preprocess_path)
            if spec is None or spec.loader is None:
                raise MLServiceError("Could not load preprocess.py")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            preprocess_fn = getattr(module, "preprocess_text", None) or getattr(module, "preprocess", None)
            if preprocess_fn is None:
                raise MLServiceError(
                    "preprocess.py must define preprocess_text(text) or preprocess(text)"
                )

            with self._bundle_path.open("rb") as fh:
                bundle = pickle.load(fh)

            required = {"vectorizer", "sub_issue_classes", "clf_sub", "clf_pri", "category_map"}
            missing = required - set(bundle.keys())
            if missing:
                raise MLServiceError(f"Model bundle missing keys: {sorted(missing)}")

            self._preprocess = preprocess_fn
            self._bundle = bundle
            self._sub_index = {label: i for i, label in enumerate(bundle["sub_issue_classes"])}
            self._load_priority_model()

    def _load_priority_model(self) -> None:
        if self._priority_model_mode != "svm":
            logger.info("Priority model mode is %s; using bundle priority classifier", self._priority_model_mode)
            return
        if self._priority_model_path is None or not self._priority_model_path.exists():
            logger.warning(
                "Priority model not found at %s; falling back to bundle priority classifier",
                self._priority_model_path,
            )
            return
        try:
            # The artifact is exported with scikit-learn 1.6.1 and loaded by the
            # pinned 1.8.0 runtime. Predictions are verified; silence the
            # expected cross-version pickle warning at startup.
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", message="Trying to unpickle estimator")
                model = joblib.load(self._priority_model_path)
        except Exception:  # noqa: BLE001
            logger.exception(
                "Failed to load priority model from %s; falling back to bundle priority classifier",
                self._priority_model_path,
            )
            return

        # Accept either a raw estimator/pipeline or a dict wrapper.
        if isinstance(model, dict):
            estimator = model.get("model") or model.get("pipeline") or model.get("clf")
            version = model.get("version") or model.get("model_version")
        else:
            estimator = model
            version = None
        if estimator is None or not hasattr(estimator, "predict"):
            logger.warning("Priority model at %s has no predict(); falling back to bundle", self._priority_model_path)
            return
        self._priority_model = estimator
        self._priority_model_version = str(version) if version else "svm-priority-v1"

    # --- inference -----------------------------------------------------------

    def classify(self, text: str) -> dict:
        self.load()
        assert self._bundle is not None
        assert self._preprocess is not None
        assert self._sub_index is not None

        cleaned = self._preprocess(text)
        if not cleaned:
            raise MLServiceError("Complaint text is empty after preprocessing")

        X_text = self._bundle["vectorizer"].transform([cleaned])

        # 1) sub-issue (multiclass)
        sub_issue = self._bundle["clf_sub"].predict(X_text)[0]
        category_info = self._bundle["category_map"].get(
            sub_issue, {"category": "Other", "department": "General"}
        )

        # 2) confidence: sub-issue model probability (kept from bundle for explainability)
        confidence = None
        if hasattr(self._bundle["clf_sub"], "predict_proba"):
            confidence = float(np.max(self._bundle["clf_sub"].predict_proba(X_text)))

        # 3) priority: SVM text-only model by default, bundle fallback
        priority, priority_source = self._predict_priority(text, X_text, sub_issue)

        return {
            "category": category_info["category"],
            "sub_issue": sub_issue,
            "priority": priority,
            "department": category_info["department"],
            "confidence": confidence,
            "model_version": self.model_version,
            "priority_model": priority_source,
        }

    def _predict_priority(self, raw_text: str, X_text, sub_issue: str) -> tuple[str, str]:
        if self._priority_model is not None:
            pred = self._priority_model.predict([raw_text])[0]
            return str(pred), self._priority_model_version or "svm-priority-v1"

        # Legacy bundle two-stage priority (text + one-hot sub-issue)
        row = [0.0] * len(self._sub_index)
        row[self._sub_index[sub_issue]] = 1.0
        X_sub = sp.csr_matrix([row])
        X_combined = sp.hstack([X_text, X_sub])
        pred = self._bundle["clf_pri"].predict(X_combined)[0]
        return str(pred), "bundle-clf-pri"

    @property
    def model_version(self) -> str:
        if self._priority_model is not None:
            return f"{self._model_version}+{self._priority_model_version}"
        return self._model_version

    def analysis_meta(self) -> dict:
        self.load()
        return {
            "model_version": self.model_version,
            "priority_model_mode": self._priority_model_mode,
            "priority_model_active": self._priority_model is not None,
        }


@lru_cache
def get_ml_service() -> MLService:
    return MLService(
        bundle_path=settings.model_bundle_path,
        preprocess_path=settings.model_preprocess_path,
        model_version=settings.model_version,
        priority_model_path=settings.priority_model_path,
        priority_model_mode=settings.priority_model,
    )
