from __future__ import annotations

import csv
from pathlib import Path
from typing import Dict, Tuple


ROOT_DIR = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT_DIR / "outputs"
QUALITY_DIR = OUTPUT_DIR / "quality_logs"


def _read_csv(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main() -> None:
    entities_path = OUTPUT_DIR / "entities_final.csv"
    relations_path = OUTPUT_DIR / "relations_final.csv"
    out_path = OUTPUT_DIR / "final_graph_statistics.md"
    indicators_path = OUTPUT_DIR / "final_quality_indicators.csv"
    manual_review_rel_path = QUALITY_DIR / "manual_review_relations.csv"

    entities = _read_csv(entities_path)
    relations = _read_csv(relations_path)

    entity_count = len(entities)
    rel_count = len(relations)

    entity_type_cov = len({(row.get("entity_type") or "").strip() for row in entities if (row.get("entity_type") or "").strip()})
    rel_type_cov = len(
        {(row.get("relation_type") or "").strip() for row in relations if (row.get("relation_type") or "").strip()}
    )

    # 证据字段：优先单条 `evidence_sentence`，否则取聚合字段 `evidence_sentences`
    def get_evidence(row: dict) -> str:
        ev = (row.get("evidence_sentence") or "").strip()
        if ev:
            return ev
        return (row.get("evidence_sentences") or "").strip()

    evidence_cov = 0.0
    if relations:
        evidence_cov = sum(1 for r in relations if get_evidence(r)) / len(relations)

    # 端点合法率与孤立实体比例（按实体度数）
    idx: Dict[Tuple[str, str], int] = {}
    deg = []
    for i, e in enumerate(entities):
        k = ((e.get("entity_name") or "").strip(), (e.get("entity_type") or "").strip())
        idx[k] = i
        deg.append(0)

    invalid_endpoints = 0
    for r in relations:
        hk = ((r.get("head_name") or "").strip(), (r.get("head_type") or "").strip())
        tk = ((r.get("tail_name") or "").strip(), (r.get("tail_type") or "").strip())
        if hk in idx:
            deg[idx[hk]] += 1
        else:
            invalid_endpoints += 1
        if tk in idx:
            deg[idx[tk]] += 1
        else:
            invalid_endpoints += 1

    valid_endpoint_rate = 1.0
    if relations:
        # 任一端点不在实体表中则计为非法关系
        invalid_by_row = 0
        for r in relations:
            hk = ((r.get("head_name") or "").strip(), (r.get("head_type") or "").strip())
            tk = ((r.get("tail_name") or "").strip(), (r.get("tail_type") or "").strip())
            if hk not in idx or tk not in idx:
                invalid_by_row += 1
        valid_endpoint_rate = 1 - invalid_by_row / len(relations)

    iso = sum(1 for d in deg if d == 0)
    iso_rate = iso / len(deg) if deg else 0.0

    conf_vals = []
    for r in relations:
        try:
            conf_vals.append(float((r.get("confidence") or "").strip()))
        except Exception:
            pass
    conf_mean = sum(conf_vals) / len(conf_vals) if conf_vals else None

    # 关系质量层级 quality_level 分布
    q_counts: Dict[str, int] = {}
    pending_review_cnt = 0
    for r in relations:
        ql = (r.get("quality_level") or "").strip() or "missing"
        q_counts[ql] = q_counts.get(ql, 0) + 1
        if (r.get("review_status") or "").strip() == "pending_review":
            pending_review_cnt += 1

    def ratio(n: int, d: int) -> float:
        return (n / d) if d else 0.0

    core_like = q_counts.get("core", 0) + q_counts.get("evidence_supported", 0) + q_counts.get("manually_accepted", 0)
    limited_weak = q_counts.get("limited_weak", 0)

    # 弱语义关系占比（按 relation_type 分桶）
    weak_rel_types = {"is_a", "compared_with", "has_trend", "belongs_to"}
    weak_semantic_cnt = sum(1 for r in relations if ((r.get("relation_type") or "").strip() in weak_rel_types))
    weak_semantic_ratio = ratio(weak_semantic_cnt, len(relations))

    # 子图规模（按关系计数）
    control_cnt = sum(
        1
        for r in relations
        if ((r.get("relation_type") or "").strip() == "uses_control_method")
        or ((r.get("head_type") or "").strip() == "ControlMethod")
        or ((r.get("tail_type") or "").strip() == "ControlMethod")
    )
    metric_cnt = sum(
        1
        for r in relations
        if ((r.get("relation_type") or "").strip() in {"improves_metric", "reduces_metric", "affects_metric"})
        or ((r.get("tail_type") or "").strip() == "PerformanceMetric")
    )
    constraint_cnt = sum(
        1
        for r in relations
        if ((r.get("relation_type") or "").strip() in {"introduces_constraint", "solves_problem", "causes_disturbance", "depends_on"})
        or ((r.get("tail_type") or "").strip() == "ConstraintRisk")
    )
    validation_cnt = sum(
        1
        for r in relations
        if ((r.get("relation_type") or "").strip() == "validated_by")
        or ((r.get("tail_type") or "").strip() == "ValidationMethod")
    )

    # 人工抽样关系误连率（来自 `manual_review_relations.csv`，可选）
    manual_rel_total = None
    manual_rel_err = None
    if manual_review_rel_path.exists():
        with manual_review_rel_path.open("r", encoding="utf-8-sig", newline="") as f:
            mr = list(csv.DictReader(f))
        if mr:
            manual_rel_total = len(mr)
            manual_rel_acc = sum(1 for r in mr if (r.get("review_result") or "").strip() == "accepted")
            manual_rel_err = 1 - (manual_rel_acc / manual_rel_total)

    md = []
    md.append("# 最终单一知识图谱统计")
    md.append("")
    md.append("生成时间：2026-04-28")
    md.append("")
    md.append("## 最终文件口径")
    md.append("- outputs/entities_final.csv（已覆盖为优化后唯一最终实体表）")
    md.append("- outputs/relations_final.csv（已覆盖为优化后唯一最终关系表）")
    md.append("- outputs/neo4j_nodes.csv / outputs/neo4j_relationships.csv（由最终表导出）")
    md.append("")
    md.append("## 规模与覆盖")
    md.append(f"- **最终实体数**：{entity_count}")
    md.append(f"- **最终关系数**：{rel_count}")
    md.append(f"- **实体类型覆盖**：{entity_type_cov}/13")
    md.append(f"- **关系类型覆盖**：{rel_type_cov}（要求 ≥18）")
    md.append("")
    md.append("## 质量指标（最终口径）")
    md.append(f"- **证据覆盖率**：{evidence_cov*100:.2f}%")
    md.append(f"- **关系端点合法率**：{valid_endpoint_rate*100:.2f}%（端点均应存在于 entities_final）")
    md.append(f"- **孤立实体比例**：{iso_rate*100:.2f}%（degree=0 的实体占比）")
    md.append(f"- **弱语义关系占比**：{weak_semantic_ratio*100:.2f}%（is_a/compared_with/has_trend/belongs_to）")
    md.append(f"- **quality_level: core+evidence_supported+manually_accepted 占比**：{ratio(core_like, len(relations))*100:.2f}%")
    md.append(f"- **quality_level: limited_weak 占比**：{ratio(limited_weak, len(relations))*100:.2f}%")
    md.append(f"- **review_status=pending_review 计数**：{pending_review_cnt}")
    if manual_rel_total is not None and manual_rel_err is not None:
        md.append(f"- **人工抽样关系明显误连率（抽样复核口径）**：{manual_rel_err*100:.2f}%（n={manual_rel_total}）")
    if conf_mean is not None:
        md.append(f"- **关系置信度均值**：{conf_mean:.4f}")
    md.append("")

    md.append("## 子图规模（按关系计数）")
    md.append(f"- **控制子图关系数**：{control_cnt}")
    md.append(f"- **性能关系数**：{metric_cnt}")
    md.append(f"- **约束关系数**：{constraint_cnt}")
    md.append(f"- **验证关系数**：{validation_cnt}")
    md.append("")
    md.append("## Neo4j 导入状态")
    md.append("- import_neo4j.py：若本机 Neo4j 未启动（localhost:7687 连接被拒绝），请先启动 Neo4j 再重跑导入脚本。")
    md.append("- 导入日志位置：outputs/neo4j_import_log.txt")
    md.append("")

    out_path.write_text("\n".join(md), encoding="utf-8")
    print(f"written: {out_path}")

    # 指标清单 CSV，便于自动化核对
    indicators_path.parent.mkdir(parents=True, exist_ok=True)
    with indicators_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "indicator",
                "value",
            ],
        )
        w.writeheader()
        w.writerow({"indicator": "entities_final_count", "value": entity_count})
        w.writerow({"indicator": "relations_final_count", "value": rel_count})
        w.writerow({"indicator": "entity_type_coverage", "value": entity_type_cov})
        w.writerow({"indicator": "relation_type_coverage", "value": rel_type_cov})
        w.writerow({"indicator": "evidence_coverage_rate", "value": f"{evidence_cov:.6f}"})
        w.writerow({"indicator": "endpoint_valid_rate", "value": f"{valid_endpoint_rate:.6f}"})
        w.writerow({"indicator": "isolated_entity_rate", "value": f"{iso_rate:.6f}"})
        w.writerow({"indicator": "weak_semantic_relation_ratio", "value": f"{weak_semantic_ratio:.6f}"})
        w.writerow({"indicator": "quality_core_like_ratio", "value": f"{ratio(core_like, len(relations)):.6f}"})
        w.writerow({"indicator": "quality_limited_weak_ratio", "value": f"{ratio(limited_weak, len(relations)):.6f}"})
        w.writerow({"indicator": "pending_review_relations", "value": pending_review_cnt})
        if manual_rel_total is not None and manual_rel_err is not None:
            w.writerow({"indicator": "manual_review_relations_total", "value": manual_rel_total})
            w.writerow({"indicator": "manual_review_relation_error_rate", "value": f"{manual_rel_err:.6f}"})
        w.writerow({"indicator": "control_relation_count", "value": control_cnt})
        w.writerow({"indicator": "metric_relation_count", "value": metric_cnt})
        w.writerow({"indicator": "constraint_relation_count", "value": constraint_cnt})
        w.writerow({"indicator": "validation_relation_count", "value": validation_cnt})
        if conf_mean is not None:
            w.writerow({"indicator": "confidence_mean", "value": f"{conf_mean:.6f}"})

        # 各 quality_level 原始计数写入指标表
        for k in sorted(q_counts.keys()):
            w.writerow({"indicator": f"quality_level_count::{k}", "value": q_counts[k]})

    print(f"written: {indicators_path}")


if __name__ == "__main__":
    main()

