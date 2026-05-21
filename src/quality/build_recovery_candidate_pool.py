from __future__ import annotations

import csv
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "outputs"
RECOVERY = OUT / "recovery"
QLOG = OUT / "quality_logs"


PRIORITY_ENTITY_TYPES = {
    "ControlMethod",
    "MorphingMechanism",
    "ActuationMethod",
    "FlightCondition",
    "MissionScenario",
    "ConstraintRisk",
    "ValidationMethod",
}
PRIORITY_REL_TYPES = {
    "has_part",
    "adopts_morphing_mode",
    "has_configuration",
    "transforms_to",
    "based_on_mechanism",
    "driven_by",
    "uses_control_method",
    "suitable_for_condition",
    "targets_mission",
    "improves_metric",
    "reduces_metric",
    "affects_metric",
    "introduces_constraint",
    "solves_problem",
    "causes_disturbance",
    "validated_by",
    "depends_on",
}
LIMITED_REL_TYPES = {"is_a", "belongs_to", "compared_with", "has_trend"}


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def clean_set(values: list[str]) -> set[str]:
    return {v.strip() for v in values if (v or "").strip()}


def compile_banned_fragments() -> list[str]:
    raw = [
        "能够*",
        "*进行了*",
        "*开展了*",
        "*显示了*",
        "*提出了*",
        "*需要来*",
        "*持续提供*",
        "航空学报*",
        "*提高飞行器",
        "*实现飞行器",
        "*开展气动外形",
    ]
    return [x.replace("*", "").strip() for x in raw if x.strip()]


def has_banned_fragment(name: str, banned: list[str]) -> str | None:
    text = (name or "").strip()
    for frag in banned:
        if frag and frag in text:
            return frag
    return None


def has_verb_fragment(text: str) -> bool:
    bad = ["能够", "进行", "开展", "显示", "提出", "需要", "持续提供", "实现", "提高"]
    t = (text or "").strip()
    return any(x in t for x in bad)


def rel_evidence(row: dict) -> str:
    ev = (row.get("evidence_sentence") or "").strip()
    if ev:
        return ev
    evs = (row.get("evidence_sentences") or "").strip()
    if not evs:
        return ""
    return re.split(r"\s*\|\|\s*", evs, maxsplit=1)[0].strip()


