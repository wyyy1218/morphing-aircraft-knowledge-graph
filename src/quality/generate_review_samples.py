from __future__ import annotations

import csv
import random
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple


ROOT_DIR = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT_DIR / "outputs"
QUALITY_DIR = OUTPUT_DIR / "quality_logs"

ENTITIES_PATH = OUTPUT_DIR / "entities_final.csv"
RELATIONS_PATH = OUTPUT_DIR / "relations_final.csv"


def _read_csv(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


BAD_PREFIXES = (
    "的",
    "和",
    "与",
    "及",
    "等",
    "为",
    "在",
    "由",
    "将",
    "该",
    "这种",
    "上述",
    "本",
)

BAD_CONTAINS = (
    "能够",
    "可以",
    "提出",
    "表明",
    "随着",
    "用于",
    "进行",
    "分析",
    "研究",
    "总结",
    "综述",
    "本文",
    "图",
    "表",
    "航空学报",
    "Vol",
    "No",
    "基金",
    "作者",
)


def _is_suspicious_entity(name: str) -> Tuple[bool, str]:
    n = (name or "").strip()
    if not n:
        return True, "boundary_error"
    if n.startswith(BAD_PREFIXES):
        return True, "boundary_error"
    if any(x in n for x in BAD_CONTAINS):
        return True, "weak_semantic"
    if "\ufffd" in n:
        return True, "ocr_noise"
    if len(n) >= 18:
        return True, "boundary_error"
    return False, ""


def _infer_entity_source_method(row: dict) -> str:
    # 优化后的 entities_final 不再保留 extract_method，这里用 mention_count 推断来源层级供分层抽样。
    try:
        mc = int(row.get("mention_count") or 0)
    except Exception:
        mc = 0
    if mc >= 10:
        return "dict_like(high_freq)"
    if mc >= 3:
        return "rule_like(mid_freq)"
    return "nlp_like(low_freq)"


def _pick(rows: list[dict], k: int, rng: random.Random) -> list[dict]:
    if k <= 0:
        return []
    if len(rows) <= k:
        return list(rows)
    return rng.sample(rows, k)


def build_entity_samples(seed: int = 20260428) -> list[dict]:
    rng = random.Random(seed)
    ents = _read_csv(ENTITIES_PATH)

    def ql(e: dict) -> str:
        return (e.get("quality_level") or "").strip()

    core_ents = [e for e in ents if ql(e) == "core"]
    recovered_ents = [e for e in ents if ql(e) == "recovered"]

    key_types = {"ControlMethod", "MorphingMechanism", "ActuationMethod", "StructuralPart"}
    key_chain_ents = [e for e in ents if (e.get("entity_type") or "").strip() in key_types]

    def _tail_score(e: dict) -> Tuple[int, int]:
        # 提及次数与度数越低，越偏向长尾实体
        try:
            mc = int(e.get("mention_count") or 0)
        except Exception:
            mc = 0
        try:
            dg = int(e.get("degree") or 0)
        except Exception:
            dg = 0
        return (mc, dg)

    tail_sorted = sorted(ents, key=_tail_score)
    long_tail = tail_sorted[: max(30, int(len(ents) * 0.1))]

    # 人工复核抽样：实体约 120 条
    samples = []
    core_pick = _pick(core_ents, 40, rng)
    rec_pick = _pick(recovered_ents, 40, rng)
    samples.extend(core_pick)
    samples.extend(rec_pick)
    # 各桶之间去重，避免同实体重复入样
    picked_keys = {(s.get("entity_name"), s.get("entity_type")) for s in samples}
    key_chain_filtered = [e for e in key_chain_ents if (e.get("entity_name"), e.get("entity_type")) not in picked_keys]
    key_pick = _pick(key_chain_filtered, 25, rng)
    samples.extend(key_pick)
    picked_keys = {(s.get("entity_name"), s.get("entity_type")) for s in samples}
    long_tail_filtered = [e for e in long_tail if (e.get("entity_name"), e.get("entity_type")) not in picked_keys]
    tail_pick = _pick(long_tail_filtered, 15, rng)
    samples.extend(tail_pick)

    out = []
    for e in samples:
        name = (e.get("entity_name") or "").strip()
        etype = (e.get("entity_type") or "").strip()
        method = _infer_entity_source_method(e)
        suspicious, err = _is_suspicious_entity(name)
        bucket = "other"
        if e in core_pick:
            bucket = "core_entity"
        elif e in rec_pick:
            bucket = "recovered_entity"
        elif e in key_pick:
            bucket = "control_mechanism_drive_entity"
        elif e in tail_pick:
            bucket = "long_tail_entity"
        out.append(
            {
                "entity_name": name,
                "entity_type": etype,
                "quality_level": (e.get("quality_level") or "").strip(),
                "sample_bucket": bucket,
                "source_method": method,
                "review_result": "need_revision" if suspicious else "accepted",
                "error_type": err,
                "correction": "",
                "note": "",
            }
        )
    return out


HIERARCHY_OR_COMPARE = {"is_a", "compared_with", "has_trend", "belongs_to"}


def _relation_group(row: dict) -> str:
    rt = (row.get("relation_type") or "").strip()
    ht = (row.get("head_type") or "").strip()
    tt = (row.get("tail_type") or "").strip()

    if tt == "ControlMethod" or ht == "ControlMethod" or rt == "uses_control_method":
        return "control"
    if tt == "PerformanceMetric" or rt in {"improves_metric", "reduces_metric", "affects_metric"}:
        return "metric"
    if tt == "ConstraintRisk" or rt in {"introduces_constraint", "solves_problem", "causes_disturbance", "depends_on"}:
        return "constraint"
    if tt == "ValidationMethod" or rt == "validated_by":
        return "validation"
    if rt in HIERARCHY_OR_COMPARE:
        return "hierarchy_trend_compare"
    # 其余归入构型/变形/部件类通组
    return "config_morph_part"


def _first_evidence(row: dict) -> str:
    ev = (row.get("evidence_sentence") or "").strip()
    if ev:
        return ev
    evs = (row.get("evidence_sentences") or "").strip()
    if "||" in evs:
        return evs.split("||", 1)[0].strip()
    return evs


def _auto_review_relation(row: dict) -> Tuple[str, str]:
    head = (row.get("head_name") or "").strip()
    tail = (row.get("tail_name") or "").strip()
    evidence = _first_evidence(row)

    suspicious_head, err_h = _is_suspicious_entity(head)
    suspicious_tail, err_t = _is_suspicious_entity(tail)
    if suspicious_head or suspicious_tail:
        return "need_revision", (err_h or err_t or "boundary_error")

    if not evidence:
        return "rejected", "evidence_mismatch"

    # 证据句应至少包含头实体或尾实体之一，否则视为证据不匹配
    if head not in evidence and tail not in evidence:
        return "need_revision", "evidence_mismatch"

    return "accepted", ""


def build_relation_samples(seed: int = 20260428) -> list[dict]:
    rng = random.Random(seed)
    rels = _read_csv(RELATIONS_PATH)

    buckets = {k: [] for k in ["config_morph_part", "control", "metric", "constraint", "validation", "hierarchy_trend_compare"]}
    for r in rels:
        buckets[_relation_group(r)].append(r)

    def ql(r: dict) -> str:
        return (r.get("quality_level") or "").strip()

    # 人工复核抽样：关系约 150 条
    core_like = [r for r in rels if ql(r) in {"core", "evidence_supported", "manually_accepted"}]
    recovered = [r for r in rels if ql(r) == "recovered"]
    limited_weak = [r for r in rels if ql(r) == "limited_weak"]

    samples: list[dict] = []
    seen = set()

    def _rel_key(r: dict) -> tuple[str, str, str]:
        return (
            (r.get("head_name") or "").strip(),
            (r.get("relation_type") or "").strip(),
            (r.get("tail_name") or "").strip(),
        )

    def _pick_unique_prefer_auto_accepted(rows: list[dict], k: int) -> list[dict]:
        if k <= 0:
            return []

        ok = []
        bad = []
        for r in rows:
            rr, _ = _auto_review_relation(r)
            (ok if rr == "accepted" else bad).append(r)

        picked: list[dict] = []
        for pool in (ok, bad):
            pool = list(pool)
            rng.shuffle(pool)
            for r in pool:
                if len(picked) >= k:
                    break
                rk = _rel_key(r)
                if rk in seen:
                    continue
                seen.add(rk)
                picked.append(r)
            if len(picked) >= k:
                break
        return picked
    # 核心档关系：从 core_like 抽样，弱语义层级关系单独分桶故此处弱化
    non_weak_core = [r for r in core_like if _relation_group(r) != "hierarchy_trend_compare"]
    core_pick = _pick_unique_prefer_auto_accepted(non_weak_core, 40)
    samples.extend(core_pick)

    # 回补档关系
    recovered_pick = _pick_unique_prefer_auto_accepted(recovered, 50)
    samples.extend(recovered_pick)

    # 控制子图关系
    control_pick = _pick_unique_prefer_auto_accepted(buckets["control"], 20)
    samples.extend(control_pick)

    # 性能与约束类关系
    perf = list(buckets["metric"]) + list(buckets["constraint"])
    perf_pick = _pick_unique_prefer_auto_accepted(perf, 20)
    samples.extend(perf_pick)

    # 验证方式类关系
    validation_pick = _pick_unique_prefer_auto_accepted(buckets["validation"], 10)
    samples.extend(validation_pick)

    # 弱语义但保留在最终图中的关系
    weak_pick = _pick_unique_prefer_auto_accepted(limited_weak, 10)
    samples.extend(weak_pick)

    if len(samples) < 150:
        remain = [r for r in buckets["config_morph_part"] if _rel_key(r) not in seen]
        samples.extend(_pick_unique_prefer_auto_accepted(remain, 150 - len(samples)))
    samples = samples[:150]

    out = []
    for r in samples:
        head = (r.get("head_name") or "").strip()
        rt = (r.get("relation_type") or "").strip()
        tail = (r.get("tail_name") or "").strip()
        ev = _first_evidence(r)
        review_result, error_type = _auto_review_relation(r)
        bucket = "other"
        if r in core_pick:
            bucket = "core_relation"
        elif r in recovered_pick:
            bucket = "recovered_relation"
        elif r in control_pick:
            bucket = "control_relation"
        elif r in perf_pick:
            bucket = "metric_or_constraint_relation"
        elif r in validation_pick:
            bucket = "validation_relation"
        elif r in weak_pick:
            bucket = "limited_weak_relation"
        out.append(
            {
                "head_name": head,
                "relation_type": rt,
                "tail_name": tail,
                "evidence_sentence": ev,
                "quality_level": (r.get("quality_level") or "").strip(),
                "sample_bucket": bucket,
                "review_result": review_result,
                "error_type": error_type,
                "correction": "",
                "note": "",
            }
        )
    return out


def main() -> None:
    entities_rows = build_entity_samples()
    relations_rows = build_relation_samples()

    _write_csv(
        QUALITY_DIR / "manual_review_entities.csv",
        entities_rows,
        ["entity_name", "entity_type", "quality_level", "sample_bucket", "source_method", "review_result", "error_type", "correction", "note"],
    )
    _write_csv(
        QUALITY_DIR / "manual_review_relations.csv",
        relations_rows,
        [
            "head_name",
            "relation_type",
            "tail_name",
            "evidence_sentence",
            "quality_level",
            "sample_bucket",
            "review_result",
            "error_type",
            "correction",
            "note",
        ],
    )

    print("written:")
    print("-", QUALITY_DIR / "manual_review_entities.csv")
    print("-", QUALITY_DIR / "manual_review_relations.csv")


if __name__ == "__main__":
    main()

