from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from dotenv import load_dotenv

# 本地 Neo4j 密码等放在本目录 `.env.local`（已 gitignore），避免每次手动 export。
_backend_dir = Path(__file__).resolve().parent
load_dotenv(_backend_dir / ".env.local")
load_dotenv(_backend_dir / ".env")

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from service import Neo4jService

app = FastAPI(title="KG Morphing Aircraft API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

neo4j = Neo4jService()


@app.get("/health")
def health() -> Dict[str, Any]:
    """进程存活探测（不访问 Neo4j）。前端若仅报连接被拒绝，可先访问此接口确认后端已启动。"""
    return {"ok": True, "service": "kg-morphing-aircraft-api"}


@app.on_event("shutdown")
def _shutdown() -> None:
    neo4j.close()


def _ensure_db() -> None:
    cred_msg = neo4j.credential_issue()
    if cred_msg:
        raise HTTPException(status_code=503, detail=cred_msg)
    if not neo4j.ping():
        raise HTTPException(
            status_code=503,
            detail=(
                "Neo4j 连接失败。请检查 NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD "
                "以及 Neo4j 是否已启动（默认 bolt://localhost:7687）。"
            ),
        )


@app.get("/stats")
def stats() -> Dict[str, Any]:
    _ensure_db()
    return {"ok": True, "data": neo4j.get_stats()}


@app.get("/entity/search")
def entity_search(name: str = Query(..., min_length=1), limit: int = 20) -> Dict[str, Any]:
    _ensure_db()
    limit = max(1, min(int(limit), 100))
    return {"ok": True, "data": neo4j.search_entities(name=name, limit=limit)}


@app.get("/entity/{name}/neighbors")
def entity_neighbors(name: str, limit: int = 80) -> Dict[str, Any]:
    _ensure_db()
    limit = max(1, min(int(limit), 300))
    return {"ok": True, "data": neo4j.get_neighbors(name=name, limit=limit)}


@app.get("/path")
def path(
    entity: Optional[str] = Query(None, min_length=1),
    source: Optional[str] = Query(None, min_length=1),
    target: Optional[str] = Query(None, min_length=1),
    limit: int = 120,
) -> Dict[str, Any]:
    _ensure_db()
    entity = (entity or source or target or "").strip()
    if not entity:
        raise HTTPException(
            status_code=422,
            detail="缺少实体参数。请使用 entity（兼容旧参数 source/target）。",
        )
    limit = max(1, min(int(limit), 400))
    return {"ok": True, "data": neo4j.entity_relations(entity=entity, limit=limit)}


@app.get("/evidence")
def evidence(
    head: str = Query(..., min_length=1),
    tail: str = Query(..., min_length=1),
    relation: Optional[str] = None,
    limit: int = 50,
) -> Dict[str, Any]:
    _ensure_db()
    limit = max(1, min(int(limit), 200))
    return {
        "ok": True,
        "data": neo4j.get_evidence(head=head, tail=tail, relation=relation, limit=limit),
    }

