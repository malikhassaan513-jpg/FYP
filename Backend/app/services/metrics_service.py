"""Read the *saved* model evaluation artefacts — never hardcode ML metrics.

Sources:
    Model Training/sub_issue_model_comparison.csv   (sub-issue model comparison)
    Model Training/training_report.md               (two-stage priority results)
"""
import csv
import re
from functools import lru_cache
from pathlib import Path

from app.core.config import MODEL_DIR

_COMPARISON_CSV: Path = MODEL_DIR / "sub_issue_model_comparison.csv"
_REPORT_MD: Path = MODEL_DIR / "training_report.md"

_TEXT_ONLY = re.compile(r"\|\s*Text only\s*\|\s*([\d.]+)%\s*\|\s*([\d.]+)\s*\|")
_TWO_STAGE = re.compile(
    r"\|\s*\*\*Text \+ predicted sub-issue \(two-stage\)\*\*\s*\|\s*\*\*([\d.]+)%\*\*\s*\|\s*\*\*([\d.]+)\*\*\s*\|"
)


def _load_sub_issue() -> dict:
    if not _COMPARISON_CSV.exists():
        return {"selected_model": None, "models": [], "error": f"missing {_COMPARISON_CSV.name}"}

    models: list[dict] = []
    with open(_COMPARISON_CSV, encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            models.append(
                {
                    "model": row["model"],
                    "accuracy": float(row["accuracy"]),
                    "macro_f1": float(row["macro_f1"]),
                    "weighted_f1": float(row["weighted_f1"]),
                    "train_seconds": float(row["train_sec"]),
                }
            )

    selected = next((m for m in models if m["model"] == "Logistic Regression"), None)
    return {"selected_model": "Logistic Regression", "models": models, "selected": selected}


def _load_priority() -> dict:
    if not _REPORT_MD.exists():
        return {"error": f"missing {_REPORT_MD.name}"}
    text = _REPORT_MD.read_text(encoding="utf-8")

    def _match(pattern: re.Pattern[str]) -> dict | None:
        found = pattern.search(text)
        if not found:
            return None
        return {"accuracy": float(found.group(1)) / 100.0, "macro_f1": float(found.group(2))}

    return {"text_only": _match(_TEXT_ONLY), "two_stage": _match(_TWO_STAGE)}


@lru_cache(maxsize=1)
def ml_metrics() -> dict:
    return {
        "source": {
            "sub_issue": _COMPARISON_CSV.name,
            "priority": _REPORT_MD.name,
        },
        "sub_issue": _load_sub_issue(),
        "priority": _load_priority(),
        "note": (
            "Metrics are read from the saved evaluation artefacts produced during Phase 1 "
            "training — not hardcoded and not re-estimated at request time."
        ),
    }
