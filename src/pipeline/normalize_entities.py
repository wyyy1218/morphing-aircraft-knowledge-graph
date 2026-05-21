"""实体归一与同义词合并。"""

from __future__ import annotations

import csv
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path


PREFIXES = ("该", "这种", "上述", "本", "此", "其")
SUFFIXES = ("等", "方面", "问题", "过程")

CANONICAL_MAP = {
    "变体飞行器": "变构飞行器",
    "模型预测控制": "模型预测控制",
    "mpc": "模型预测控制",
    "MPC": "模型预测控制",
    "计算流体力学": "计算流体力学",
    "cfd": "计算流体力学",
    "CFD": "计算流体力学",
}


def _normalize_text(name: str) -> str:
    text = unicodedata.normalize("NFKC", (name or "").strip())
    text = text.replace("（", "(").replace("）", ")")
    text = re.sub(r"\s+", "", text)
    for p in PREFIXES:
        if text.startswith(p) and len(text) > len(p) + 1:
            text = text[len(p) :]
            break
    for s in SUFFIXES:
        if text.endswith(s) and len(text) > len(s) + 1:
            text = text[: -len(s)]
            break
    return text


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    root = Path(__file__).resolve().parents[2]
    in_path = root / "outputs" / "entities_raw.csv"
    out_dir = root / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_norm = out_dir / "entities_normalized.csv"
    out_alias = out_dir / "entity_aliases.csv"
    out_review = out_dir / "entity_review.csv"

    with in_path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    alias_rows: list[dict[str, str]] = []
    review_rows: list[dict[str, str]] = []
    normalized_rows: list[dict[str, str]] = []

    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    replaced_counter = 0

    for row in rows:
        raw_name = row["entity_name"]
        norm = _normalize_text(raw_name)
        canonical = CANONICAL_MAP.get(norm, CANONICAL_MAP.get(raw_name, norm))
        if canonical != raw_name:
            replaced_counter += 1
        new_row = dict(row)
        new_row["entity_name"] = canonical
        new_row["normalized_name"] = norm
        new_row["canonical_name"] = canonical
        normalized_rows.append(new_row)
        groups[(canonical, row["entity_type"])].append(raw_name)

        if raw_name != canonical:
            alias_rows.append(
                {
                    "alias_name": raw_name,
                    "canonical_name": canonical,
                    "entity_type": row["entity_type"],
                    "source": "rule_normalization",
                }
            )

    # 相似候选（简单规则）：同类型且去掉括号内容后完全一致
    bucket: dict[tuple[str, str], set[str]] = defaultdict(set)
    for row in normalized_rows:
        key_name = re.sub(r"\(.*?\)", "", row["entity_name"])
        key_name = re.sub(r"[A-Za-z0-9]+", "", key_name)
        key_name = key_name.strip()
        if key_name:
            bucket[(key_name, row["entity_type"])].add(row["entity_name"])
    for (key_name, etype), names in bucket.items():
        if len(names) >= 2:
            review_rows.append(
                {
                    "review_key": key_name,
                    "entity_type": etype,
                    "candidate_names": "|".join(sorted(names)),
                    "review_status": "pending",
                    "note": "高相似候选，建议人工复核",
                }
            )

    field_norm = [
        "entity_id",
        "entity_name",
        "entity_type",
        "sentence_id",
        "doc_id",
        "page",
        "start_pos",
        "end_pos",
        "extract_method",
        "confidence",
        "normalized_name",
        "canonical_name",
    ]
    with out_norm.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=field_norm)
        w.writeheader()
        w.writerows(normalized_rows)

    with out_alias.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["alias_name", "canonical_name", "entity_type", "source"])
        w.writeheader()
        w.writerows(alias_rows)

    with out_review.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["review_key", "entity_type", "candidate_names", "review_status", "note"])
        w.writeheader()
        w.writerows(review_rows)

    uniq_entities = len(groups)
    type_counter = Counter(k[1] for k in groups.keys())
    print(f"归一后唯一实体数: {uniq_entities}")
    print(f"同义/规范替换次数: {replaced_counter}")
    print(f"别名映射条数: {len(alias_rows)}")
    print(f"待复核候选组数: {len(review_rows)}")
    print("实体类型覆盖:")
    for t, c in sorted(type_counter.items(), key=lambda x: -x[1]):
        print(f"  {t}: {c}")
    print(f"输出: {out_norm}")
    print(f"输出: {out_alias}")
    print(f"输出: {out_review}")


if __name__ == "__main__":
    main()
