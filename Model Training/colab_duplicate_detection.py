# -*- coding: utf-8 -*-
"""
Step 8 — Duplicate detection via LaBSE sentence embeddings.
RUN WITH INTERNET ACCESS (downloads the pretrained LaBSE checkpoint).

Colab setup:
    !pip install -q sentence-transformers

Tunes the cosine-similarity threshold against the dataset's own ground truth
(the `is_duplicate` column that existed before the final ML file dropped it —
pull it from your pre-cleaning working copy, or the audit's removed-records log).
"""
import pandas as pd, numpy as np
from sentence_transformers import SentenceTransformer, util

model = SentenceTransformer("sentence-transformers/LaBSE")

def find_duplicates(new_text, recent_complaints_df, zone, threshold=0.88):
    """recent_complaints_df: complaints from the same zone in the last 7 days."""
    pool = recent_complaints_df[recent_complaints_df.zone == zone]
    if pool.empty:
        return []
    emb_new = model.encode(new_text, convert_to_tensor=True)
    emb_pool = model.encode(pool.complaint_text_urdu.tolist(), convert_to_tensor=True)
    sims = util.cos_sim(emb_new, emb_pool)[0].cpu().numpy()
    hits = pool.assign(similarity=sims).query("similarity >= @threshold")
    return hits.sort_values("similarity", ascending=False).to_dict("records")

# --- threshold tuning against ground truth (run once, offline) ---
# df = pd.read_csv("complaints_with_is_duplicate_labels.csv")
# for t in [0.80, 0.85, 0.88, 0.90, 0.92]:
#     ... compute precision/recall of find_duplicates() at each threshold, pick the best F1
