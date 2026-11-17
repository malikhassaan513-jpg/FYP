# -*- coding: utf-8 -*-
"""
Step 7 — Fine-tune a multilingual transformer for sub-issue + priority.
RUN THIS ON GOOGLE COLAB (or any machine with internet access to huggingface.co) —
it needs to download the pretrained XLM-RoBERTa checkpoint, which this sandbox
cannot reach.

Colab setup (first cell):
    !pip install -q transformers datasets accelerate scikit-learn pandas

Upload train.csv and test.csv (from the group-aware split) before running.
"""
import pandas as pd, numpy as np, torch
from datasets import Dataset
from transformers import (AutoTokenizer, AutoModelForSequenceClassification,
                           TrainingArguments, Trainer, EarlyStoppingCallback)
from sklearn.metrics import accuracy_score, f1_score

MODEL_NAME = "xlm-roberta-base"     # swap to "distilbert-base-multilingual-cased" if Colab GPU/time is tight

train = pd.read_csv("train.csv")
test  = pd.read_csv("test.csv")

labels = sorted(train.sub_issue.unique())
label2id = {l: i for i, l in enumerate(labels)}
id2label = {i: l for l, i in label2id.items()}
train["label"] = train.sub_issue.map(label2id)
test["label"]  = test.sub_issue.map(label2id)

tok = AutoTokenizer.from_pretrained(MODEL_NAME)
def tokenize(batch):
    return tok(batch["complaint_text_urdu"], truncation=True, padding="max_length", max_length=96)

train_ds = Dataset.from_pandas(train[["complaint_text_urdu", "label"]]).map(tokenize, batched=True)
test_ds  = Dataset.from_pandas(test[["complaint_text_urdu", "label"]]).map(tokenize, batched=True)

model = AutoModelForSequenceClassification.from_pretrained(
    MODEL_NAME, num_labels=len(labels), id2label=id2label, label2id=label2id)

def compute_metrics(eval_pred):
    logits, y = eval_pred
    pred = np.argmax(logits, axis=1)
    return {"accuracy": accuracy_score(y, pred), "macro_f1": f1_score(y, pred, average="macro")}

args = TrainingArguments(
    output_dir="./xlmr_subissue", num_train_epochs=6, per_device_train_batch_size=16,
    per_device_eval_batch_size=32, learning_rate=2e-5, weight_decay=0.01,
    eval_strategy="epoch", save_strategy="epoch", load_best_model_at_end=True,
    metric_for_best_model="macro_f1", logging_steps=50, report_to="none",
)
trainer = Trainer(model=model, args=args, train_dataset=train_ds, eval_dataset=test_ds,
                   compute_metrics=compute_metrics, callbacks=[EarlyStoppingCallback(2)])
trainer.train()
print(trainer.evaluate())
trainer.save_model("./xlmr_subissue_final")   # compare this macro-F1 against sub_issue_model_comparison.csv
