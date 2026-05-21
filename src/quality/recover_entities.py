from __future__ import annotations

import csv
import re
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "outputs"
RECOVERY = OUT / "recovery"
QLOG = OUT / "quality_logs"


TYPE_13 = {
    "AircraftScheme",
    "MorphingMode",
    "MorphingMechanism",
    "ActuationMethod",
    "ControlMethod",
    "FlightCondition",
    "MissionScenario",
    "PerformanceMetric",
    "StructuralPart",
    "AerodynamicLayout",
    "ConstraintRisk",
    "ValidationMethod",
    "Evidence",
}
NO_RECOVER_LIST = {
    "能够根据任务",
    "能够提升控制器",
    "化特性进行了分析",
    "展进行了总结分析",
    "航空学报变形",
    "航空学报构型",
    "等进行优化的传统飞行器",
    "力于研究发展提高飞行器",
    "行状态和飞行任务",
    "一步显示了此构型",
    "直起降模式开展了控制方法",
    "体的动力学方程及控制方法",
    "模型开展气动外形",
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


def contains_verb_frag(name: str) -> bool:
    return any(x in (name or "") for x in ["能够", "进行", "开展", "显示", "提出", "持续", "实现", "提高"])


def calc_degree(relations_raw: list[dict]) -> Counter[tuple[str, str]]:
    c: Counter[tuple[str, str]] = Counter()
    for r in relations_raw:
        for n, t in (
            ((r.get("head_name") or "").strip(), (r.get("head_type") or "").strip()),
            ((r.get("tail_name") or "").strip(), (r.get("tail_type") or "").strip()),
        ):
            if n and t:
                c[(n, t)] += 1
    return c


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")

    entities_final_path = OUT / "entities_final.csv"
    relations_raw = read_csv(OUT / "relations_raw.csv")
    entity_candidates = read_csv(RECOVERY / "entity_recovery_candidates.csv")
    relation_candidates = read_csv(RECOVERY / "relation_recovery_candidates.csv")
    domain_terms = read_csv(ROOT / "data" / "dictionaries" / "domain_terms.csv")
    entity_gold = read_csv(ROOT / "annotation" / "entity_gold.csv")

    if not entities_final_path.exists():
        raise FileNotFoundError(entities_final_path)
    if not entity_candidates:
        raise FileNotFoundError(RECOVERY / "entity_recovery_candidates.csv")

    now = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = OUT / "quality_logs" / "snapshots_before_entity_recovery"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_path = backup_dir / f"entities_final_snapshot_{now}.csv"
    shutil.copyfile(entities_final_path, backup_path)

    old_rows = read_csv(entities_final_path)
    old_set = {
        ((r.get("entity_name") or "").strip(), (r.get("entity_type") or "").strip())
        for r in old_rows
        if (r.get("entity_name") or "").strip() and (r.get("entity_type") or "").strip()
    }
    deg = calc_degree(relations_raw)

    domain_set = {
        ((r.get("term") or "").strip(), (r.get("entity_type") or "").strip())
        for r in domain_terms
        if (r.get("term") or "").strip() and (r.get("entity_type") or "").strip()
    }
    gold_set = {
        ((r.get("entity_name") or "").strip(), (r.get("entity_type") or "").strip())
        for r in entity_gold
        if (r.get("entity_name") or "").strip() and (r.get("entity_type") or "").strip()
    }
    rel_endpoints = {
        ((r.get("head_name") or "").strip(), (r.get("head_type") or "").strip())
        for r in relation_candidates
    } | {
        ((r.get("tail_name") or "").strip(), (r.get("tail_type") or "").strip())
        for r in relation_candidates
    }

    # 先保留原最终实体行并补齐质量相关字段
    final_rows: list[dict] = []
    for i, r in enumerate(old_rows, start=1):
        n = (r.get("entity_name") or "").strip()
        t = (r.get("entity_type") or "").strip()
        try:
            mc = int((r.get("mention_count") or "0").strip() or 0)
        except ValueError:
            mc = 0
        quality = "core" if (n, t) in domain_set or (n, t) in gold_set else "evidence_supported"
        final_rows.append(
            {
                "entity_id": (r.get("entity_id") or f"EF_{i:06d}").strip() or f"EF_{i:06d}",
                "entity_name": n,
                "entity_type": t,
                "aliases": (r.get("aliases") or "").strip(),
                "source_docs": (r.get("source_docs") or "").strip(),
                "mention_count": str(mc),
                "degree": str(int(deg.get((n, t), 0))),
                "quality_level": quality,
                "recover_reason": "existing_final_entity",
                "review_status": "accepted",
            }
        )

    # 候选实体按 A/B/C 三档优先级划分
    a_rows: list[dict] = []
    b_rows: list[dict] = []
    c_rows: list[dict] = []
    for r in entity_candidates:
        n = (r.get("entity_name") or "").strip()
        t = (r.get("entity_type") or "").strip()
        if not n or not t or (n, t) in old_set:
            continue
        if n in NO_RECOVER_LIST or contains_verb_frag(n):
            continue
        try:
            mc = int((r.get("mention_count") or "0").strip() or 0)
        except ValueError:
            mc = 0
        cn_len = len(re.findall(r"[\u4e00-\u9fff]", n))
        dg = int(deg.get((n, t), 0))
        reasons: list[str] = []

        # 档 A：词典、金标、高度连接或关键子图类型
        if (n, t) in domain_set:
            reasons.append("A_in_domain_terms")
        if (n, t) in gold_set:
            reasons.append("A_in_entity_gold")
        if dg >= 3:
            reasons.append("A_relation_endpoint_ge3")
        if t in {"ControlMethod", "MorphingMechanism", "ActuationMethod"}:
            reasons.append("A_core_subgraph_node")
        if reasons:
            a_rows.append(
                {
                    "entity_name": n,
                    "entity_type": t,
                    "mention_count": mc,
                    "degree": dg,
                    "quality_level": "recovered",
                    "recover_reason": " | ".join(reasons),
                    "review_status": "accepted",
                }
            )
            continue

        # 档 B：提及与长度适中且在关系端点中出现
        if mc >= 2 and 2 <= cn_len <= 12 and t in TYPE_13 and (n, t) in rel_endpoints:
            b_rows.append(
                {
                    "entity_name": n,
                    "entity_type": t,
                    "mention_count": mc,
                    "degree": dg,
                    "quality_level": "recovered",
                    "recover_reason": "B_recommend_recover",
                    "review_status": "accepted",
                }
            )
            continue

        # 档 C：偏长术语且非词典，标记待人工复核
        if 13 <= cn_len <= 18 and (n, t) not in domain_set and (r.get("candidate_reason") or "").strip():
            c_rows.append(
                {
                    "entity_name": n,
                    "entity_type": t,
                    "mention_count": mc,
                    "degree": dg,
                    "quality_level": "demo_required",
                    "recover_reason": "C_long_entity_need_manual_review",
                    "review_status": "pending_review",
                }
            )

    # 合并回补候选，控制最终实体规模在约 750–950
    merged_candidates = a_rows + b_rows + c_rows
    merged_candidates.sort(
        key=lambda x: (
            0 if x["review_status"] == "accepted" else 1,
            -int(x["mention_count"]),
            -int(x["degree"]),
            len(x["entity_name"]),
        )
    )
    target_max = 950
    need = max(0, min(target_max - len(final_rows), len(merged_candidates)))
    selected = merged_candidates[:need]

    start_id = len(final_rows) + 1
    for i, r in enumerate(selected, start=start_id):
        final_rows.append(
            {
                "entity_id": f"EFR_{i:06d}",
                "entity_name": r["entity_name"],
                "entity_type": r["entity_type"],
                "aliases": "",
                "source_docs": "",
                "mention_count": str(r["mention_count"]),
                "degree": str(r["degree"]),
                "quality_level": r["quality_level"],
                "recover_reason": r["recover_reason"],
                "review_status": r["review_status"],
            }
        )

    out_fields = [
        "entity_id",
        "entity_name",
        "entity_type",
        "aliases",
        "source_docs",
        "mention_count",
        "degree",
        "quality_level",
        "recover_reason",
        "review_status",
    ]
    write_csv(entities_final_path, out_fields, final_rows)

    recovered_csv = QLOG / "entity_recovered_boundary_pass.csv"
    write_csv(
        recovered_csv,
        ["entity_name", "entity_type", "mention_count", "degree", "quality_level", "recover_reason", "review_status"],
        selected,
    )

    type_cover = len({(r.get("entity_type") or "").strip() for r in final_rows if (r.get("entity_type") or "").strip()})
    isolated = sum(1 for r in final_rows if int((r.get("degree") or "0").strip() or 0) == 0)
    iso_ratio = (isolated / len(final_rows)) if final_rows else 0.0
    type_counter = Counter((r.get("entity_type") or "").strip() for r in final_rows)

    report_path = QLOG / "entity_recovery_report.md"
    lines: list[str] = []
    lines.append("# 实体回补报告")
    lines.append("")
    lines.append(f"- 时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"- 备份：`{backup_path.as_posix()}`")
    lines.append(f"- 回补后实体数：{len(final_rows)}")
    lines.append(f"- A/B/C 候选：{len(a_rows)}/{len(b_rows)}/{len(c_rows)}")
    lines.append(f"- 实际回补数：{len(selected)}")
    lines.append(f"- 类型覆盖：{type_cover}/13")
    lines.append(f"- 孤立实体比例：{iso_ratio:.2%}")
    lines.append("")
    lines.append("## 关键类型计数")
    lines.append("")
    lines.append(f"- ControlMethod：{type_counter.get('ControlMethod', 0)}")
    lines.append(f"- MorphingMechanism：{type_counter.get('MorphingMechanism', 0)}")
    lines.append(f"- ActuationMethod：{type_counter.get('ActuationMethod', 0)}")
    lines.append(f"- ValidationMethod：{type_counter.get('ValidationMethod', 0)}")
    lines.append("")
    lines.append("## 输出")
    lines.append("")
    lines.append(f"- `entities_final.csv`：`{entities_final_path.as_posix()}`")
    lines.append(f"- `entity_recovered_boundary_pass.csv`：`{recovered_csv.as_posix()}`")
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"[OK] entities_final updated: {len(old_rows)} -> {len(final_rows)}")
    print(f"[OK] recovered: {len(selected)}")
    print(f"[OK] report: {report_path}")


if __name__ == "__main__":
    main()
