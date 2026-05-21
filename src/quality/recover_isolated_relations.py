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

WEAK_TYPES = {"is_a", "belongs_to", "compared_with", "has_trend"}


def read_csv(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def pair_distance(a_start: int, a_end: int, b_start: int, b_end: int) -> int:
    if a_start <= b_start:
        return max(0, b_start - a_end)
    return max(0, a_start - b_end)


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


def confidence_for_candidate(has_trigger: bool, distance: int) -> float:
    if has_trigger and distance <= 10:
        return 0.78
    if has_trigger:
        return 0.72
    if distance <= 4:
        return 0.67
    return 0.0


def main() -> None:
    entities = read_csv(ENTITIES_FINAL)
    relations = read_csv(RELATIONS_FINAL)
    norm_entities = read_csv(ENTITIES_NORMALIZED)
    sentence_map = {
        row["sentence_id"]: row
        for row in read_csv(SENTENCES_PATH)
    }
    patterns = (yaml.safe_load(PATTERNS_PATH.read_text(encoding="utf-8")) or {}).get("patterns", [])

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

    by_sentence: dict[str, list[tuple[tuple[str, str], int, int]]] = defaultdict(list)
    for row in norm_entities:
        key = (
            (row.get("canonical_name") or row.get("normalized_name") or row.get("entity_name") or "").strip(),
            (row.get("entity_type") or "").strip(),
        )
        if key not in final_keys:
            continue
        try:
            start = int(row.get("start_pos") or 0)
            end = int(row.get("end_pos") or start)
        except Exception:
            start, end = 0, 0
        by_sentence[row["sentence_id"]].append((key, start, end))

    existing_rel_keys = {
        (
            (r.get("head_name") or "").strip(),
            (r.get("head_type") or "").strip(),
            (r.get("relation_type") or "").strip(),
            (r.get("tail_name") or "").strip(),
            (r.get("tail_type") or "").strip(),
        )
        for r in relations
    }

    # 每个孤立实体至多保留一条较保守的回补边
    best_by_iso: dict[tuple[str, str], tuple[float, dict]] = {}
    for sid, items in by_sentence.items():
        sentence = (sentence_map.get(sid, {}) or {}).get("sentence", "").strip()
        if not sentence or len(items) < 2:
            continue
        uniq: list[tuple[tuple[str, str], int, int]] = []
        seen = set()
        for item in items:
            if item[0] in seen:
                continue
            seen.add(item[0])
            uniq.append(item)

        for i in range(len(uniq)):
            for j in range(len(uniq)):
                if i == j:
                    continue
                hk, hs, he = uniq[i]
                tk, ts, te = uniq[j]
                if hk not in isolated:
                    continue
                if tk == hk:
                    continue

                distance = pair_distance(hs, he, ts, te)
                for p in patterns:
                    rt = p["relation_type"]
                    if hk[1] not in p["head_types"] or tk[1] not in p["tail_types"]:
                        continue
                    max_distance = p.get("max_distance")
                    limit = 9999 if max_distance in (None, "", "None") else int(max_distance)
                    if distance > min(limit, 12):
                        continue

                    has_trigger = any(t and t in sentence for t in p["trigger_words"])
                    # 弱语义关系类型须命中模板触发词
                    if rt in WEAK_TYPES and not has_trigger:
                        continue

                    conf = confidence_for_candidate(has_trigger, distance)
                    if conf < 0.65:
                        continue

                    rel_key = (hk[0], hk[1], rt, tk[0], tk[1])
                    if rel_key in existing_rel_keys:
                        continue

                    candidate = {
                        "head_name": hk[0],
                        "head_type": hk[1],
                        "relation_type": rt,
                        "tail_name": tk[0],
                        "tail_type": tk[1],
                        "source_documents": (sentence_map.get(sid, {}) or {}).get("doc_id", "").strip(),
                        "pages": (sentence_map.get(sid, {}) or {}).get("page", "").strip(),
                        "evidence_sentences": sentence,
                        "evidence_count": "1",
                        "extract_methods": "sentence_level_recovery",
                        "confidence": f"{conf:.2f}",
                        "quality_score": "0.6500",
                        "quality_level": "recovered",
                        "recover_reason": "isolated_sentence_recovery",
                        "review_status": "accepted",
                    }
                    score = conf + (0.02 if has_trigger else 0.0) - (distance * 0.001)
                    prev = best_by_iso.get(hk)
                    if prev is None or score > prev[0]:
                        best_by_iso[hk] = (score, candidate)

    if not best_by_iso:
        print("added: 0")
        print("isolated_covered: 0")
        return

    fieldnames = list(relations[0].keys())
    rid = next_relation_id(relations)
    additions = []
    covered = set()
    for iso_key, (_, row) in best_by_iso.items():
        if iso_key in covered:
            continue
        out = {fn: "" for fn in fieldnames}
        out.update(row)
        out["relation_id"] = f"RFO_{rid:06d}"
        rid += 1
        additions.append(out)
        covered.add(iso_key)

    write_csv(RELATIONS_FINAL, fieldnames, relations + additions)
    print(f"added: {len(additions)}")
    print(f"isolated_covered: {len(covered)}")


if __name__ == "__main__":
    main()

