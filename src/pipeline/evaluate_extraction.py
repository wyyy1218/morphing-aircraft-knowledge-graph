"""
基于金标准的 strict 键匹配，对四种抽取策略做消融评测（不重新跑抽取）。

实体 A/B/C：自 entities_raw 按 extract_method 过滤；D：entities_final。
关系 A/B/C：relations_raw 按 confidence 分档近似（原始表无词典通道粒度）；
D：relations_final。

仅写入 outputs/evaluation_ablation_strict.csv；不在本仓库生成图像。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Literal

import pandas as pd

_SRC = Path(__file__).resolve().parents[1]
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

BASE_DIR = Path(__file__).resolve().parents[2]
ANNOTATION_DIR = BASE_DIR / "annotation"
OUTPUT_DIR = BASE_DIR / "outputs"

StrategyId = Literal["dict", "dict_rule", "dict_rule_nlp", "final"]


def entity_key_strict(row: pd.Series) -> tuple[str, str]:
    return (str(row["entity_name"]).strip(), str(row["entity_type"]).strip())


def relation_key_strict(row: pd.Series) -> tuple[str, str, str, str, str]:
    return (
        str(row["head_name"]).strip(),
        str(row["head_type"]).strip(),
        str(row["relation_type"]).strip(),
        str(row["tail_name"]).strip(),
        str(row["tail_type"]).strip(),
    )


def filter_entities_by_strategy(df: pd.DataFrame, strategy: StrategyId) -> pd.DataFrame:
    if strategy == "dict":
        return df[df["extract_method"].isin(["dict"])].copy()
    if strategy == "dict_rule":
        return df[df["extract_method"].isin(["dict", "rule"])].copy()
    if strategy == "dict_rule_nlp":
        return df[df["extract_method"].isin(["dict", "rule", "nlp"])].copy()
    if strategy == "final":
        return df.copy()
    raise ValueError(strategy)


def filter_relations_raw_by_strategy(df: pd.DataFrame, strategy: StrategyId) -> pd.DataFrame:
    if strategy == "dict":
        return df[df["confidence"] >= 0.85].copy()
    if strategy == "dict_rule":
        return df[df["confidence"] >= 0.75].copy()
    if strategy == "dict_rule_nlp":
        return df[df["confidence"] >= 0.65].copy()
    if strategy == "final":
        return df.copy()
    raise ValueError(strategy)


def calc_prf(pred_keys: list[Any], gold_keys: list[Any]) -> dict[str, Any]:
    pred_set = set(pred_keys)
    gold_set = set(gold_keys)
    tp = len(pred_set & gold_set)
    fp = len(pred_set - gold_set)
    fn = len(gold_set - pred_set)
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "f1": round(f1, 6),
        "pred_count": len(pred_set),
        "gold_count": len(gold_set),
    }


def ensure_columns(df: pd.DataFrame, cols: list[str], fill: str = "") -> pd.DataFrame:
    df = df.copy()
    for c in cols:
        if c not in df.columns:
            df[c] = fill
    return df


def prepare_entity_gold(df: pd.DataFrame) -> pd.DataFrame:
    return ensure_columns(df, ["entity_name", "entity_type", "extract_method"])


def prepare_relation_gold(df: pd.DataFrame) -> pd.DataFrame:
    return ensure_columns(
        df,
        ["head_name", "head_type", "relation_type", "tail_name", "tail_type", "confidence", "extract_method"],
    )


def prepare_entities_raw(df: pd.DataFrame) -> pd.DataFrame:
    return ensure_columns(df, ["entity_name", "entity_type", "extract_method"])


def prepare_entities_final(df: pd.DataFrame) -> pd.DataFrame:
    return ensure_columns(df, ["entity_name", "entity_type"])


def prepare_relations_raw(df: pd.DataFrame) -> pd.DataFrame:
    return ensure_columns(
        df,
        ["head_name", "head_type", "relation_type", "tail_name", "tail_type", "confidence"],
    )


def prepare_relations_final(df: pd.DataFrame) -> pd.DataFrame:
    return ensure_columns(
        df,
        ["head_name", "head_type", "relation_type", "tail_name", "tail_type"],
    )


def strategy_notes(strategy: StrategyId, obj: str) -> str:
    if obj == "entity":
        if strategy == "dict":
            return "实体：extract_method=dict"
        if strategy == "dict_rule":
            return "实体：extract_method in {dict,rule}"
        if strategy == "dict_rule_nlp":
            return "实体：extract_method in {dict,rule,nlp}"
        return "实体：entities_final"
    if strategy == "dict":
        return "关系：confidence>=0.85"
    if strategy == "dict_rule":
        return "关系：confidence>=0.75"
    if strategy == "dict_rule_nlp":
        return "关系：confidence>=0.65（relations_raw 全量）"
    return "关系：relations_final"


def metrics_row(
    strategy: StrategyId,
    obj: Literal["entity", "relation"],
    m: dict[str, Any],
) -> dict[str, Any]:
    return {
        "strategy": strategy,
        "object": obj,
        "match": "strict",
        "precision": m["precision"],
        "recall": m["recall"],
        "f1": m["f1"],
        "pred_count": m["pred_count"],
        "gold_count": m["gold_count"],
        "tp": m["tp"],
        "fp": m["fp"],
        "fn": m["fn"],
        "notes": strategy_notes(strategy, obj),
    }


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    entity_gold = prepare_entity_gold(pd.read_csv(ANNOTATION_DIR / "entity_gold.csv"))
    relation_gold = prepare_relation_gold(pd.read_csv(ANNOTATION_DIR / "relation_gold.csv"))
    entities_raw = prepare_entities_raw(pd.read_csv(OUTPUT_DIR / "entities_raw.csv"))
    relations_raw = prepare_relations_raw(pd.read_csv(OUTPUT_DIR / "relations_raw.csv"))
    entities_final = prepare_entities_final(pd.read_csv(OUTPUT_DIR / "entities_final.csv"))
    relations_final = prepare_relations_final(pd.read_csv(OUTPUT_DIR / "relations_final.csv"))

    eg = [entity_key_strict(r) for _, r in entity_gold.iterrows()]
    rg = [relation_key_strict(r) for _, r in relation_gold.iterrows()]

    rows: list[dict[str, Any]] = []
    strategies: list[StrategyId] = ["dict", "dict_rule", "dict_rule_nlp", "final"]

    for st in strategies:
        if st == "final":
            e_df = entities_final
            r_df = relations_final
        else:
            e_df = filter_entities_by_strategy(entities_raw, st)
            r_df = filter_relations_raw_by_strategy(relations_raw, st)

        ep = [entity_key_strict(r) for _, r in e_df.iterrows()]
        rp = [relation_key_strict(r) for _, r in r_df.iterrows()]

        me = calc_prf(ep, eg)
        mr = calc_prf(rp, rg)
        rows.append(metrics_row(st, "entity", me))
        rows.append(metrics_row(st, "relation", mr))

    cols = [
        "strategy",
        "object",
        "match",
        "precision",
        "recall",
        "f1",
        "pred_count",
        "gold_count",
        "tp",
        "fp",
        "fn",
        "notes",
    ]
    out_path = OUTPUT_DIR / "evaluation_ablation_strict.csv"
    pd.DataFrame(rows)[cols].to_csv(out_path, index=False, encoding="utf-8-sig")
    print(f"saved: {out_path}")
    print(pd.DataFrame(rows)[cols].to_string(index=False))


if __name__ == "__main__":
    main()
