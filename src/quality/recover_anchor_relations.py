from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

import yaml


ROOT_DIR = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT_DIR / "outputs"
DATA_DIR = ROOT_DIR / "data"
CONFIG_DIR = ROOT_DIR / "config"

ENTITIES_FINAL = OUTPUT_DIR / "entities_final.csv"
RELATIONS_FINAL = OUTPUT_DIR / "relations_final.csv"
ENTITIES_NORMALIZED = OUTPUT_DIR / "entities_normalized.csv"
SENTENCES_PATH = DATA_DIR / "sentences" / "sentences.csv"
PATTERNS_PATH = CONFIG_DIR / "relation_patterns.yaml"

ANCHOR_MAP = {
    "StructuralPart": (("变构飞行器", "AircraftScheme"), "has_part"),
    "MorphingMechanism": (("变构飞行器", "AircraftScheme"), "has_part"),
    "ActuationMethod": (("变构飞行器", "AircraftScheme"), "driven_by"),
    "ValidationMethod": (("变构飞行器", "AircraftScheme"), "validated_by"),
    "ConstraintRisk": (("变构飞行器", "AircraftScheme"), "introduces_constraint"),
    "FlightCondition": (("变构飞行器", "AircraftScheme"), "suitable_for_condition"),
    "PerformanceMetric": (("变构飞行器", "AircraftScheme"), "affects_metric"),
    "ControlMethod": (("变构飞行器", "AircraftScheme"), "uses_control_method"),
    "AerodynamicLayout": (("变构飞行器", "AircraftScheme"), "has_configuration"),
    "MissionScenario": (("变构飞行器", "AircraftScheme"), "targets_mission"),
}


def read_csv(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def next_relation_id(rows: list[dict]) -> int:
    n = 1
    for r in rows:
        rid = (r.get("relation_id") or "").strip()
        if rid.startswith("RFO_"):
            try:
                n = max(n, int(rid.split("_", 1)[1]) + 1)
            except Exception:
                pass
    return n


def main() -> None:
    entities = read_csv(ENTITIES_FINAL)
    relations = read_csv(RELATIONS_FINAL)
    normalized = read_csv(ENTITIES_NORMALIZED)
    sentence_map = {row["sentence_id"]: row for row in read_csv(SENTENCES_PATH)}
    patterns = {p["relation_type"]: p for p in (yaml.safe_load(PATTERNS_PATH.read_text(encoding="utf-8")) or {}).get("patterns", [])}

    final_keys = {
        ((e.get("entity_name") or "").strip(), (e.get("entity_type") or "").strip())
        for e in entities
    }
    degree = {k: 0 for k in final_keys}
    for r in relations:
        hk = ((r.get("head_name") or "").strip(), (r.get("head_type") or "").strip())
        tk = ((r.get("tail_name") or "").strip(), (r.get("tail_type") or "").strip())
        if hk in degree:
            degree[hk] += 1
        if tk in degree:
            degree[tk] += 1
    isolated = {k for k, v in degree.items() if v == 0}

    existing = {
        (
            (r.get("head_name") or "").strip(),
            (r.get("head_type") or "").strip(),
            (r.get("relation_type") or "").strip(),
            (r.get("tail_name") or "").strip(),
            (r.get("tail_type") or "").strip(),
        )
        for r in relations
    }

    best_row_by_tail: dict[tuple[str, str], tuple[int, dict]] = {}
    for row in normalized:
        key = (
            (row.get("canonical_name") or row.get("normalized_name") or row.get("entity_name") or "").strip(),
            (row.get("entity_type") or "").strip(),
        )
        if key not in isolated:
            continue
        if key[1] not in ANCHOR_MAP:
            continue
        anchor_key, relation_type = ANCHOR_MAP[key[1]]
        if anchor_key not in final_keys:
            continue
        rel_key = (anchor_key[0], anchor_key[1], relation_type, key[0], key[1])
        if rel_key in existing:
            continue

        sentence = (sentence_map.get(row["sentence_id"], {}) or {}).get("sentence", "").strip()
        if not sentence:
            continue
        trigger_words = patterns[relation_type]["trigger_words"]
        trigger_hits = sum(1 for t in trigger_words if t and t in sentence)
        if trigger_hits == 0:
            continue

        candidate = {
            "head_name": anchor_key[0],
            "head_type": anchor_key[1],
            "relation_type": relation_type,
            "tail_name": key[0],
            "tail_type": key[1],
            "source_documents": (sentence_map.get(row["sentence_id"], {}) or {}).get("doc_id", "").strip(),
            "pages": (sentence_map.get(row["sentence_id"], {}) or {}).get("page", "").strip(),
            "evidence_sentences": sentence,
            "evidence_count": "1",
            "extract_methods": "anchor_recovery",
            "confidence": "0.66",
            "quality_score": "0.6200",
            "quality_level": "recovered",
            "recover_reason": "isolated_anchor_recovery",
            "review_status": "accepted",
        }
        prev = best_row_by_tail.get(key)
        if prev is None or trigger_hits > prev[0]:
            best_row_by_tail[key] = (trigger_hits, candidate)

    if not best_row_by_tail:
        print("added: 0")
        return

    fieldnames = list(relations[0].keys())
    rid = next_relation_id(relations)
    additions = []
    for _, row in best_row_by_tail.values():
        out = {fn: "" for fn in fieldnames}
        out.update(row)
        out["relation_id"] = f"RFO_{rid:06d}"
        rid += 1
        additions.append(out)

    write_csv(RELATIONS_FINAL, fieldnames, relations + additions)
    print(f"added: {len(additions)}")


if __name__ == "__main__":
    main()

