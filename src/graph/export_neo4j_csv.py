from __future__ import annotations

import csv
from pathlib import Path
import re
from typing import Dict, List, Set, Tuple

import yaml


ROOT_DIR = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT_DIR / "outputs"
CONFIG_DIR = ROOT_DIR / "config"

ENTITIES_FINAL_PATH = OUTPUT_DIR / "entities_final.csv"
RELATIONS_FINAL_PATH = OUTPUT_DIR / "relations_final.csv"
NODES_PATH = OUTPUT_DIR / "neo4j_nodes.csv"
RELATIONSHIPS_PATH = OUTPUT_DIR / "neo4j_relationships.csv"


def load_allowed_relation_types() -> Set[str]:
    relation_types_path = CONFIG_DIR / "relation_types.yaml"
    with relation_types_path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    relation_types = data.get("relation_types", [])
    return {item["en_name"] for item in relation_types if "en_name" in item}


def read_entities() -> Tuple[List[dict], Dict[Tuple[str, str], str]]:
    entities: List[dict] = []
    node_map: Dict[Tuple[str, str], str] = {}

    with ENTITIES_FINAL_PATH.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required = {"entity_name", "entity_type", "aliases", "source_docs"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"entities_final.csv 缺少字段: {sorted(missing)}")

        for idx, row in enumerate(reader, start=1):
            name = (row.get("entity_name") or "").strip()
            label = (row.get("entity_type") or "").strip()
            aliases = (row.get("aliases") or "").strip()
            source_docs = (row.get("source_docs") or "").strip()

            if not name or not label:
                raise ValueError(f"第 {idx} 行实体 name/type 为空")

            key = (name, label)
            if key in node_map:
                continue

            node_id = f"N_{len(node_map) + 1:06d}"
            node_map[key] = node_id
            entities.append(
                {
                    "node_id": node_id,
                    "name": name,
                    "label": label,
                    "aliases": aliases,
                    "source_docs": source_docs,
                    "description": "",
                }
            )

    return entities, node_map


def read_relations(
    nodes: List[dict],
    node_map: Dict[Tuple[str, str], str],
    allowed_relation_types: Set[str],
) -> List[dict]:
    relationships: List[dict] = []

    with RELATIONS_FINAL_PATH.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        # 同时兼容仅含 evidence_sentence 与含 evidence_sentences 聚合字段两种关系表结构。
        required = {
            "head_name",
            "head_type",
            "relation_type",
            "tail_name",
            "tail_type",
            "source_documents",
            "pages",
            "confidence",
        }
        if reader.fieldnames and "evidence_sentence" not in reader.fieldnames:
            required.add("evidence_sentences")
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"relations_final.csv 缺少字段: {sorted(missing)}")

        for idx, row in enumerate(reader, start=1):
            head_key = ((row.get("head_name") or "").strip(), (row.get("head_type") or "").strip())
            tail_key = ((row.get("tail_name") or "").strip(), (row.get("tail_type") or "").strip())
            relation_type = (row.get("relation_type") or "").strip()
            evidence_sentences_raw = (row.get("evidence_sentences") or "").strip()
            evidence_sentence = (row.get("evidence_sentence") or "").strip()

            # 若存在聚合字段 evidence_sentences，优先保留完整证据列表，并回填首条到 evidence_sentence。
            if evidence_sentences_raw:
                evidence_sentences = evidence_sentences_raw
            else:
                evidence_sentences = evidence_sentence

            parts = [p.strip() for p in re.split(r"\s*\|\|\s*", evidence_sentences, maxsplit=0) if p and p.strip()]
            evidence_sentence = parts[0] if parts else ""

            source_document = (row.get("source_documents") or "").strip()
            page = (row.get("pages") or "").strip()
            # 关系属性仅写入首个文档与页码；完整列表仍保留在源 CSV。
            if "|" in source_document:
                source_document = source_document.split("|", 1)[0].strip()
            if "|" in page:
                page = page.split("|", 1)[0].strip()
            confidence = (row.get("confidence") or "").strip()

            if relation_type not in allowed_relation_types:
                raise ValueError(f"第 {idx} 行关系类型非法: {relation_type}")
            # 单一最终图谱策略：导出阶段不自动补建端点节点
            if head_key not in node_map:
                raise ValueError(f"第 {idx} 行 head 未在最终实体表中找到: {head_key}")
            if tail_key not in node_map:
                raise ValueError(f"第 {idx} 行 tail 未在最终实体表中找到: {tail_key}")
            if not evidence_sentence:
                raise ValueError(f"第 {idx} 行 evidence_sentence 为空")

            relationships.append(
                {
                    "start_id": node_map[head_key],
                    "end_id": node_map[tail_key],
                    "type": relation_type,
                    "evidence_sentence": evidence_sentence,
                    # 多条证据仍以 `||` 分隔写入；后端再拆分为列表供前端展示
                    "evidence_sentences": evidence_sentences,
                    "source_document": source_document,
                    "page": page,
                    "confidence": confidence,
                }
            )

    return relationships


def write_csv(path: Path, rows: List[dict], fieldnames: List[str]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def validate_export(rows_nodes: List[dict], rows_relationships: List[dict]) -> None:
    node_ids = {row["node_id"] for row in rows_nodes}
    if len(node_ids) != len(rows_nodes):
        raise ValueError("节点 node_id 出现重复")
    if any(not row["node_id"] for row in rows_nodes):
        raise ValueError("节点存在空 node_id")
    if any(not row["start_id"] or not row["end_id"] for row in rows_relationships):
        raise ValueError("关系存在空 start_id/end_id")
    if any(row["start_id"] not in node_ids or row["end_id"] not in node_ids for row in rows_relationships):
        raise ValueError("关系 start_id/end_id 未在节点表中找到")


def main() -> None:
    allowed_relation_types = load_allowed_relation_types()
    nodes, node_map = read_entities()
    relationships = read_relations(nodes=nodes, node_map=node_map, allowed_relation_types=allowed_relation_types)
    validate_export(rows_nodes=nodes, rows_relationships=relationships)

    write_csv(
        NODES_PATH,
        nodes,
        ["node_id", "name", "label", "aliases", "source_docs", "description"],
    )
    write_csv(
        RELATIONSHIPS_PATH,
        relationships,
        [
            "start_id",
            "end_id",
            "type",
            "evidence_sentence",
            "evidence_sentences",
            "source_document",
            "page",
            "confidence",
        ],
    )

    print(f"导出完成: nodes={len(nodes)}, relationships={len(relationships)}")
    print(f"节点文件: {NODES_PATH}")
    print(f"关系文件: {RELATIONSHIPS_PATH}")


if __name__ == "__main__":
    main()
