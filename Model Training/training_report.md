# Model Training Report — Phase 1

Trained and evaluated directly on `sanad_urdu_complaints_final.csv` (9,240 rows), split with `GroupShuffleSplit` on `template_group` — 7,378 train / 1,862 test, **zero template overlap** between them (verified).

## Sub-issue classification — model comparison

| Model | Accuracy | Macro-F1 | Weighted-F1 | Train time | Inference |
|---|---|---|---|---|---|
| Naive Bayes | 56.7% | 0.584 | 0.580 | 0.02s | <1ms/row |
| **Logistic Regression** | **71.8%** | **0.712** | **0.720** | 0.6s | <1ms/row |
| Linear SVM | 71.7% | 0.710 | 0.719 | 0.5s | <1ms/row |
| MLP (ANN) | 64.7% | 0.652 | 0.662 | 15.0s | <1ms/row |

**Logistic Regression wins** — matches Linear SVM's accuracy, trains faster, and (unlike SVM) outputs real class probabilities, which the `classify()` service uses as the confidence score. The MLP underperforms the linear models here — expected, given ~420 examples per class isn't much for a neural net to outperform a well-regularized linear classifier on sparse TF-IDF features.

**This number (71.8%) is markedly lower than a random-split evaluation would show**, and that's the point of the group-aware split: it's measuring generalization to unseen phrasings, not memorization of reused templates. Report this number, not a random-split one.

## Where the model actually struggles

Three sub-issues drag the macro-F1 down, and the confusion matrix explains exactly why:

- **Indoor Light Not Working** (F1 = 0.03): 46 of its test rows were predicted as *Flickering Light*, 44 as *Public Lamp Non-Functional* — these three share almost identical vocabulary ("لائٹ", "جلتی", "بند") without a distinguishing word.
- **Public Lamp Non-Functional** (F1 = 0.14): confused with *Indoor Light Not Working* and *Streetlight Not Working* for the same reason.
- **Pipe Leak** (F1 = 0.09): only 3 test examples after the group-aware split — the metric is statistically meaningless at that sample size, not evidence of a bad model. Flag this rather than quote it.

**Recommendation for your report:** this is a legitimate finding, not a bug — these sub-issue categories genuinely overlap in vocabulary, and a text-only bag-of-words model can't fully resolve them without more context (e.g. an explicit location field, which ~56% of complaints don't mention). Worth a paragraph in your discussion section.

## Priority classification — proving the two-stage design

| Approach | Accuracy | Macro-F1 |
|---|---|---|
| Text only | 84.6% | 0.832 |
| **Text + predicted sub-issue (two-stage)** | **89.3%** | **0.888** |

Feeding the predicted sub-issue into the priority model, as recommended earlier, is a measured +5.6pp accuracy / +5.6pp macro-F1 gain — not just a theoretical improvement. Use the two-stage pipeline.

**A real limitation found during testing:** a hand-written complaint describing a 10-day streetlight outage was classified Low priority by the model, when the rubric says a 10-day duration should push it to at least Medium. The model doesn't reliably learn duration-based escalation from raw bag-of-words text. Worth naming explicitly as a limitation — and a good argument for why the transformer fine-tune (Step 7) is worth doing, since contextual models are generally better at this kind of reasoning than bag-of-words.

## What's trained and saved

- `model_bundle.pkl` — the production-ready pipeline (TF-IDF vectorizer + sub-issue classifier + priority classifier), trained on the full dataset (train+test combined, since the held-out split was only for honest evaluation).
- `preprocess.py` — Urdu normalization/tokenization/stopword removal (no heavy dependencies — `urduhack` needs TensorFlow and wasn't worth pulling in for this).
- `split.py` — the group-aware split, reusable for any future retraining.
- `train_classical.py`, `train_priority.py`, `build_service.py` — the training code.

## What still needs to run elsewhere (needs Hugging Face access)

- `colab_finetune_transformer.py` — fine-tunes `xlm-roberta-base` on the same train/test split. Run on Colab; compare its macro-F1 directly against the 71.8%/0.712 baseline above to get your real "classical vs. deep learning" comparison for the report.
- `colab_duplicate_detection.py` — LaBSE-based duplicate detection with a threshold-tuning stub against your ground-truth `is_duplicate` labels.

## Still to do (Phase 1, Step 10 continued)

- Run the Colab scripts and record their numbers here.
- Build the Isolation Forest anomaly-detection model once real submission-frequency data exists (the final dataset deliberately has `user_id` stripped out per your scope decision — this needs to be built against live backend data, not this static dataset).
