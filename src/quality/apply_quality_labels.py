from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT_DIR / "outputs"


RELATIONS_PATH = OUTPUT_DIR / "relations_final.csv"

# 以下关系类型在质控中按「有限弱语义」处理
WEAK_REL_TYPES = {"is_a", "compared_with", "has_trend", "belongs_to"}


@dataclass(frozen=True)
class Stats:
    total: int
    updated: int
    counts: dict[str, int]


def _safe_float(x: str) -> float | None:
    try:
        return float((x or "").strip())
    except Exception:
        return None


def relabel_quality_level(row: dict) -> str:
    rt = (row.get("relation_type") or "").strip()
    if rt in WEAK_REL_TYPES:
        return "limited_weak"

    rs = (row.get("review_status") or "").strip()
    if rs == "manually_accepted":
        return "manually_accepted"

    # 回补关系：以 recover_reason 为主判定信号，比历史标签更稳
    recover_reason = (row.get("recover_reason") or "").strip()
    old = (row.get("quality_level") or "").strip()
    is_recovered = ("recovered" in recover_reason) or old.startswith("recovered") or old == "recovered"

    conf = _safe_float(row.get("confidence") or "")
    try:
        ev_cnt = int((row.get("evidence_count") or "").strip() or "0")
    except Exception:
        ev_cnt = 0

    # 证据与置信度足够高的回补边可上调为 evidence_supported 或 core，其余仍归 recovered
    if is_recovered:
        if conf is not None and conf >= 0.85:
            return "core"
        if conf is not None and conf >= 0.75 and ev_cnt >= 1:
            return "evidence_supported"
        return "recovered"

    # 非回补关系按置信度分档为 core 或 evidence_supported
    if conf is not None and conf >= 0.85:
        return "core"
    return "evidence_supported"


def main() -> None:
    if not RELATIONS_PATH.exists():
        raise FileNotFoundError(str(RELATIONS_PATH))

    with RELATIONS_PATH.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
        fieldnames = list(rows[0].keys()) if rows else []

    if not rows:
        raise RuntimeError("relations_final.csv is empty")

    if "quality_level" not in fieldnames:
        raise RuntimeError("relations_final.csv missing required column: quality_level")

    updated = 0
    counts: dict[str, int] = {}
    for r in rows:
        new_level = relabel_quality_level(r)
        old_level = (r.get("quality_level") or "").strip()
        r["quality_level"] = new_level
        if new_level != old_level:
            updated += 1
        counts[new_level] = counts.get(new_level, 0) + 1

    with RELATIONS_PATH.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

    print("relabel done")
    print("file:", RELATIONS_PATH)
    print("total:", len(rows))
    print("updated:", updated)
    for k in sorted(counts.keys()):
        print(f"- {k}: {counts[k]}")


if __name__ == "__main__":
    main()

