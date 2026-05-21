"""Neo4j 批量导入辅助：CSV 读取、分批与环境变量连接配置。"""

from __future__ import annotations

import csv
import os
from pathlib import Path
from typing import Iterable, List, Tuple


def read_csv_dicts(path: Path) -> List[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def chunked_batches(items: List[dict], size: int) -> Iterable[List[dict]]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


def query_to_markdown(query: str) -> str:
    return "\n".join(line.rstrip() for line in query.strip().splitlines())


def load_neo4j_credentials() -> Tuple[str, str, str]:
    """
    从环境变量读取 Neo4j 连接信息。密码必须通过 NEO4J_PASSWORD 提供，避免在代码中写死。
    """
    uri = os.getenv("NEO4J_URI", "bolt://localhost:7687")
    user = os.getenv("NEO4J_USER", "neo4j")
    password = os.getenv("NEO4J_PASSWORD")
    if not password:
        raise RuntimeError(
            "未设置环境变量 NEO4J_PASSWORD。请在运行导入脚本前设置本机 Neo4j 密码，"
            "例如（PowerShell）：$env:NEO4J_PASSWORD='你的密码'"
        )
    return uri, user, password
