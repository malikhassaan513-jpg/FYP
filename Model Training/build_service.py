# -*- coding: utf-8 -*-
"""Step 9 — wrap the trained pipeline behind one function: classify(text)."""
import pandas as pd, numpy as np, pickle, json
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from scipy.sparse import hstack
import preprocess as P

train = pd.read_csv('train.csv'); test = pd.read_csv('test.csv')
full = pd.concat([train, test])  # final production model trains on ALL data
full['clean'] = full.complaint_text_urdu.apply(P.preprocess)

CAT_MAP = full[['sub_issue','category','department']].drop_duplicates().set_index('sub_issue').to_dict('index')
SUB_CATS = sorted(full.sub_issue.unique())
SUB_IDX = {c:i for i,c in enumerate(SUB_CATS)}

vec = TfidfVectorizer(ngram_range=(1,2), min_df=2, sublinear_tf=True).fit(full.clean)
X_sub = vec.transform(full.clean)
clf_sub = LogisticRegression(max_iter=2000, C=5).fit(X_sub, full.sub_issue)

def onehot(series):
    import scipy.sparse as sp
    m = sp.lil_matrix((len(series), len(SUB_CATS)))
    for i, v in enumerate(series):
        m[i, SUB_IDX[v]] = 1
    return m.tocsr()

X_pri = hstack([X_sub, onehot(full.sub_issue)])
clf_pri = LogisticRegression(max_iter=2000, C=5).fit(X_pri, full.priority)

with open('model_bundle.pkl', 'wb') as f:
    pickle.dump({'vectorizer': vec, 'sub_issue_classes': SUB_CATS, 'clf_sub': clf_sub,
                 'clf_pri': clf_pri, 'category_map': CAT_MAP}, f)
print("Saved model_bundle.pkl —", len(SUB_CATS), "sub-issue classes,", len(full), "training rows")

def classify(text: str) -> dict:
    """Production entry point — this is the only thing the backend needs to call."""
    clean = P.preprocess(text)
    xs = vec.transform([clean])
    sub_issue = clf_sub.predict(xs)[0]
    sub_probs = clf_sub.predict_proba(xs)[0]
    confidence = float(sub_probs.max())
    xp = hstack([xs, onehot(pd.Series([sub_issue]))])
    priority = clf_pri.predict(xp)[0]
    meta = CAT_MAP[sub_issue]
    return {
        'category': meta['category'], 'sub_issue': sub_issue,
        'department': meta['department'], 'priority': priority,
        'confidence': round(confidence, 3),
    }

if __name__ == '__main__':
    tests = [
        "میرے گھر کی پانی کی پائپ لیک ہو رہی ہے اور کافی پانی ضائع ہو رہا ہے۔",
        "بجلی کی تار کھلی لٹک رہی ہے، کرنٹ لگنے کا خطرہ ہے۔",
        "ہماری گلی کی سٹریٹ لائٹ دس دن سے بند ہے۔",
    ]
    for t in tests:
        print(t)
        print(" ->", json.dumps(classify(t), ensure_ascii=False))
        print()
