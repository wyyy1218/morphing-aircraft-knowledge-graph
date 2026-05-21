from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT_DIR / "outputs"

ENTITIES_FINAL = OUTPUT_DIR / "entities_final.csv"
RELATIONS_FINAL = OUTPUT_DIR / "relations_final.csv"

TARGET_ISO_RATIO = 0.28
TARGET_MIN_ENTITIES = 750

# 各类型最低保留量，避免剪枝后类型覆盖塌缩
TYPE_MIN_KEEP = {
    "AerodynamicLayout": 50,
    "StructuralPart": 80,
    "MorphingMechanism": 35,
    "PerformanceMetric": 80,
    "FlightCondition": 40,
    "AircraftScheme": 50,
    "ConstraintRisk": 45,
    "ActuationMethod": 25,
    "ControlMethod": 40,
    "ValidationMethod": 20,
    "MorphingMode": 40,
    "MissionScenario": 8,
    "Evidence": 2,
}

QUALITY_PRIORITY = {
    "recovered": 0,
    "evidence_supported": 1,
    "core": 2,
}


def read_csv(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def calc_degree(entity_keys: list[tuple[str, str]], relations: list[dict]) -> dict[tuple[str, str], int]:
    degree = {k: 0 for k in entity_keys}
    for r in relations:
        hk = ((r.get("head_name") or "").strip(), (r.get("head_type") or "").strip())
        tk = ((r.get("tail_name") or "").strip(), (r.get("tail_type") or "").strip())
        if hk in degree:
            degree[hk] += 1
        if tk in degree:
            degree[tk] += 1
    return degree


def main() -> None:
    entities = read_csv(ENTITIES_FINAL)
    relations = read_csv(RELATIONS_FINAL)
    if not entities:
        raise RuntimeError("entities_final.csv empty")

    fieldnames = list(entities[0].keys())
    keys = [((e.get("entity_name") or "").strip(), (e.get("entity_type") or "").strip()) for e in entities]
    meta = {k: e for k, e in zip(keys, entities)}
    degree = calc_degree(keys, relations)
    isolated = [meta[k] for k, v in degree.items() if v == 0]

    total_counts = Counter((e.get("entity_type") or "").strip() for e in entities)
    iso_count = len(isolated)
    total = len(entities)

    def current_ratio(remove_n: int) -> float:
        remain_total = total - remove_n
        remain_iso = iso_count - remove_n
        return (remain_iso / remain_total) if remain_total else 0.0

    # 先处理价值较低、较易判为噪声的孤立实体
    candidates = []
    for e in isolated:
        et = (e.get("entity_type") or "").strip()
        ql = (e.get("quality_level") or "").strip()
        try:
            mention_count = int(e.get("mention_count") or 0)
        except Exception:
            mention_count = 0
        try:
            degree_val = int(e.get("degree") or 0)
        except Exception:
            degree_val = 0
        candidates.append(
            (
                QUALITY_PRIORITY.get(ql, 9),
                mention_count,
                degree_val,
                len((e.get("entity_name") or "").strip()),
                et,
                (e.get("entity_name") or "").strip(),
                e,
            )
        )
    candidates.sort()

    removed_keys = set()
    removed_rows = []
    kept_by_type = Counter(total_counts)
    removed = 0
    for _, _, _, _, et, _, e in candidates:
        if current_ratio(removed) <= TARGET_ISO_RATIO:
            break
        if total - removed - 1 < TARGET_MIN_ENTITIES:
            break
        min_keep = TYPE_MIN_KEEP.get(et, 1)
        if kept_by_type[et] - 1 < min_keep:
            continue
        key = ((e.get("entity_name") or "").strip(), (e.get("entity_type") or "").strip())
        removed_keys.add(key)
        removed_rows.append(e)
        kept_by_type[et] -= 1
        removed += 1

    kept_entities = []
    for e in entities:
        key = ((e.get("entity_name") or "").strip(), (e.get("entity_type") or "").strip())
        if key in removed_keys:
            continue
        kept_entities.append(e)

    kept_keys = [((e.get("entity_name") or "").strip(), (e.get("entity_type") or "").strip()) for e in kept_entities]
    new_degree = calc_degree(kept_keys, relations)
    for e in kept_entities:
        key = ((e.get("entity_name") or "").strip(), (e.get("entity_type") or "").strip())
        e["degree"] = str(new_degree.get(key, 0))

    write_csv(ENTITIES_FINAL, fieldnames, kept_entities)
    final_iso = sum(1 for v in new_degree.values() if v == 0)
    final_total = len(kept_entities)
    print(f"removed: {removed}")
    print(f"entities_after: {final_total}")
    print(f"isolated_after: {final_iso}")
    print(f"isolated_ratio_after: {final_iso/final_total if final_total else 0.0:.6f}")


if __name__ == "__main__":
    main()