def infer_entity_mentions(entities_raw: list[dict], entities_final: list[dict]) -> dict[tuple[str, str], int]:
    c: Counter[tuple[str, str]] = Counter()
    for r in entities_raw:
        k = ((r.get("entity_name") or "").strip(), (r.get("entity_type") or "").strip())
        if k[0] and k[1]:
            c[k] += 1
    for r in entities_final:
        k = ((r.get("entity_name") or "").strip(), (r.get("entity_type") or "").strip())
        if not k[0] or not k[1]:
            continue
        try:
            mc = int((r.get("mention_count") or "0").strip() or 0)
        except ValueError:
            mc = 0
        c[k] = max(c.get(k, 0), mc)
    return dict(c)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")

    entities_raw = read_csv(OUT / "entities_raw.csv")
    entities_normalized = read_csv(OUT / "entities_normalized.csv")
    entities_final = read_csv(OUT / "entities_final.csv")
    relations_raw = read_csv(OUT / "relations_raw.csv")
    entity_removed = read_csv(QLOG / "entity_removed.csv")
    entity_removed_round2 = read_csv(QLOG / "entity_removed_round2.csv")
    relation_removed = read_csv(QLOG / "relation_removed.csv")  # optional
    entity_gold = read_csv(ROOT / "annotation" / "entity_gold.csv")
    relation_gold = read_csv(ROOT / "annotation" / "relation_gold.csv")
    domain_terms = read_csv(ROOT / "data" / "dictionaries" / "domain_terms.csv")

    final_entity_set = {
        ((r.get("entity_name") or "").strip(), (r.get("entity_type") or "").strip())
        for r in entities_final
        if (r.get("entity_name") or "").strip() and (r.get("entity_type") or "").strip()
    }
    mention_map = infer_entity_mentions(entities_raw, entities_final)
    banned = compile_banned_fragments()

    domain_entity_set = {
        ((r.get("term") or "").strip(), (r.get("entity_type") or "").strip())
        for r in domain_terms
        if (r.get("term") or "").strip() and (r.get("entity_type") or "").strip()
    }
    gold_entity_set = {
        ((r.get("entity_name") or "").strip(), (r.get("entity_type") or "").strip())
        for r in entity_gold
        if (r.get("entity_name") or "").strip() and (r.get("entity_type") or "").strip()
    }

    # 原始关系中各实体端点出现频次
    endpoint_freq: Counter[tuple[str, str]] = Counter()
    grouped_rel: dict[tuple[str, str, str, str, str], list[dict]] = defaultdict(list)
    for rr in relations_raw:
        h = ((rr.get("head_name") or "").strip(), (rr.get("head_type") or "").strip())
        t = ((rr.get("tail_name") or "").strip(), (rr.get("tail_type") or "").strip())
        if h[0] and h[1]:
            endpoint_freq[h] += 1
        if t[0] and t[1]:
            endpoint_freq[t] += 1
        key = (h[0], h[1], (rr.get("relation_type") or "").strip(), t[0], t[1])
        grouped_rel[key].append(rr)

    # 实体候选主要来自删除清单与金标、词典相对最终表的差集
    removed_candidates: dict[tuple[str, str], dict] = {}
    for row in [*entity_removed, *entity_removed_round2]:
        k = ((row.get("entity_name") or "").strip(), (row.get("entity_type") or "").strip())
        if not k[0] or not k[1] or k in final_entity_set:
            continue
        removed_candidates[k] = row

    # 归一化表中属于词典或金标但未进入最终实体表的端点
    norm_seen: set[tuple[str, str]] = set()
    for r in entities_normalized:
        k = ((r.get("canonical_name") or r.get("entity_name") or "").strip(), (r.get("entity_type") or "").strip())
        if not k[0] or not k[1]:
            continue
        if k in final_entity_set:
            continue
        if k in domain_entity_set or k in gold_entity_set:
            norm_seen.add(k)

    for k in norm_seen:
        removed_candidates.setdefault(
            k,
            {"entity_name": k[0], "entity_type": k[1], "reason": "missed_in_final_but_in_domain_or_gold"},
        )

    entity_rows: list[dict] = []
    for (name, etype), src in removed_candidates.items():
        hit = has_banned_fragment(name, banned)
        if hit:
            continue
        mcnt = int(mention_map.get((name, etype), 0))
        endpoint_cnt = int(endpoint_freq.get((name, etype), 0))
        in_domain = (name, etype) in domain_entity_set
        in_gold = (name, etype) in gold_entity_set
        is_priority_type = etype in PRIORITY_ENTITY_TYPES

        keep = False
        reasons: list[str] = []
        if in_domain:
            keep = True
            reasons.append("in_domain_terms")
        if in_gold:
            keep = True
            reasons.append("in_entity_gold")
        if mcnt >= 2 and not has_verb_fragment(name):
            keep = True
            reasons.append("mention_ge_2_and_not_verb_fragment")
        if endpoint_cnt >= 1:
            keep = True
            reasons.append("can_connect_raw_relations")
        if is_priority_type:
            keep = True
            reasons.append("priority_entity_type")

        if not keep:
            continue
        entity_rows.append(
            {
                "entity_name": name,
                "entity_type": etype,
                "mention_count": str(mcnt),
                "endpoint_count_raw": str(endpoint_cnt),
                "in_domain_terms": "1" if in_domain else "0",
                "in_entity_gold": "1" if in_gold else "0",
                "candidate_source": "entity_removed_or_delta",
                "candidate_reason": " | ".join(reasons),
                "original_remove_reason": (src.get("reason") or "").strip(),
                "review_status": "pending_review",
            }
        )

    entity_pool_set = {(r["entity_name"], r["entity_type"]) for r in entity_rows}
    entity_allowed_for_rel = final_entity_set | entity_pool_set

    relation_gold_keys = {
        (
            (r.get("head_name") or "").strip(),
            (r.get("head_type") or "").strip(),
            (r.get("relation_type") or "").strip(),
            (r.get("tail_name") or "").strip(),
            (r.get("tail_type") or "").strip(),
        )
        for r in relation_gold
    }
    relation_removed_keys = {
        (
            (r.get("head_name") or "").strip(),
            (r.get("head_type") or "").strip(),
            (r.get("relation_type") or "").strip(),
            (r.get("tail_name") or "").strip(),
            (r.get("tail_type") or "").strip(),
        )
        for r in relation_removed
        if (r.get("head_name") or "").strip()
    }

    relation_rows: list[dict] = []
    for key, rels in grouped_rel.items():
        h, ht, rt, t, tt = key
        if not h or not ht or not t or not tt or not rt:
            continue
        if (h, ht) not in entity_allowed_for_rel or (t, tt) not in entity_allowed_for_rel:
            continue

        evidences: list[str] = []
        docs: set[str] = set()
        pages: set[str] = set()
        methods: set[str] = set()
        max_conf = 0.0
        for rr in rels:
            ev = rel_evidence(rr)
            if ev and ev not in evidences:
                evidences.append(ev)
            docs.add((rr.get("doc_id") or "").strip())
            pages.add((rr.get("page") or "").strip())
            methods.add((rr.get("extract_method") or "").strip() or "rule_pattern")
            try:
                max_conf = max(max_conf, float((rr.get("confidence") or "0").strip() or 0.0))
            except ValueError:
                pass
        if not evidences:
            continue

        ev_count = len(evidences)
        in_gold = key in relation_gold_keys
        from_removed = key in relation_removed_keys
        is_fact = rt in PRIORITY_REL_TYPES
        is_limited = rt in LIMITED_REL_TYPES

        pass_075 = max_conf >= 0.75
        pass_065 = max_conf >= 0.65 and (ev_count >= 2 or is_fact or ("Control" in ht + tt) or in_gold)
        if not (pass_075 or pass_065 or in_gold or from_removed):
            continue

        priority = "P5" if is_limited else ("P1" if rt in {"adopts_morphing_mode", "has_configuration", "uses_control_method", "validated_by"} else ("P2" if rt in {"has_part", "based_on_mechanism", "driven_by", "suitable_for_condition"} else ("P3" if rt in {"improves_metric", "reduces_metric", "affects_metric", "introduces_constraint", "solves_problem"} else "P4")))
        reasons: list[str] = []
        if pass_075:
            reasons.append("confidence_ge_0.75")
        if pass_065 and not pass_075:
            reasons.append("confidence_ge_0.65_with_support")
        if is_fact:
            reasons.append("engineering_fact_type")
        if in_gold:
            reasons.append("near_gold_relation")
        if from_removed:
            reasons.append("was_removed_before")

        relation_rows.append(
            {
                "head_name": h,
                "head_type": ht,
                "relation_type": rt,
                "tail_name": t,
                "tail_type": tt,
                "source_documents": " | ".join(sorted(x for x in docs if x)),
                "pages": " | ".join(sorted(x for x in pages if x)),
                "evidence_sentences": " || ".join(evidences[:20]),
                "evidence_count": str(ev_count),
                "extract_methods": " | ".join(sorted(x for x in methods if x)),
                "confidence": f"{max_conf:.2f}",
                "priority_level": priority,
                "in_relation_gold": "1" if in_gold else "0",
                "from_relation_removed": "1" if from_removed else "0",
                "candidate_reason": " | ".join(reasons),
                "review_status": "pending_review",
            }
        )

    # 关系候选按五元组去重，保留置信度更高的一条
    dedup: dict[tuple[str, str, str, str, str], dict] = {}
    for r in relation_rows:
        k = (r["head_name"], r["head_type"], r["relation_type"], r["tail_name"], r["tail_type"])
        old = dedup.get(k)
        if old is None or float(r["confidence"]) > float(old["confidence"]):
            dedup[k] = r
    relation_rows = list(dedup.values())

    entity_out = RECOVERY / "entity_recovery_candidates.csv"
    relation_out = RECOVERY / "relation_recovery_candidates.csv"
    report_out = RECOVERY / "recovery_candidate_summary.md"

    write_csv(
        entity_out,
        [
            "entity_name",
            "entity_type",
            "mention_count",
            "endpoint_count_raw",
            "in_domain_terms",
            "in_entity_gold",
            "candidate_source",
            "candidate_reason",
            "original_remove_reason",
            "review_status",
        ],
        entity_rows,
    )
    write_csv(
        relation_out,
        [
            "head_name",
            "head_type",
            "relation_type",
            "tail_name",
            "tail_type",
            "source_documents",
            "pages",
            "evidence_sentences",
            "evidence_count",
            "extract_methods",
            "confidence",
            "priority_level",
            "in_relation_gold",
            "from_relation_removed",
            "candidate_reason",
            "review_status",
        ],
        relation_rows,
    )

    entity_type_counter = Counter(r["entity_type"] for r in entity_rows)
    rel_type_counter = Counter(r["relation_type"] for r in relation_rows)
    lines: list[str] = []
    lines.append("# 回补候选池摘要")
    lines.append("")
    lines.append(f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"- 实体候选数：{len(entity_rows)}")
    lines.append(f"- 关系候选数：{len(relation_rows)}")
    lines.append(f"- 是否满足实体候选 >=200：{'是' if len(entity_rows) >= 200 else '否'}")
    lines.append(f"- 是否满足关系候选 >=1200：{'是' if len(relation_rows) >= 1200 else '否'}")
    lines.append("")
    lines.append("## 实体类型 Top10")
    lines.append("")
    lines.append("| entity_type | count |")
    lines.append("|---|---:|")
    for et, cnt in entity_type_counter.most_common(10):
        lines.append(f"| {et} | {cnt} |")
    lines.append("")
    lines.append("## 关系类型 Top15")
    lines.append("")
    lines.append("| relation_type | count |")
    lines.append("|---|---:|")
    for rt, cnt in rel_type_counter.most_common(15):
        lines.append(f"| {rt} | {cnt} |")
    lines.append("")
    lines.append("## 输出文件")
    lines.append("")
    lines.append(f"- `{entity_out.as_posix()}`")
    lines.append(f"- `{relation_out.as_posix()}`")
    lines.append(f"- `{report_out.as_posix()}`")
    report_out.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"[OK] entity candidates: {len(entity_rows)} -> {entity_out}")
    print(f"[OK] relation candidates: {len(relation_rows)} -> {relation_out}")
    print(f"[OK] report: {report_out}")


if __name__ == "__main__":
    main()
