from __future__ import annotations

import csv
import re
from collections import defaultdict
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT_DIR / "outputs"
RECOVERY_DIR = OUTPUT_DIR / "recovery"

ENTITIES_FINAL = OUTPUT_DIR / "entities_final.csv"
RELATIONS_FINAL = OUTPUT_DIR / "relations_final.csv"
CANDIDATES = RECOVERY_DIR / "relation_recovery_candidates.csv"

TARGET_ISO_RATIO = 0.28
MAX_RELATIONS = 2600
MAX_ADD = 600

WEAK_TYPES = {"is_a", "belongs_to", "compared_with", "has_trend"}


def read_csv(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def evidence_ok(evidence_sentences: str) -> bool:
    evs = (evidence_sentences or "").strip()
    if not evs:
        return False
    first = re.split(r"\s*\|\|\s*", evs, maxsplit=1)[0].strip()
    if len(first) < 12 or len(first) > 220:
        return False
    if "参考文献" in first or "doi" in first.lower() or "vol." in first.lower():
        return False
    return True


def conf(x: dict) -> float:
    try:
        return float((x.get("confidence") or "0").strip() or 0.0)
    except Exception:
        return 0.0


def rel_key(r: dict) -> tuple[str, str, str, str, str]:
    return (
        (r.get("head_name") or "").strip(),
        (r.get("head_type") or "").strip(),
        (r.get("relation_type") or "").strip(),
        (r.get("tail_name") or "").strip(),
        (r.get("tail_type") or "").strip(),
    )


def main() -> None:
    ents = read_csv(ENTITIES_FINAL)
    rels = read_csv(RELATIONS_FINAL)
    cand = read_csv(CANDIDATES)
    if not ents or not rels:
        raise RuntimeError("entities_final or relations_final empty")

    fieldnames = list(rels[0].keys())
    entity_set = {
        ((e.get("entity_name") or "").strip(), (e.get("entity_type") or "").strip())
        for e in ents
        if (e.get("entity_name") or "").strip() and (e.get("entity_type") or "").strip()
    }
    idx = {k: i for i, k in enumerate(entity_set)}
    deg = {k: 0 for k in entity_set}
    for r in rels:
        hk = ((r.get("head_name") or "").strip(), (r.get("head_type") or "").strip())
        tk = ((r.get("tail_name") or "").strip(), (r.get("tail_type") or "").strip())
        if hk in deg:
            deg[hk] += 1
        if tk in deg:
            deg[tk] += 1

    isolated = {k for k, d in deg.items() if d == 0}
    iso_ratio = len(isolated) / len(entity_set)
    if iso_ratio <= TARGET_ISO_RATIO:
        print("already_ok", iso_ratio)
        return

    existing = {rel_key(r) for r in rels}
    weak_now = sum(1 for r in rels if ((r.get("relation_type") or "").strip() in WEAK_TYPES))

    # 按五元组聚合候选，后续只保留置信度最高的一条
    grouped: dict[tuple[str, str, str, str, str], list[dict]] = defaultdict(list)
    for r in cand:
        k = (
            (r.get("head_name") or "").strip(),
            (r.get("head_type") or "").strip(),
            (r.get("relation_type") or "").strip(),
            (r.get("tail_name") or "").strip(),
            (r.get("tail_type") or "").strip(),
        )
        if all(k):
            grouped[k].append(r)

    # 优先选用能连接孤立节点的边（两端皆孤立优先于仅一端孤立）
    candidates_sorted = []
    for k, rows in grouped.items():
        if k in existing:
            continue
        h, ht, rt, t, tt = k
        hk = (h, ht)
        tk = (t, tt)
        if hk not in entity_set or tk not in entity_set:
            continue
        if hk not in isolated and tk not in isolated:
            continue
        best = max(rows, key=conf)
        if conf(best) < 0.65:
            continue
        evs = (best.get("evidence_sentences") or best.get("evidence_sentence") or "").strip()
        if not evidence_ok(evs):
            continue
        # 评分：双端孤立优先，其次置信度更高者优先
        score = (2 if (hk in isolated and tk in isolated) else 1, conf(best))
        candidates_sorted.append((score, k, best, evs))

    candidates_sorted.sort(key=lambda x: (x[0][0], x[0][1]), reverse=True)

    # 生成新关系编号 RFO_*
    next_idx = 1
    for r in rels:
        rid = (r.get("relation_id") or "").strip()
        if rid.startswith("RFO_"):
            try:
                next_idx = max(next_idx, int(rid.split("_", 1)[1]) + 1)
            except Exception:
                pass

    added = 0
    for _, k, best, evs in candidates_sorted:
        if len(rels) >= MAX_RELATIONS or added >= MAX_ADD:
            break
        h, ht, rt, t, tt = k
        hk = (h, ht)
        tk = (t, tt)
        if hk not in isolated and tk not in isolated:
            continue
        if rt in WEAK_TYPES and weak_now >= 260:
            continue

        row = {fn: "" for fn in fieldnames}
        row.update(
            {
                "relation_id": f"RFO_{next_idx:06d}",
                "head_name": h,
                "head_type": ht,
                "relation_type": rt,
                "tail_name": t,
                "tail_type": tt,
                "source_documents": (best.get("source_documents") or "").strip(),
                "pages": (best.get("pages") or "").strip(),
                "evidence_sentences": evs,
                "evidence_count": str((best.get("evidence_count") or "1")).strip() or "1",
                "extract_methods": (best.get("extract_methods") or "").strip() or "rule_pattern",
                "confidence": f"{conf(best):.2f}",
                "quality_score": "0.6500",
                "quality_level": "recovered",
                "recover_reason": "connect_isolated_entities",
                "review_status": "accepted",
            }
        )
        rels.append(row)
        existing.add(k)
        next_idx += 1
        added += 1
        if rt in WEAK_TYPES:
            weak_now += 1

        # 更新孤立集合（已连边端点移出）
        if hk in isolated:
            isolated.remove(hk)
        if tk in isolated:
            isolated.remove(tk)
        if len(isolated) / len(entity_set) <= TARGET_ISO_RATIO:
            break

    write_csv(RELATIONS_FINAL, fieldnames, rels)
    print("added_relations:", added)
    print("relations_final:", len(rels))
    print("isolated_remaining:", len(isolated))
    print("isolated_ratio:", len(isolated) / len(entity_set))


if __name__ == "__main__":
    main()

