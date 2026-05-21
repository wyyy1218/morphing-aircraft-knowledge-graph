"""抽取评测：文本归一化与 P/R/F1（供 evaluate_extraction 等脚本使用）。"""

from __future__ import annotations

import unicodedata
from typing import Set, Tuple

import pandas as pd


def norm_text(text: str) -> str:
    if pd.isna(text):
        return ""
    text = unicodedata.normalize("NFKC", str(text))
    return " ".join(text.strip().split()).lower()


def prf(pred: Set[Tuple], gold: Set[Tuple]) -> Tuple[float, float, float]:
    if not pred and not gold:
        return 1.0, 1.0, 1.0
    if not pred:
        return 0.0, 0.0, 0.0
    tp = len(pred & gold)
    p = tp / len(pred) if pred else 0.0
    r = tp / len(gold) if gold else 0.0
    f1 = 2 * p * r / (p + r) if (p + r) > 0 else 0.0
    return p, r, f1


def entity_set(df: pd.DataFrame) -> Set[Tuple]:
    tuples = zip(
        df["doc_id"].astype(str).map(norm_text),
        df["entity_name"].astype(str).map(norm_text),
        df["entity_type"].astype(str).map(norm_text),
    )
    return set(tuples)


def relation_set(df: pd.DataFrame) -> Set[Tuple]:
    tuples = zip(
        df["doc_id"].astype(str).map(norm_text),
        df["head_name"].astype(str).map(norm_text),
        df["head_type"].astype(str).map(norm_text),
        df["relation_type"].astype(str).map(norm_text),
        df["tail_name"].astype(str).map(norm_text),
        df["tail_type"].astype(str).map(norm_text),
    )
    return set(tuples)
