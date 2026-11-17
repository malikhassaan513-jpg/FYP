# -*- coding: utf-8 -*-
"""Lightweight Urdu preprocessing — no heavy deps (urduhack needs tensorflow,
which isn't worth pulling in just for normalization/stopwords)."""
import re, unicodedata

# Common Urdu stopwords (function words: pronouns, postpositions, conjunctions)
URDU_STOPWORDS = set("""
ہے ہیں ہو تھا تھی تھے کا کی کے کو میں سے پر اور یا بھی نہیں نہ کہ جو جس جن
اس ان یہ وہ اپنے اپنی اپنا ہم آپ تم میرے میری میرا ہمارے ہماری ہمارا اس کے
کوئی کچھ ہر ایک دو تین بہت زیادہ کم بہت سارے ایسا ایسی ویسے جیسے تاکہ لیکن
مگر اگر تو پھر ابھی اب کب کہاں کیوں کیسے کس کون گا گی گے دیا دی دیے کریں
کرے کرتا کرتی کرتے ہوا ہوئی ہوئے بن گیا بن گئی رہا رہی رہے
""".split())

def normalize_urdu(text: str) -> str:
    text = unicodedata.normalize('NFKC', text)
    # unify Arabic/Urdu variant characters to standard Urdu forms
    text = text.replace('ي', 'ی').replace('ك', 'ک').replace('ۀ', 'ہ')
    # strip diacritics (zabar/zer/pesh etc.) if present
    text = re.sub(r'[\u064B-\u0652]', '', text)
    # normalize punctuation/whitespace
    text = re.sub(r'[،٫,]', '،', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text

def tokenize(text: str):
    text = normalize_urdu(text)
    text = re.sub(r'[۔!؟،()\[\]"\'\-ـ]', ' ', text)
    return [t for t in text.split() if t]

def remove_stopwords(tokens):
    return [t for t in tokens if t not in URDU_STOPWORDS]

def preprocess(text: str) -> str:
    """Full pipeline -> cleaned, space-joined token string (what TF-IDF consumes)."""
    tokens = remove_stopwords(tokenize(text))
    return ' '.join(tokens)

if __name__ == '__main__':
    s = "میرے گھر کی پانی کی پائپ لیک ہو رہی ہے اور کافی پانی ضائع ہو رہا ہے۔"
    print("raw:  ", s)
    print("clean:", preprocess(s))
