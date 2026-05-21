from __future__ import annotations

import pathlib
import re
import sys
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union

from neo4j import GraphDatabase
from neo4j.graph import Node, Relationship

# 使用 pathlib.Path 全名，避免与 neo4j.graph.Path 同名冲突
_SRC = pathlib.Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from utils.neo4j_utils import load_neo4j_credentials


@dataclass(frozen=True)
class Neo4jConfig:
    uri: str
    user: str
    password: str


def load_neo4j_config() -> Neo4jConfig:
    uri, user, password = load_neo4j_credentials()
    return Neo4jConfig(uri=uri, user=user, password=password)


NodeLike = Union[Node, Dict[str, Any]]


def _node_id_from_props(props: Dict[str, Any]) -> str:
    v = props.get("node_id") or props.get("id") or props.get("name")
    return str(v) if v is not None else ""


def _node_to_dict(n: NodeLike, labels: Optional[List[str]] = None) -> Dict[str, Any]:
    if isinstance(n, dict):
        props = dict(n)
        node_id = _node_id_from_props(props) or str(props.get("_element_id") or "")
        node_labels: List[str] = []
        if labels:
            node_labels = list(labels)
            if list(node_labels) == ["Entity"] and props.get("label"):
                node_labels = [str(props.get("label"))]
        else:
            lab = props.get("label") or props.get("labels")
            if isinstance(lab, list):
                node_labels = [str(x) for x in lab]
            elif lab:
                node_labels = [str(lab)]
        return {"id": node_id, "name": props.get("name"), "labels": node_labels, "properties": props}

    props = dict(n)
    node_id = _node_id_from_props(props) or str(n.element_id)
    node_labels = list(labels) if labels else list(n.labels)
    return {"id": node_id, "name": props.get("name"), "labels": node_labels, "properties": props}


def _rel_to_dict(r: Relationship) -> Dict[str, Any]:
    props = dict(r)
    return {
        "id": str(props.get("rel_id") or r.element_id),
        "type": r.type,
        "start": str(r.start_node.element_id),
        "end": str(r.end_node.element_id),
        "properties": props,
    }


def _graph_from_rows(
    rows: Iterable[Tuple[Dict[str, Any], str, Dict[str, Any], Dict[str, Any], bool]]
) -> Dict[str, Any]:
    nodes_by_id: Dict[str, Dict[str, Any]] = {}
    links: List[Dict[str, Any]] = []
    for a, rtype, b, rprops, is_outgoing in rows:
        if not a or not b or not rtype:
            continue
        a_node = _node_to_dict(a, labels=[a.get("label")] if a.get("label") else None)
        b_node = _node_to_dict(b, labels=[b.get("label")] if b.get("label") else None)
        nodes_by_id.setdefault(a_node["id"], a_node)
        nodes_by_id.setdefault(b_node["id"], b_node)
        head_node = a_node if is_outgoing else b_node
        tail_node = b_node if is_outgoing else a_node
        props = dict(rprops or {})
        links.append(
            {
                "source": a_node["id"],
                "target": b_node["id"],
                "type": rtype,
                "relation_type": rtype,
                "head_name": head_node.get("name"),
                "tail_name": tail_node.get("name"),
                "evidence_sentence": props.get("evidence_sentence"),
                "source_document": props.get("source_document"),
                "page": props.get("page"),
                "confidence": props.get("confidence"),
            }
        )
    return {"nodes": list(nodes_by_id.values()), "links": links}


