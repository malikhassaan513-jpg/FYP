# -*- coding: utf-8 -*-
import pandas as pd, numpy as np
from sklearn.model_selection import GroupShuffleSplit

df = pd.read_csv('/mnt/user-data/outputs/sanad_urdu_complaints_final.csv', encoding='utf-8')
meta = pd.read_csv('/mnt/user-data/outputs/complaint_metadata_NOT_FOR_TRAINING.csv', encoding='utf-8')
df = df.merge(meta[['complaint_id', 'template_group']], on='complaint_id', how='left')
print("rows:", len(df), "| distinct template_group:", df.template_group.nunique())

# Group-aware split: no template_group crosses train/test (prevents the leakage
# the audit flagged). Split at 80/20, by GROUP not by row.
gss = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=42)
train_idx, test_idx = next(gss.split(df, groups=df.template_group))
train, test = df.iloc[train_idx].copy(), df.iloc[test_idx].copy()

overlap = set(train.template_group) & set(test.template_group)
print("rows: train", len(train), "| test", len(test))
print("template_group overlap between train/test:", len(overlap), "(must be 0)")
print("\nsub_issue coverage in test set (min/max count):")
print(test.sub_issue.value_counts().describe()[['min','max']])
print("\npriority distribution — train vs test (%):")
print(pd.concat([train.priority.value_counts(normalize=True).rename('train'),
                  test.priority.value_counts(normalize=True).rename('test')], axis=1).round(3))

train.to_csv('train.csv', index=False, encoding='utf-8-sig')
test.to_csv('test.csv', index=False, encoding='utf-8-sig')
