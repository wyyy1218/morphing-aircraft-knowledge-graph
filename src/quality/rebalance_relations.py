from __future__ import annotations

import csv
import re
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "outputs"
QLOG = OUT / "quality_logs"


@dataclass(frozen=True)
class RelRow:
    raw: dict
    relation_type: str
    head_key: tuple[str, str]
    tail_key: tuple[str, str]
    evidence_text: str
    review_status: str


def read_entities_final(path: Path) -> set[tuple[str, str]]:
    s: set[tuple[str, str]] = set()
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            name = (r.get("entity_name") or "").strip()
            et = (r.get("entity_type") or "").strip()
            if name and et:
                s.add((name, et))
    return s


def get_evidence(row: dict) -> str:
    ev = (row.get("evidence_sentence") or "").strip()
    if ev:
        return ev
    # 优化后关系表以 evidence_sentences 聚合，分隔符为 `||`（两侧可带空格）
    evs = (row.get("evidence_sentences") or "").strip()
    if not evs:
        return ""
    # 按 `||` 切分首条证据，忽略两侧空格
    parts = re.split(r"\s*\|\|\s*", evs, maxsplit=1)
    return (parts[0] or "").strip()


def contains_any(text: str, keywords: list[str]) -> bool:
    return any(k in text for k in keywords if k)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")

    relations_path = OUT / "relations_final.csv"
    entities_path = OUT / "entities_final.csv"
    if not relations_path.exists():
        raise FileNotFoundError(relations_path)
    if not entities_path.exists():
        raise FileNotFoundError(entities_path)

    allowed_endpoints = read_entities_final(entities_path)

    # 弱语义关系触发词（与方案文档一致）
    isa_triggers = ["属于", "是一种", "可分为", "包括", "主要包括", "分为", "类型", "类别"]
    cmp_triggers = ["相比", "对比", "比较", "优于", "低于", "高于", "不同于", "相较于", "分别"]
    trend_triggers = ["发展趋势", "未来发展", "研究方向", "发展方向", "关键技术", "瓶颈", "挑战", "展望"]

    protect_types = {
        "adopts_morphing_mode",
        "has_configuration",
        "has_part",
        "based_on_mechanism",
        "driven_by",
        "uses_control_method",
        "suitable_for_condition",
        "improves_metric",
        "reduces_metric",
        "affects_metric",
        "introduces_constraint",
        "validated_by",
    }

    QLOG.mkdir(parents=True, exist_ok=True)
    archive_dir = OUT / "quality_logs" / "snapshots_before_relation_rebalance"
    archive_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = archive_dir / f"relations_final_snapshot_{ts}.csv"
    backup.write_text(relations_path.read_text(encoding="utf-8-sig"), encoding="utf-8-sig")

    kept_rows: list[dict] = []
    drop_reasons: Counter[str] = Counter()
    before_rtypes: Counter[str] = Counter()

    with relations_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        if not fieldnames:
            raise ValueError("relations_final.csv 空表头")
        for row in reader:
            rtype = (row.get("relation_type") or "").strip()
            before_rtypes[rtype] += 1

            head_key = ((row.get("head_name") or "").strip(), (row.get("head_type") or "").strip())
            tail_key = ((row.get("tail_name") or "").strip(), (row.get("tail_type") or "").strip())
            if head_key not in allowed_endpoints or tail_key not in allowed_endpoints:
                drop_reasons["endpoint_not_in_entities_final"] += 1
                continue

            status = (row.get("review_status") or "").strip()
            if status == "pending_review":
                drop_reasons["pending_review_drop"] += 1
                continue

            ev = get_evidence(row)
            if not ev:
                drop_reasons["empty_evidence"] += 1
                continue

            # 弱语义关系再平衡；工程事实类关系类型受保护不裁剪
            if rtype not in protect_types:
                if rtype == "is_a" and not contains_any(ev, isa_triggers):
                    drop_reasons["is_a_no_trigger"] += 1
                    continue
                if rtype == "compared_with" and not contains_any(ev, cmp_triggers):
                    drop_reasons["compared_with_no_trigger"] += 1
                    continue
                if rtype == "has_trend" and not contains_any(ev, trend_triggers):
                    drop_reasons["has_trend_no_trigger"] += 1
                    continue

            kept_rows.append(row)

    # 用再平衡后的关系集覆盖 relations_final.csv
    with relations_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(kept_rows)

    after_rtypes = Counter((r.get("relation_type") or "").strip() for r in kept_rows)
    weak_sum_before = sum(before_rtypes.get(t, 0) for t in ("is_a", "compared_with", "has_trend"))
    weak_sum_after = sum(after_rtypes.get(t, 0) for t in ("is_a", "compared_with", "has_trend"))
    before_total = sum(before_rtypes.values())
    after_total = sum(after_rtypes.values())
    weak_ratio_before = (weak_sum_before / before_total) if before_total else 0.0
    weak_ratio_after = (weak_sum_after / after_total) if after_total else 0.0

    report = QLOG / "relation_rebalance_report.md"
    lines: list[str] = []
    lines.append("# 关系重平衡报告")
    lines.append("")
    lines.append(f"- 时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"- 输入/输出：`{relations_path.as_posix()}`（原文件已备份到 `{backup.as_posix()}`）")
    lines.append("")
    lines.append("## 1) 关系数量与弱语义占比")
    lines.append("")
    lines.append("| 指标 | before | after |")
    lines.append("|---|---:|---:|")
    lines.append(f"| 关系总数 | {before_total} | {after_total} |")
    lines.append(f"| is_a | {before_rtypes.get('is_a', 0)} | {after_rtypes.get('is_a', 0)} |")
    lines.append(f"| compared_with | {before_rtypes.get('compared_with', 0)} | {after_rtypes.get('compared_with', 0)} |")
    lines.append(f"| has_trend | {before_rtypes.get('has_trend', 0)} | {after_rtypes.get('has_trend', 0)} |")
    lines.append(f"| 弱语义三类合计占比 | {weak_ratio_before:.2%} | {weak_ratio_after:.2%} |")
    lines.append("")
    lines.append("## 2) 删除原因统计 Top10")
    lines.append("")
    lines.append("| reason | count |")
    lines.append("|---|---:|")
    for reason, cnt in drop_reasons.most_common(10):
        lines.append(f"| {reason} | {cnt} |")
    lines.append("")
    lines.append("## 3) 关系类型覆盖")
    lines.append("")
    lines.append(f"- before 覆盖：{len([k for k, v in before_rtypes.items() if v > 0])} 类")
    lines.append(f"- after 覆盖：{len([k for k, v in after_rtypes.items() if v > 0])} 类")
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"[OK] relations_final.csv rebalanced: {before_total} -> {after_total}")
    print(f"[OK] report: {report}")


if __name__ == "__main__":
    main()

