"""Priority model swap: final_model.joblib should classify known samples."""
from app.services.ml_service import get_ml_service


HIGH_TEXT = "بجلی کا تار ٹوٹ گیا ہے چنگاری نکل رہی ہے"
MEDIUM_TEXT = "پانی کا نل ٹپک رہا ہے مرمت چاہیے"
LOW_TEXT = "نل کا ہینڈل ڈھیلا ہے ٹھیک کر دیں"


def test_priority_model_classifies_known_samples():
    svc = get_ml_service()
    svc.load()
    result = svc.classify(HIGH_TEXT)
    assert result["priority"] == "High"
    assert result["priority_model"] == "svm-priority-v1"
    assert "svm-priority-v1" in svc.model_version
    assert svc.classify(MEDIUM_TEXT)["priority"] == "Medium"
    assert svc.classify(LOW_TEXT)["priority"] == "Low"
