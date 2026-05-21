from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Dict, List, Set, Tuple

import yaml


ROOT_DIR = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT_DIR / "outputs"
CONFIG_DIR = ROOT_DIR / "config"
README_PATH = ROOT_DIR / "README.md"
CHECK_RESULT_PATH = OUTPUT_DIR / "final_consistency_check.txt"


def read_csv(path: Path) -> List[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def pass_fail(flag: bool, message: str) -> str:
    return f"[PASS] {message}" if flag else f"[FAIL] {message}"


def load_valid_types() -> Tuple[Set[str], Set[str]]:
    with (CONFIG_DIR / "entity_types.yaml").open("r", encoding="utf-8") as f:
        entity_cfg = yaml.safe_load(f) or {}
    with (CONFIG_DIR / "relation_types.yaml").open("r", encoding="utf-8") as f:
        relation_cfg = yaml.safe_load(f) or {}
    entity_types = {x["en_name"] for x in entity_cfg.get("entity_types", []) if x.get("en_name")}
    relation_types = {x["en_name"] for x in relation_cfg.get("relation_types", []) if x.get("en_name")}
    return entity_types, relation_types


def parse_readme_stats(text: str) -> Dict[str, int]:
    keys = {
        "entities_final.csv": "entities",
        "relations_final.csv": "relations",
        "neo4j_nodes.csv": "nodes",
        "neo4j_relationships.csv": "rels",
    }
    result: Dict[str, int] = {}
    for key, out_key in keys.items():
        m = re.search(rf"{re.escape(key)}`?\s*:\s*(\d+)", text)
        if m:
            result[out_key] = int(m.group(1))
    return result


def main() -> None:
    entities_path = OUTPUT_DIR / "entities_final.csv"
    relations_path = OUTPUT_DIR / "relations_final.csv"
    nodes_path = OUTPUT_DIR / "neo4j_nodes.csv"
    rels_path = OUTPUT_DIR / "neo4j_relationships.csv"

    lines: List[str] = []
    exists_entities = entities_path.exists()
    exists_relations = relations_path.exists()
    exists_nodes = nodes_path.exists()
    exists_neo_rels = rels_path.exists()
    lines.append(pass_fail(exists_entities, "存在 outputs/entities_final.csv"))
    lines.append(pass_fail(exists_relations, "存在 outputs/relations_final.csv"))
    lines.append(pass_fail(exists_nodes, "存在 outputs/neo4j_nodes.csv"))
    lines.append(pass_fail(exists_neo_rels, "存在 outputs/neo4j_relationships.csv"))

    if not (exists_entities and exists_relations and exists_nodes and exists_neo_rels):
        CHECK_RESULT_PATH.write_text("\n".join(lines), encoding="utf-8")
        print(f"缺少关键文件，结果已写入: {CHECK_RESULT_PATH}")
        return

    entities = read_csv(entities_path)
    relations = read_csv(relations_path)
    nodes = read_csv(nodes_path)
    neo_rels = read_csv(rels_path)
    valid_entity_types, valid_relation_types = load_valid_types()

    entity_keys = {
        ((row.get("entity_name") or "").strip(), (row.get("entity_type") or "").strip())
        for row in entities
    }
    node_ids = {(row.get("node_id") or "").strip() for row in nodes}
    node_names = {
        ((row.get("name") or "").strip(), (row.get("label") or "").strip())
        for row in nodes
    }

    endpoint_ok = True
    evidence_non_empty = True
    relation_type_ok = True
    entity_type_ok = True

    for row in relations:
        h = ((row.get("head_name") or "").strip(), (row.get("head_type") or "").strip())
        t = ((row.get("tail_name") or "").strip(), (row.get("tail_type") or "").strip())
        rel_type = (row.get("relation_type") or "").strip()
        evid = (row.get("evidence_sentence") or "").strip()
        if not evid:
            evid = ((row.get("evidence_sentences") or "").split("||", 1)[0]).strip()
        if h not in entity_keys or t not in entity_keys:
            endpoint_ok = False
        if not evid:
            evidence_non_empty = False
        if rel_type not in valid_relation_types:
            relation_type_ok = False

    # 质量标签必须存在且最终图中不应保留待复核状态
    allowed_quality_levels = {"core", "evidence_supported", "recovered", "manually_accepted", "limited_weak"}
    quality_level_ok = True
    pending_review_ok = True
    for row in relations:
        ql = (row.get("quality_level") or "").strip()
        if not ql or ql not in allowed_quality_levels:
            quality_level_ok = False
        if (row.get("review_status") or "").strip() == "pending_review":
            pending_review_ok = False

    for row in entities:
        if (row.get("entity_type") or "").strip() not in valid_entity_types:
            entity_type_ok = False
            break

    neo_endpoint_ok = all(
        (row.get("start_id") or "").strip() in node_ids and (row.get("end_id") or "").strip() in node_ids
        for row in neo_rels
    )
    neo_type_ok = all((row.get("type") or "").strip() in valid_relation_types for row in neo_rels)
    node_entity_align = node_names == entity_keys
    count_align = len(entities) == len(nodes) and len(relations) == len(neo_rels)
    neo_consistent = neo_endpoint_ok and neo_type_ok and node_entity_align and count_align

    lines.append(pass_fail(endpoint_ok, "关系端点均存在于最终实体表"))
    lines.append(pass_fail(relation_type_ok, "关系类型均在配置允许集合内"))
    lines.append(pass_fail(entity_type_ok, "实体类型均在配置允许集合内"))
    lines.append(
        pass_fail(
            evidence_non_empty,
            f"关系证据句非空全覆盖（{'是' if evidence_non_empty else '否'}）",
        )
    )
    lines.append(pass_fail(quality_level_ok, "关系 quality_level 取值合法"))
    lines.append(pass_fail(pending_review_ok, "最终关系中不含待复核 pending_review"))
    lines.append(pass_fail(neo_consistent, "Neo4j 导出 CSV 与最终实体关系表一致"))

    readme_text = README_PATH.read_text(encoding="utf-8") if README_PATH.exists() else ""
    readme_stats = parse_readme_stats(readme_text)
    readme_stats_ok = (
        readme_stats.get("entities") == len(entities)
        and readme_stats.get("relations") == len(relations)
        and readme_stats.get("nodes") == len(nodes)
        and readme_stats.get("rels") == len(neo_rels)
    )
    lines.append(pass_fail(readme_stats_ok, "README 声明规模与 CSV 行数一致"))

    report_stats_ok = False
    report_candidates = [
        ROOT_DIR / "report_stats_reference.md",
    ]
    report_text = ""
    for p in report_candidates:
        if p.exists():
            report_text = p.read_text(encoding="utf-8")
            break
    if report_text:
        pair = re.search(
            r"最终核心图谱包含\s*(\d+)\s*个有效实体和\s*(\d+)\s*条高质量关系",
            report_text,
        )
        if pair:
            report_stats_ok = int(pair.group(1)) == len(entities) and int(pair.group(2)) == len(relations)
    lines.append(pass_fail(report_stats_ok, "report_stats_reference 规模句与 CSV 行数一致"))

    single_version_ok = (
        "entities_final.csv" in readme_text
        and "relations_final.csv" in readme_text
        and "权威结果" in readme_text
        and ("过程说明" in readme_text or "候选" in readme_text)
    )
    lines.append(pass_fail(single_version_ok, "README 声明单一最终图谱版本策略"))

    # 规模区间软校验（与技术文档及 report_stats_reference.md 口径一致）
    size_ok = (750 <= len(entities) <= 950) and (1800 <= len(relations) <= 2600)
    lines.append(pass_fail(size_ok, "最终实体数 750–950、关系数 1800–2600（软区间）"))

    lines.append("")
    lines.append(f"entities_final.csv 行数: {len(entities)}")
    lines.append(f"relations_final.csv 行数: {len(relations)}")
    lines.append(f"neo4j_nodes.csv 行数: {len(nodes)}")
    lines.append(f"neo4j_relationships.csv 行数: {len(neo_rels)}")

    CHECK_RESULT_PATH.write_text("\n".join(lines), encoding="utf-8")
    print(f"检查完成，结果写入: {CHECK_RESULT_PATH}")


if __name__ == "__main__":
    main()
