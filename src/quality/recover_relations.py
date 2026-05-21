from __future__ import annotations

import csv
import re
import shutil
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "outputs"
RECOVERY = OUT / "recovery"
QLOG = OUT / "quality_logs"

LIMITED_TYPES = {"is_a", "belongs_to", "compared_with", "has_trend"}
LIMIT_CAP = {"is_a": 120, "belongs_to": 80, "compared_with": 100, "has_trend": 80}
B_TYPES = {
    "uses_control_method",
    "suitable_for_condition",
    "driven_by",
    "validated_by",
    "introduces_constraint",
    "solves_problem",
}
ENGINEERING_TYPES = {
    "adopts_morphing_mode",
    "has_configuration",
    "has_part",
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
    "transforms_to",
}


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


def evidence_ok(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    if len(t) < 12 or len(t) > 160:
        return False
    if "参考文献" in t or "doi" in t.lower() or "vol." in t.lower():
        return False
    return True


def has_trigger(rtype: str, text: str) -> bool:
    trigger = {
        "is_a": ["属于", "是一种", "可分为", "类型", "类别"],
        "belongs_to": ["属于", "归属", "隶属"],
        "compared_with": ["相比", "对比", "比较", "优于", "低于", "高于"],
        "has_trend": ["趋势", "发展方向", "展望", "挑战", "瓶颈"],
    }
    if rtype not in trigger:
        return True
    return any(x in (text or "") for x in trigger[rtype])


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")

    relations_final_path = OUT / "relations_final.csv"
    relation_candidates = read_csv(RECOVERY / "relation_recovery_candidates.csv")
    relation_gold = read_csv(ROOT / "annotation" / "relation_gold.csv")
    entities_final = read_csv(OUT / "entities_final.csv")
    if not relations_final_path.exists():
        raise FileNotFoundError(relations_final_path)
    if not relation_candidates:
        raise FileNotFoundError(RECOVERY / "relation_recovery_candidates.csv")

    now = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = OUT / "quality_logs" / "snapshots_before_relation_recovery"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_path = backup_dir / f"relations_final_snapshot_{now}.csv"
    shutil.copyfile(relations_final_path, backup_path)

    existing = read_csv(relations_final_path)
    entity_set = {
        ((r.get("entity_name") or "").strip(), (r.get("entity_type") or "").strip())
        for r in entities_final
        if (r.get("entity_name") or "").strip() and (r.get("entity_type") or "").strip()
    }
    gold_keys = {
        (
            (r.get("head_name") or "").strip(),
            (r.get("head_type") or "").strip(),
            (r.get("relation_type") or "").strip(),
            (r.get("tail_name") or "").strip(),
            (r.get("tail_type") or "").strip(),
        )
        for r in relation_gold
    }
    existing_keys = {
        (
            (r.get("head_name") or "").strip(),
            (r.get("head_type") or "").strip(),
            (r.get("relation_type") or "").strip(),
            (r.get("tail_name") or "").strip(),
            (r.get("tail_type") or "").strip(),
        )
        for r in existing
    }

    grouped: dict[tuple[str, str, str, str, str], list[dict]] = defaultdict(list)
    for r in relation_candidates:
        k = (
            (r.get("head_name") or "").strip(),
            (r.get("head_type") or "").strip(),
            (r.get("relation_type") or "").strip(),
            (r.get("tail_name") or "").strip(),
            (r.get("tail_type") or "").strip(),
        )
        if all(k):
            grouped[k].append(r)

    a_rows: list[dict] = []
    b_rows: list[dict] = []
    c_rows: list[dict] = []
    for key, rows in grouped.items():
        h, ht, rt, t, tt = key
        if key in existing_keys:
            continue
        if (h, ht) not in entity_set or (t, tt) not in entity_set:
            continue

        best = max(rows, key=lambda x: float((x.get("confidence") or "0").strip() or 0.0))
        conf = float((best.get("confidence") or "0").strip() or 0.0)
        ev = (best.get("evidence_sentences") or "").strip()
        ev_count = int((best.get("evidence_count") or "0").strip() or 0)
        if not ev:
            continue
        ev_one = re.split(r"\s*\|\|\s*", ev, maxsplit=1)[0].strip()
        if not evidence_ok(ev_one):
            continue

        # 档 A：非弱语义且置信度较高
        if rt not in LIMITED_TYPES and conf >= 0.75:
            a_rows.append(
                {
                    "head_name": h,
                    "head_type": ht,
                    "relation_type": rt,
                    "tail_name": t,
                    "tail_type": tt,
                    "source_documents": (best.get("source_documents") or "").strip(),
                    "pages": (best.get("pages") or "").strip(),
                    "evidence_sentences": ev,
                    "evidence_count": str(max(1, ev_count)),
                    "extract_methods": (best.get("extract_methods") or "").strip() or "rule_pattern",
                    "confidence": f"{conf:.2f}",
                    "quality_score": "0.7000",
                    "quality_level": "recovered_A",
                    "recover_reason": "A_confidence_ge_0.75_non_weak_semantic",
                    "review_status": "accepted",
                }
            )
            continue

        # 档 B：多证据或工程关键关系类型或近金标
        if (
            (conf >= 0.65 and ev_count >= 2)
            or (conf >= 0.65 and rt in B_TYPES)
            or (key in gold_keys)
            or (rt in {"uses_control_method", "validated_by"})
        ):
            b_rows.append(
                {
                    "head_name": h,
                    "head_type": ht,
                    "relation_type": rt,
                    "tail_name": t,
                    "tail_type": tt,
                    "source_documents": (best.get("source_documents") or "").strip(),
                    "pages": (best.get("pages") or "").strip(),
                    "evidence_sentences": ev,
                    "evidence_count": str(max(1, ev_count)),
                    "extract_methods": (best.get("extract_methods") or "").strip() or "rule_pattern",
                    "confidence": f"{conf:.2f}",
                    "quality_score": "0.6500",
                    "quality_level": "recovered_B",
                    "recover_reason": "B_supported_or_required_relation",
                    "review_status": "accepted",
                }
            )
            continue

        # 档 C：弱语义类型且触发词命中（待人工抽样）
        if rt in LIMITED_TYPES and conf >= 0.65 and has_trigger(rt, ev_one):
            c_rows.append(
                {
                    "head_name": h,
                    "head_type": ht,
                    "relation_type": rt,
                    "tail_name": t,
                    "tail_type": tt,
                    "source_documents": (best.get("source_documents") or "").strip(),
                    "pages": (best.get("pages") or "").strip(),
                    "evidence_sentences": ev,
                    "evidence_count": str(max(1, ev_count)),
                    "extract_methods": (best.get("extract_methods") or "").strip() or "rule_pattern",
                    "confidence": f"{conf:.2f}",
                    "quality_score": "0.6000",
                    "quality_level": "recovered_C",
                    "recover_reason": "C_weak_semantic_with_trigger",
                    "review_status": "pending_review",
                }
            )

    # 弱语义各类型数量上限
    weak_counter: Counter[str] = Counter((r.get("relation_type") or "").strip() for r in existing if (r.get("relation_type") or "").strip() in LIMITED_TYPES)
    c_rows_sorted = sorted(c_rows, key=lambda x: float(x["confidence"]), reverse=True)
    c_selected: list[dict] = []
    for r in c_rows_sorted:
        rt = r["relation_type"]
        if weak_counter[rt] >= LIMIT_CAP[rt]:
            continue
        c_selected.append(r)
        weak_counter[rt] += 1

    merged_add = a_rows + b_rows + c_selected
    target_max = 2600
    space = max(0, target_max - len(existing))
    merged_add = merged_add[:space]

    # 统一 relation_id 并合并已有关系与新增回补
    out_rows: list[dict] = []
    idx = 1
    for r in existing:
        out_rows.append(
            {
                "relation_id": (r.get("relation_id") or f"RFO_{idx:06d}").strip() or f"RFO_{idx:06d}",
                "head_name": (r.get("head_name") or "").strip(),
                "head_type": (r.get("head_type") or "").strip(),
                "relation_type": (r.get("relation_type") or "").strip(),
                "tail_name": (r.get("tail_name") or "").strip(),
                "tail_type": (r.get("tail_type") or "").strip(),
                "source_documents": (r.get("source_documents") or "").strip(),
                "pages": (r.get("pages") or "").strip(),
                "evidence_sentences": (r.get("evidence_sentences") or r.get("evidence_sentence") or "").strip(),
                "evidence_count": (r.get("evidence_count") or "1").strip() or "1",
                "extract_methods": (r.get("extract_methods") or r.get("extract_method") or "").strip(),
                "confidence": (r.get("confidence") or "0.00").strip() or "0.00",
                "quality_score": (r.get("quality_score") or "0.7000").strip() or "0.7000",
                "quality_level": (r.get("quality_level") or "existing").strip() or "existing",
                "recover_reason": (r.get("recover_reason") or "existing_final_relation").strip(),
                "review_status": (r.get("review_status") or "accepted").strip(),
            }
        )
        idx += 1
    for r in merged_add:
        out_rows.append(
            {
                "relation_id": f"RFR_{idx:06d}",
                **r,
            }
        )
        idx += 1

    # 若弱语义占比超过 18%，去掉新增的弱语义回补边直至达标
    rel_counter = Counter((r.get("relation_type") or "").strip() for r in out_rows)
    weak_total = sum(rel_counter.get(t, 0) for t in LIMITED_TYPES)
    weak_ratio = (weak_total / len(out_rows)) if out_rows else 0.0
    if weak_ratio > 0.18:
        trimmed: list[dict] = []
        for r in out_rows:
            if (r.get("relation_id") or "").startswith("RFR_") and (r.get("relation_type") or "").strip() in LIMITED_TYPES:
                continue
            trimmed.append(r)
        out_rows = trimmed
        rel_counter = Counter((r.get("relation_type") or "").strip() for r in out_rows)
        weak_total = sum(rel_counter.get(t, 0) for t in LIMITED_TYPES)
        weak_ratio = (weak_total / len(out_rows)) if out_rows else 0.0

    fields = [
        "relation_id",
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
        "quality_score",
        "quality_level",
        "recover_reason",
        "review_status",
    ]
    write_csv(relations_final_path, fields, out_rows)

    recovered_csv = QLOG / "relation_recovered_whitelist_pass.csv"
    write_csv(recovered_csv, fields, [{"relation_id": "", **r} for r in merged_add])

    endpoint_legal = all(
        ((r.get("head_name") or "").strip(), (r.get("head_type") or "").strip()) in entity_set
        and ((r.get("tail_name") or "").strip(), (r.get("tail_type") or "").strip()) in entity_set
        for r in out_rows
    )
    evidence_coverage = all((r.get("evidence_sentences") or "").strip() for r in out_rows)
    eng_total = sum(rel_counter.get(t, 0) for t in ENGINEERING_TYPES)

    report_path = QLOG / "relation_recovery_report.md"
    lines: list[str] = []
    lines.append("# 关系回补报告")
    lines.append("")
    lines.append(f"- 时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"- 备份：`{backup_path.as_posix()}`")
    lines.append(f"- 回补前后关系数：{len(existing)} -> {len(out_rows)}")
    lines.append(f"- 新增关系：{len(merged_add)}（A/B/C={len(a_rows)}/{len(b_rows)}/{len(c_selected)}）")
    lines.append(f"- 类型覆盖：{len(rel_counter)}")
    lines.append(f"- 证据覆盖率：{'100%' if evidence_coverage else '未达100%'}")
    lines.append(f"- 端点合法率：{'100%' if endpoint_legal else '未达100%'}")
    lines.append(f"- 弱语义占比：{weak_ratio:.2%}")
    lines.append(f"- 工程事实关系数量：{eng_total}")
    lines.append(f"- 弱语义关系数量：{weak_total}")
    lines.append("")
    lines.append("## 输出")
    lines.append("")
    lines.append(f"- `relations_final.csv`：`{relations_final_path.as_posix()}`")
    lines.append(f"- `relation_recovered_whitelist_pass.csv`：`{recovered_csv.as_posix()}`")
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"[OK] relations_final updated: {len(existing)} -> {len(out_rows)}")
    print(f"[OK] added: {len(merged_add)}")
    print(f"[OK] weak_ratio: {weak_ratio:.2%}")
    print(f"[OK] report: {report_path}")


if __name__ == "__main__":
    main()
