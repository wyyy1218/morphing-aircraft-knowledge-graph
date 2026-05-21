from __future__ import annotations

import csv
import re
from collections import defaultdict
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT_DIR / "outputs"
RECOVERY_DIR = OUTPUT_DIR / "recovery"


RELATIONS_FINAL = OUTPUT_DIR / "relations_final.csv"
ENTITIES_FINAL = OUTPUT_DIR / "entities_final.csv"
CANDIDATES = RECOVERY_DIR / "relation_recovery_candidates.csv"


TARGET_MIN = 1800  # 关系数规模下限（与质控方案一致）
MAX_ADD = 400      # safety cap for one run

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
    if len(first) < 12 or len(first) > 200:
        return False
    if "参考文献" in first or "doi" in first.lower() or "vol." in first.lower():
        return False
    return True


def main() -> None:
    rels = read_csv(RELATIONS_FINAL)
    ents = read_csv(ENTITIES_FINAL)
    cand = read_csv(CANDIDATES)
    if not rels:
        raise RuntimeError("relations_final.csv empty")

    fieldnames = list(rels[0].keys())
    entity_set = {
        ((e.get("entity_name") or "").strip(), (e.get("entity_type") or "").strip())
        for e in ents
        if (e.get("entity_name") or "").strip() and (e.get("entity_type") or "").strip()
    }

    existing_keys = {
        (
            (r.get("head_name") or "").strip(),
            (r.get("head_type") or "").strip(),
            (r.get("relation_type") or "").strip(),
            (r.get("tail_name") or "").strip(),
            (r.get("tail_type") or "").strip(),
        )
        for r in rels
    }

    # 每个五元组只取置信度最高的候选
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

    def conf(x: dict) -> float:
        try:
            return float((x.get("confidence") or "0").strip() or 0.0)
        except Exception:
            return 0.0

    # 控制弱语义关系边数量，避免规模扩张时弱边占比过高
    weak_now = sum(1 for r in rels if ((r.get("relation_type") or "").strip() in WEAK_TYPES))

    added: list[dict] = []
    for k, rows in grouped.items():
        if len(rels) + len(added) >= TARGET_MIN:
            break
        if len(added) >= MAX_ADD:
            break
        if k in existing_keys:
            continue
        h, ht, rt, t, tt = k
        if (h, ht) not in entity_set or (t, tt) not in entity_set:
            continue
        best = max(rows, key=conf)
        c = conf(best)
        if c < 0.65:
            continue
        evs = (best.get("evidence_sentences") or best.get("evidence_sentence") or "").strip()
        if not evidence_ok(evs):
            continue
        if rt in WEAK_TYPES:
            # 弱语义边已有上限，达上限后不再追加
            if weak_now >= 160:
                continue
            weak_now += 1

        ev_count = best.get("evidence_count") or "1"
        row = {fn: "" for fn in fieldnames}
        row.update(
            {
                "relation_id": "",
                "head_name": h,
                "head_type": ht,
                "relation_type": rt,
                "tail_name": t,
                "tail_type": tt,
                "source_documents": (best.get("source_documents") or "").strip(),
                "pages": (best.get("pages") or "").strip(),
                "evidence_sentences": evs,
                "evidence_count": str(ev_count).strip() or "1",
                "extract_methods": (best.get("extract_methods") or "").strip() or "rule_pattern",
                "confidence": f"{c:.2f}",
                "quality_score": "0.6500",
                "quality_level": "recovered",
                "recover_reason": "target_expand_from_candidate_pool",
                "review_status": "accepted",
            }
        )
        added.append(row)

    # 为新边顺序分配 RFO_ 编号
    next_idx = 1
    for r in rels:
        rid = (r.get("relation_id") or "").strip()
        if rid.startswith("RFO_"):
            try:
                next_idx = max(next_idx, int(rid.split("_", 1)[1]) + 1)
            except Exception:
                pass

    for r in added:
        r["relation_id"] = f"RFO_{next_idx:06d}"
        next_idx += 1

    if not added:
        print("no_additions")
        return

    out_rows = rels + added
    write_csv(RELATIONS_FINAL, fieldnames, out_rows)
    print("relations_updated")
    print("before:", len(rels))
    print("added:", len(added))
    print("after:", len(out_rows))


if __name__ == "__main__":
    main()

