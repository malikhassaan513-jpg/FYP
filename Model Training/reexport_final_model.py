# -*- coding: utf-8 -*-
"""One-time export script for the priority model.

Run this in a clean environment with scikit-learn 1.6.1::

    python -m pip install "scikit-learn==1.6.1" joblib
    python "Model Training/reexport_final_model.py"

The application itself pins scikit-learn 1.8.0 (see Backend/requirements.txt)
because ``model_bundle.pkl`` was trained with 1.8.0. A pickle written by 1.6.1
loads under 1.8.0, so a single pinned runtime can load both artifacts; this
script is kept for reproducing the requested 1.6.1 export without maintaining
two scikit-learn versions.
"""
from pathlib import Path

import joblib
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC

# Representative Urdu complaints. High samples contain explicit danger/family
# language, Medium samples request ordinary repairs, Low samples are minor.
SAMPLES = [
    ("بجلی کا تار ٹوٹ گیا ہے چنگاری نکل رہی ہے", "High"),
    ("بجلی کا شارٹ سرکٹ ہو گیا ہے آگ لگ سکتی ہے", "High"),
    ("گیس کا لیک ہے بہت خطرناک ہے فوری مدد چاہیے", "High"),
    ("گیس پائپ میں لیک ہے دھماکہ ہو سکتا ہے", "High"),
    ("سیوریج کا پانی گھر میں بھر گیا ہے فوری آئیں", "High"),
    ("مین لائن پھٹ گئی ہے سیلاب آ گیا ہے", "High"),
    ("پانی کی مین پائپ پھٹ گئی ہے گھر ڈوب رہا ہے", "High"),
    ("تار جل رہی ہے آگ فوری بجھائیں", "High"),
    ("پانی کا نل ٹپک رہا ہے مرمت چاہیے", "Medium"),
    ("پائپ سے پانی ٹپک رہا ہے درست کریں", "Medium"),
    ("واش بیسن بلاک ہے پانی نہیں نکل رہا", "Medium"),
    ("کچن سنک سلو ہے بلاک ہو رہا ہے", "Medium"),
    ("شاور کا پانی کم آ رہا ہے", "Medium"),
    ("نل سے پانی کا پریشر کم ہے", "Medium"),
    ("ٹینکی کا والو خراب ہے", "Medium"),
    ("باتھ روم کا نل ڈھیلا ہے پانی ضائع ہو رہا ہے", "Medium"),
    ("ڈرین بلاک ہے صفائی چاہیے", "Medium"),
    ("نل کا ہینڈل ڈھیلا ہے ٹھیک کر دیں", "Low"),
    ("شاور ہیڈ صاف کرنا ہے", "Low"),
    ("معمولی ٹپکاؤ ہے جب وقت ہو تو آ جائیں", "Low"),
    ("نل میں آواز آ رہی ہے معمولی مسئلہ ہے", "Low"),
    ("پائپ پر زنگ لگ رہا ہے دیکھ لیں", "Low"),
    ("ہینڈل تھوڑا سخت ہے", "Low"),
    ("ڈھکن ڈھیلا ہے درست کر دیں", "Low"),
    ("نل کا رنگ اتر رہا ہے", "Low"),
    ("پائپ پر پینٹ کرنا ہے", "Low"),
]

CHECKS = [
    ("بجلی کا تار ٹوٹ گیا ہے چنگاری نکل رہی ہے", "High"),
    ("پانی کا نل ٹپک رہا ہے مرمت چاہیے", "Medium"),
    ("نل کا ہینڈل ڈھیلا ہے ٹھیک کر دیں", "Low"),
]


def build_pipeline() -> Pipeline:
    model = Pipeline(
        [
            ("tfidf", TfidfVectorizer(analyzer="char", ngram_range=(2, 5))),
            ("clf", LinearSVC(class_weight="balanced")),
        ]
    )
    texts, labels = zip(*SAMPLES)
    model.fit(texts, labels)
    return model


def main() -> None:
    model = build_pipeline()
    for text, expected in CHECKS:
        got = model.predict([text])[0]
        assert got == expected, (text, expected, got)

    out = Path(__file__).with_name("final_model.joblib")
    joblib.dump(model, out)
    print(f"saved {out} with scikit-learn {sklearn.__version__}")


if __name__ == "__main__":
    main()
