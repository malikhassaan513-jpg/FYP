# -*- coding: utf-8 -*-
import pandas as pd, numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from scipy.sparse import hstack
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, classification_report
import preprocess as P

train = pd.read_csv('train.csv'); test = pd.read_csv('test.csv')
train['clean'] = train.complaint_text_urdu.apply(P.preprocess)
test['clean']  = test.complaint_text_urdu.apply(P.preprocess)

vec = TfidfVectorizer(ngram_range=(1,2), min_df=2, sublinear_tf=True)
Xtr_text = vec.fit_transform(train.clean)
Xte_text = vec.transform(test.clean)

def sub_issue_onehot(fit_on, apply_to):
    cats = sorted(fit_on.unique())
    idx = {c:i for i,c in enumerate(cats)}
    def oh(series):
        import scipy.sparse as sp
        m = sp.lil_matrix((len(series), len(cats)))
        for i, v in enumerate(series):
            if v in idx: m[i, idx[v]] = 1
        return m.tocsr()
    return oh(apply_to)

Xtr_sub = sub_issue_onehot(train.sub_issue, train.sub_issue)
Xte_sub = sub_issue_onehot(train.sub_issue, test.sub_issue)

# Model A: text only
clfA = LogisticRegression(max_iter=2000, C=5).fit(Xtr_text, train.priority)
predA = clfA.predict(Xte_text)

# Model B: text + sub_issue (two-stage pipeline recommended earlier)
XtrB = hstack([Xtr_text, Xtr_sub]); XteB = hstack([Xte_text, Xte_sub])
clfB = LogisticRegression(max_iter=2000, C=5).fit(XtrB, train.priority)
predB = clfB.predict(XteB)

for name, pred in [('Text only', predA), ('Text + predicted sub_issue', predB)]:
    acc = accuracy_score(test.priority, pred); f1m = f1_score(test.priority, pred, average='macro')
    print(f"{name:30s} acc={acc:.4f}  macro-F1={f1m:.4f}")

print("\n=== Text + sub_issue — full report ===")
print(classification_report(test.priority, predB, zero_division=0))
