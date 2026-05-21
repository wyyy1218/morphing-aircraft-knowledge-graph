"""关系清洗与最终三元组生成。"""

from __future__ import annotations

import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1]
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from utils.type_registry import load_relation_patterns


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    root = Path(__file__).resolve().parents[2]
    rel_raw_path = root / "outputs" / "relations_raw.csv"
    ent_norm_path = root / "outputs" / "entities_normalized.csv"
    out_dir = root / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    ent_final_path = out_dir / "entities_final.csv"
    rel_final_path = out_dir / "relations_final.csv"

    # 从归一化表建立「原始名称 + 类型」到规范名的多数票映射
    name_votes: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    canonical_entities: dict[tuple[str, str], dict[str, set[str] | str]] = {}
    with ent_norm_path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            raw = row["entity_name"]
            etype = row["entity_type"]
            canonical = row.get("canonical_name") or raw
            name_votes[(raw, etype)][canonical] += 1
            key = (canonical, etype)
            if key not in canonical_entities:
                canonical_entities[key] = {
                    "aliases": set(),
                    "source_docs": set(),
                    "mention_count": "0",
                }
            canonical_entities[key]["aliases"].add(raw)
            canonical_entities[key]["source_docs"].add(row["doc_id"])
            canonical_entities[key]["mention_count"] = str(int(canonical_entities[key]["mention_count"]) + 1)

    name_map: dict[tuple[str, str], str] = {}
    for k, counter in name_votes.items():
        name_map[k] = counter.most_common(1)[0][0]

    patterns = load_relation_patterns(root)
    relation_constraints = {p["relation_type"]: (set(p["head_types"]), set(p["tail_types"])) for p in patterns}

    weak_words = ("相关", "涉及", "研究")
    seen_sentence_relation = set()
    triple_bucket: dict[tuple[str, str, str, str, str], dict] = {}
    filter_counter = Counter()

    with rel_raw_path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            head_name = name_map.get((row["head_name"], row["head_type"]), row["head_name"])
            tail_name = name_map.get((row["tail_name"], row["tail_type"]), row["tail_name"])
            head_type = row["head_type"]
            tail_type = row["tail_type"]
            rel_type = row["relation_type"]
            conf = float(row["confidence"])
            evidence = (row.get("evidence_sentence") or "").strip()

            if head_name == tail_name and head_type == tail_type:
                filter_counter["self_loop"] += 1
                continue
            if rel_type in relation_constraints:
                head_allowed, tail_allowed = relation_constraints[rel_type]
                if head_type not in head_allowed or tail_type not in tail_allowed:
                    filter_counter["type_mismatch"] += 1
                    continue
            if conf < 0.65:
                filter_counter["low_confidence"] += 1
                continue
            if not evidence:
                filter_counter["empty_evidence"] += 1
                continue
            if any(w in evidence for w in weak_words) and rel_type in {"belongs_to", "is_a", "compared_with"}:
                filter_counter["weak_relation"] += 1
                continue

            same_sentence_key = (
                row["doc_id"],
                row["sentence_id"],
                head_name,
                rel_type,
                tail_name,
            )
            if same_sentence_key in seen_sentence_relation:
                filter_counter["duplicate_in_sentence"] += 1
                continue
            seen_sentence_relation.add(same_sentence_key)

            triple_key = (head_name, head_type, rel_type, tail_name, tail_type)
            rec = triple_bucket.get(triple_key)
            if rec is None:
                rec = {
                    "relation_id": f"RF_{len(triple_bucket) + 1:06d}",
                    "head_name": head_name,
                    "head_type": head_type,
                    "relation_type": rel_type,
                    "tail_name": tail_name,
                    "tail_type": tail_type,
                    "evidence_sentences": [],
                    "source_documents": set(),
                    "pages": set(),
                    "max_confidence": conf,
                }
                triple_bucket[triple_key] = rec
            rec["evidence_sentences"].append(evidence)
            rec["source_documents"].add(row["doc_id"])
            rec["pages"].add(str(row["page"]))
            rec["max_confidence"] = max(rec["max_confidence"], conf)

    # 输出 entities_final
    ent_rows = []
    for (name, etype), payload in canonical_entities.items():
        ent_rows.append(
            {
                "entity_id": f"EF_{len(ent_rows) + 1:06d}",
                "entity_name": name,
                "entity_type": etype,
                "aliases": "|".join(sorted(payload["aliases"])),
                "source_docs": "|".join(sorted(payload["source_docs"])),
                "mention_count": payload["mention_count"],
            }
        )
    with ent_final_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(
            f,
            fieldnames=["entity_id", "entity_name", "entity_type", "aliases", "source_docs", "mention_count"],
        )
        w.writeheader()
        w.writerows(ent_rows)

    # 输出 relations_final
    rel_rows = []
    for rec in triple_bucket.values():
        evidence_unique = []
        seen_e = set()
        for e in rec["evidence_sentences"]:
            if e in seen_e:
                continue
            seen_e.add(e)
            evidence_unique.append(e)
        rel_rows.append(
            {
                "relation_id": rec["relation_id"],
                "head_name": rec["head_name"],
                "head_type": rec["head_type"],
                "relation_type": rec["relation_type"],
                "tail_name": rec["tail_name"],
                "tail_type": rec["tail_type"],
                "evidence_sentence": " || ".join(evidence_unique[:5]),
                "evidence_count": str(len(evidence_unique)),
                "source_documents": "|".join(sorted(rec["source_documents"])),
                "pages": "|".join(sorted(rec["pages"])),
                "confidence": f"{rec['max_confidence']:.2f}",
            }
        )
    with rel_final_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "relation_id",
                "head_name",
                "head_type",
                "relation_type",
                "tail_name",
                "tail_type",
                "evidence_sentence",
                "evidence_count",
                "source_documents",
                "pages",
                "confidence",
            ],
        )
        w.writeheader()
        w.writerows(rel_rows)

    # 统计
    relation_type_counter = Counter(r["relation_type"] for r in rel_rows)
    entity_keys = {(e["entity_name"], e["entity_type"]) for e in ent_rows}
    connected = set()
    for r in rel_rows:
        connected.add((r["head_name"], r["head_type"]))
        connected.add((r["tail_name"], r["tail_type"]))
    isolated = max(0, len(entity_keys) - len(connected))
    isolated_ratio = 0.0 if not entity_keys else isolated / len(entity_keys)

    print(f"最终实体数: {len(ent_rows)}")
    print(f"最终关系数: {len(rel_rows)}")
    print(f"关系类型覆盖: {len(relation_type_counter)}")
    print(f"孤立实体比例: {isolated_ratio:.4f}")
    print("过滤统计:")
    for k, v in filter_counter.items():
        print(f"  {k}: {v}")
    print(f"输出: {ent_final_path}")
    print(f"输出: {rel_final_path}")


if __name__ == "__main__":
    main()
