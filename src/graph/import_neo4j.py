from __future__ import annotations

import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import List

from neo4j import GraphDatabase

ROOT_DIR = Path(__file__).resolve().parents[2]
try:
    from dotenv import load_dotenv

    _backend_env = ROOT_DIR / "app" / "backend_fastapi"
    load_dotenv(_backend_env / ".env.local")
    load_dotenv(_backend_env / ".env")
except ImportError:
    pass

_SRC = Path(__file__).resolve().parents[1]
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from utils.neo4j_utils import (
    chunked_batches,
    load_neo4j_credentials,
    query_to_markdown,
    read_csv_dicts,
)


OUTPUT_DIR = ROOT_DIR / "outputs"
NODES_PATH = OUTPUT_DIR / "neo4j_nodes.csv"
RELATIONSHIPS_PATH = OUTPUT_DIR / "neo4j_relationships.csv"
IMPORT_LOG_PATH = OUTPUT_DIR / "neo4j_import_log.txt"


def main() -> None:
    uri, user, password = load_neo4j_credentials()
    batch_size = int(os.getenv("NEO4J_BATCH_SIZE", "500"))

    nodes = read_csv_dicts(NODES_PATH)
    relationships = read_csv_dicts(RELATIONSHIPS_PATH)
    q1 = """
    MATCH (n)
    RETURN coalesce(n.label, 'Unknown') AS label, count(n) AS cnt
    ORDER BY cnt DESC
    """
    q2 = "MATCH ()-[r]->() RETURN type(r) AS rel_type, count(r) AS cnt ORDER BY cnt DESC"
    q3 = """
    MATCH p=(a {name:"模型预测控制"})-[*1..3]-(b)
    RETURN p LIMIT 20
    """
    q4 = """
    MATCH p=(a {name:"折叠构型"})-[*1..3]-(b {name:"升阻比"})
    RETURN p LIMIT 20
    """
    q5 = """
    MATCH (a)-[r]->(b)
    WHERE r.evidence_sentence IS NOT NULL
    RETURN a.name AS head, type(r) AS rel_type, b.name AS tail, r.evidence_sentence AS evidence_sentence, r.source_document AS source_document
    LIMIT 20
    """

    driver = GraphDatabase.driver(uri, auth=(user, password))
    res1: List[dict] = []
    res2: List[dict] = []
    res3: List[dict] = []
    res4: List[dict] = []
    res5: List[dict] = []
    node_count = 0
    rel_count = 0
    status = "success"
    error_message = ""
    try:
        with driver.session() as session:
            session.run("MATCH (n) DETACH DELETE n")
            session.run("CREATE CONSTRAINT entity_node_id_unique IF NOT EXISTS FOR (n:Entity) REQUIRE n.node_id IS UNIQUE")

            for batch in chunked_batches(nodes, batch_size):
                session.run(
                    """
                    UNWIND $rows AS row
                    CREATE (n:Entity {
                      node_id: row.node_id,
                      name: row.name,
                      label: row.label,
                      aliases: row.aliases,
                      source_docs: row.source_docs,
                      description: row.description
                    })
                    """,
                    rows=batch,
                )

            rel_type_pattern = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
            for row in relationships:
                rel_type = row["type"]
                if not rel_type_pattern.match(rel_type):
                    raise ValueError(f"非法关系类型，无法创建动态关系: {rel_type}")
                session.run(
                    f"""
                    MATCH (a:Entity {{node_id: $start_id}})
                    MATCH (b:Entity {{node_id: $end_id}})
                    CREATE (a)-[r:`{rel_type}` {{
                      evidence_sentence: $evidence_sentence,
                      evidence_sentences: $evidence_sentences,
                      source_document: $source_document,
                      page: $page,
                      confidence: toFloat($confidence)
                    }}]->(b)
                    """,
                    start_id=row["start_id"],
                    end_id=row["end_id"],
                    evidence_sentence=row.get("evidence_sentence", ""),
                    evidence_sentences=row.get("evidence_sentences", ""),
                    source_document=row.get("source_document", ""),
                    page=row.get("page", ""),
                    confidence=row.get("confidence", "0"),
                )

            res1 = [dict(r) for r in session.run(q1)]
            res2 = [dict(r) for r in session.run(q2)]
            res3 = [dict(r) for r in session.run(q3)]
            res4 = [dict(r) for r in session.run(q4)]
            res5 = [dict(r) for r in session.run(q5)]

            node_count = session.run("MATCH (n) RETURN count(n) AS c").single()["c"]
            rel_count = session.run("MATCH ()-[r]->() RETURN count(r) AS c").single()["c"]
    except Exception as exc:
        status = "failed"
        error_message = str(exc)
    finally:
        driver.close()

    lines = [
        f"执行状态: {status}",
        f"执行时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"连接地址: {uri}",
        f"连接用户: {user}",
        f"导入节点数: {len(nodes)}",
        f"导入关系数: {len(relationships)}",
        f"Neo4j节点统计: {node_count}",
        f"Neo4j关系统计: {rel_count}",
        f"错误信息: {error_message}" if error_message else "错误信息: 无",
        "",
        "[Query1] 节点标签统计",
        query_to_markdown(q1),
        f"结果条数: {len(res1)}",
        str(res1[:10]),
        "",
        "[Query2] 关系类型统计",
        query_to_markdown(q2),
        f"结果条数: {len(res2)}",
        str(res2[:10]),
        "",
        "[Query3] 模型预测控制 1-3 跳邻域",
        query_to_markdown(q3),
        f"结果条数: {len(res3)}",
        "",
        "[Query4] 折叠构型 到 升阻比 路径",
        query_to_markdown(q4),
        f"结果条数: {len(res4)}",
        "",
        "[Query5] 证据句追溯查询",
        query_to_markdown(q5),
        f"结果条数: {len(res5)}",
        str(res5[:5]),
    ]
    IMPORT_LOG_PATH.write_text("\n".join(lines), encoding="utf-8")

    if status == "success":
        print(f"Neo4j导入完成: nodes={node_count}, relationships={rel_count}")
    else:
        print(f"Neo4j导入失败: {error_message}")
    print(f"日志文件: {IMPORT_LOG_PATH}")


if __name__ == "__main__":
    main()