class Neo4jService:
    """延迟创建 Neo4j 驱动：即使未设置 NEO4J_PASSWORD，FastAPI 进程仍能启动并监听端口。"""

    def __init__(self, config: Optional[Neo4jConfig] = None):
        self._explicit_config = config
        self._driver = None
        self._credential_error: Optional[str] = None

    def _ensure_driver(self) -> None:
        if self._driver is not None or self._credential_error is not None:
            return
        try:
            cfg = self._explicit_config or load_neo4j_config()
            self._driver = GraphDatabase.driver(cfg.uri, auth=(cfg.user, cfg.password))
        except RuntimeError as e:
            self._credential_error = str(e)
        except Exception as e:
            self._credential_error = f"Neo4j 驱动初始化失败: {e}"

    def close(self) -> None:
        if self._driver is not None:
            self._driver.close()
            self._driver = None

    def credential_issue(self) -> Optional[str]:
        self._ensure_driver()
        return self._credential_error

    def ping(self) -> bool:
        self._ensure_driver()
        if self._credential_error or self._driver is None:
            return False
        try:
            with self._driver.session() as s:
                s.run("RETURN 1 AS ok").single()
            return True
        except Exception:
            return False

    def get_stats(self) -> Dict[str, Any]:
        with self._driver.session() as s:
            node_count = s.run("MATCH (n) RETURN count(n) AS c").single()["c"]
            rel_count = s.run("MATCH ()-[r]->() RETURN count(r) AS c").single()["c"]
            entity_types = s.run(
                """
                MATCH (n)
                RETURN coalesce(n.label, 'Unknown') AS label, count(*) AS c
                ORDER BY c DESC
                """
            ).data()
            rel_types = s.run(
                """
                MATCH ()-[r]->()
                RETURN type(r) AS type, count(*) AS c
                ORDER BY c DESC
                """
            ).data()
            entity_type_count = s.run(
                "MATCH (n) RETURN count(DISTINCT coalesce(n.label,'Unknown')) AS c"
            ).single()["c"]
            relationship_type_count = s.run(
                "MATCH ()-[r]->() RETURN count(DISTINCT type(r)) AS c"
            ).single()["c"]
            evidence_count = s.run(
                """
                MATCH ()-[r]->()
                WHERE coalesce(r.evidence_sentences, r.evidence_sentence) IS NOT NULL
                RETURN count(r) AS c
                """
            ).single()["c"]
        return {
            "node_count": int(node_count),
            "relationship_count": int(rel_count),
            "entity_type_distribution": [
                {"label": r["label"], "count": int(r["c"])} for r in entity_types
            ],
            "relationship_type_distribution": [
                {"type": r["type"], "count": int(r["c"])} for r in rel_types
            ],
            "entity_type_count": int(entity_type_count),
            "relationship_type_count": int(relationship_type_count),
            "evidence_count": int(evidence_count),
            "evidence_coverage": (float(evidence_count) / float(rel_count)) if rel_count else 0.0,
        }

    def search_entities(self, name: str, limit: int = 20) -> List[Dict[str, Any]]:
        q = (name or "").strip()
        if not q:
            return []
        with self._driver.session() as s:
            rows = s.run(
                """
                MATCH (n)
                WHERE n.name CONTAINS $q
                RETURN properties(n) AS props, n.label AS label
                LIMIT $limit
                """,
                q=q,
                limit=int(limit),
            ).data()
        out: List[Dict[str, Any]] = []
        for r in rows:
            lab = r.get("label")
            out.append(_node_to_dict(r.get("props") or {}, labels=[lab] if lab else None))
        return out

    def get_neighbors(self, name: str, limit: int = 80) -> Dict[str, Any]:
        q = (name or "").strip()
        with self._driver.session() as s:
            data = s.run(
                """
                MATCH (n {name:$name})-[r]-(m)
                RETURN
                  properties(n) AS nprops,
                  n.label AS nlabel,
                  type(r) AS rtype,
                  properties(r) AS rprops,
                  properties(m) AS mprops,
                  m.label AS mlabel,
                  CASE WHEN startNode(r) = n THEN true ELSE false END AS is_outgoing
                LIMIT $limit
                """,
                name=q,
                limit=int(limit),
            ).values()
            if not data:
                data = s.run(
                    """
                    MATCH (n)-[r]-(m)
                    WHERE n.name CONTAINS $name
                    RETURN
                      properties(n) AS nprops,
                      n.label AS nlabel,
                      type(r) AS rtype,
                      properties(r) AS rprops,
                      properties(m) AS mprops,
                      m.label AS mlabel,
                      CASE WHEN startNode(r) = n THEN true ELSE false END AS is_outgoing
                    LIMIT $limit
                    """,
                    name=q,
                    limit=int(limit),
                ).values()
        rows = []
        for nprops, nlabel, rtype, rprops, mprops, mlabel, is_outgoing in data:
            n = dict(nprops or {})
            m = dict(mprops or {})
            if nlabel:
                n["label"] = nlabel
            if mlabel:
                m["label"] = mlabel
            rows.append((n, rtype, m, dict(rprops or {}), bool(is_outgoing)))
        center_name = q
        if rows:
            center_name = rows[0][0].get("name") or q
        return _graph_from_rows(rows) | {"center": center_name}

    def entity_relations(self, entity: str, limit: int = 120) -> Dict[str, Any]:
        q = (entity or "").strip()
        limit = int(limit)
        limit = max(1, min(limit, 400))
        with self._driver.session() as s:
            query = """
                MATCH (n {name:$entity})-[r]-(m)
                RETURN
                  properties(n) AS nprops,
                  n.label AS nlabel,
                  properties(m) AS mprops,
                  m.label AS mlabel,
                  type(r) AS rtype,
                  properties(r) AS rprops,
                  CASE WHEN startNode(r) = n THEN true ELSE false END AS is_outgoing
                LIMIT $limit
            """
            rows = s.run(query, entity=q, limit=limit).data()
            if not rows:
                rows = s.run(
                    """
                    MATCH (n)-[r]-(m)
                    WHERE n.name CONTAINS $entity
                    RETURN
                      properties(n) AS nprops,
                      n.label AS nlabel,
                      properties(m) AS mprops,
                      m.label AS mlabel,
                      type(r) AS rtype,
                      properties(r) AS rprops,
                      CASE WHEN startNode(r) = n THEN true ELSE false END AS is_outgoing
                    LIMIT $limit
                    """,
                    entity=q,
                    limit=limit,
                ).data()
            center_exists = s.run(
                "MATCH (n {name:$entity}) RETURN count(n) AS c", entity=q
            ).single()

        if not rows:
            return {
                "found": False,
                "entity": q,
                "exists": bool(center_exists and center_exists.get("c", 0) > 0),
                "nodes": [],
                "relationships": [],
            }

        nodes_by_id: Dict[str, Dict[str, Any]] = {}
        rels: List[Dict[str, Any]] = []
        for row in rows:
            nprops = dict(row.get("nprops") or {})
            mprops = dict(row.get("mprops") or {})
            nlabel = row.get("nlabel")
            mlabel = row.get("mlabel")
            if nlabel:
                nprops["label"] = nlabel
            if mlabel:
                mprops["label"] = mlabel
            center_node = _node_to_dict(nprops, labels=[nlabel] if nlabel else None)
            neighbor_node = _node_to_dict(mprops, labels=[mlabel] if mlabel else None)
            nodes_by_id[center_node["id"]] = center_node
            nodes_by_id[neighbor_node["id"]] = neighbor_node

            is_outgoing = bool(row.get("is_outgoing"))
            start_node = center_node if is_outgoing else neighbor_node
            end_node = neighbor_node if is_outgoing else center_node
            rprops = row.get("rprops") or {}

            rels.append(
                {
                    "id": str(rprops.get("rel_id") or ""),
                    "type": row.get("rtype"),
                    "start": str(start_node.get("id")),
                    "end": str(end_node.get("id")),
                    "head_name": start_node.get("name"),
                    "tail_name": end_node.get("name"),
                    "properties": rprops,
                }
            )

        return {
            "found": True,
            "entity": q,
            "nodes": list(nodes_by_id.values()),
            "relationships": rels,
        }

    def get_evidence(
        self, head: str, tail: str, relation: Optional[str] = None, limit: int = 50
    ) -> List[Dict[str, Any]]:
        with self._driver.session() as s:
            rows = s.run(
                """
                MATCH (h {name:$head})-[r]->(t {name:$tail})
                WHERE ($relation IS NULL OR type(r) = $relation)
                RETURN type(r) AS relation_type,
                       coalesce(r.evidence_sentences, r.evidence_sentence) AS evidence_sentences_raw,
                       r.source_document AS source_document,
                       r.page AS page,
                       r.confidence AS confidence
                LIMIT $limit
                """,
                head=head,
                tail=tail,
                relation=relation,
                limit=int(limit),
            ).data()
        out: List[Dict[str, Any]] = []
        for r in rows:
            ev_raw = r.get("evidence_sentences_raw")
            if isinstance(ev_raw, list):
                evidence_sentences = [str(x).strip() for x in ev_raw if str(x).strip()]
            elif ev_raw is None:
                evidence_sentences = []
            else:
                # 图数据库中单条字符串存储多条证据，使用 `||` 分隔。
                parts = [p.strip() for p in re.split(r"\s*\|\|\s*", str(ev_raw)) if p and p.strip()]
                evidence_sentences = parts
            out.append(
                {
                    "head": head,
                    "tail": tail,
                    "relation_type": r.get("relation_type"),
                    "evidence_sentences": evidence_sentences,
                    "source_document": r.get("source_document"),
                    "page": r.get("page"),
                    "confidence": r.get("confidence"),
                }
            )
        return out

