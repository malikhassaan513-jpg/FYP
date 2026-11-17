# -*- coding: utf-8 -*-
import pandas as pd, numpy as np, time
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.naive_bayes import MultinomialNB
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC
from sklearn.neural_network import MLPClassifier
from sklearn.metrics import accuracy_score, f1_score, classification_report
import preprocess as P

train = pd.read_csv('train.csv', encoding='utf-8')
test = pd.read_csv('test.csv', encoding='utf-8')
train['clean'] = train.complaint_text_urdu.apply(P.preprocess)
test['clean'] = test.complaint_text_urdu.apply(P.preprocess)

# TF-IDF: word 1-2 grams + char 3-5 grams combined tends to work best for Urdu
vec = TfidfVectorizer(ngram_range=(1,2), min_df=2, sublinear_tf=True)
Xtr = vec.fit_transform(train.clean)
Xte = vec.transform(test.clean)
ytr, yte = train.sub_issue, test.sub_issue
print("TF-IDF vocab size:", len(vec.vocabulary_))

models = {
    'Naive Bayes':        MultinomialNB(),
    'Logistic Regression': LogisticRegression(max_iter=2000, C=5),
    'Linear SVM':          LinearSVC(C=1.0),
    'MLP (ANN)':           MLPClassifier(hidden_layer_sizes=(128,), max_iter=200, random_state=42),
}

results = []
for name, clf in models.items():
    t0 = time.time()
    clf.fit(Xtr, ytr)
    train_s = time.time() - t0
    t0 = time.time()
    pred = clf.predict(Xte)
    infer_ms = (time.time() - t0) / len(test) * 1000
    acc = accuracy_score(yte, pred)
    f1m = f1_score(yte, pred, average='macro')
    f1w = f1_score(yte, pred, average='weighted')
    results.append((name, acc, f1m, f1w, train_s, infer_ms))
    print(f"{name:22s}  acc={acc:.4f}  macro-F1={f1m:.4f}  weighted-F1={f1w:.4f}  train={train_s:.1f}s  infer={infer_ms:.2f}ms/row")

res_df = pd.DataFrame(results, columns=['model','accuracy','macro_f1','weighted_f1','train_sec','infer_ms_per_row'])
res_df.to_csv('sub_issue_model_comparison.csv', index=False)
print("\n", res_df.round(4).to_string(index=False))

# best model detailed report
best_name = res_df.sort_values('macro_f1', ascending=False).iloc[0]['model']
best_clf = models[best_name]
print(f"\n=== Classification report — best model: {best_name} ===")
print(classification_report(yte, best_clf.predict(Xte), zero_division=0))
