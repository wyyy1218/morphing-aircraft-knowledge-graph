from __future__ import annotations

import csv
import shutil
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "outputs"
QLOG = OUT / "quality_logs"
DICT = ROOT / "data" / "dictionaries"

CONTROL_REL_TYPES = {
    "uses_control_method",
    "suitable_for_condition",
    "solves_problem",
    "improves_metric",
    "validated_by",
    "depends_on",
}
CONTROL_WHITELIST = {
    "模型预测控制",
    "自学习控制",
    "鲁棒控制",
    "自适应控制",
    "增益调度控制",
    "滑模控制",
    "姿态控制",
    "控制分配",
    "飞行控制律",
    "线性变参数控制",
    "非线性控制",
    "控制器",
    "最优控制",
    "容错控制",
    "反馈控制",
    "轨迹跟踪控制",
    "姿态跟踪控制",
    "扰动抑制控制",
}
BAD_FRAGMENTS = {
    "直起降模式开展了控制方法",
    "面优于线性变参数控制方法",
    "体的动力学方程及控制方法",
    "改变变体过程中的控制策略",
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


def good_evidence(text: str) -> bool:
    t = (text or "").strip()
    if len(t) < 12 or len(t) > 180:
        return False
    if any(x in t for x in BAD_FRAGMENTS):
        return False
    return True


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    entities_path = OUT / "entities_final.csv"
    relations_path = OUT / "relations_final.csv"
    relations_raw_path = OUT / "relations_raw.csv"
    domain_patch = DICT / "domain_terms_control_patch.csv"

    entities = read_csv(entities_path)
    relations = read_csv(relations_path)
    relations_raw = read_csv(relations_raw_path)
    patch_rows = read_csv(domain_patch)

    if not entities or not relations or not relations_raw:
        raise RuntimeError("missing required inputs for control subgraph recovery")

    now = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = OUT / "quality_logs" / "snapshots_before_control_recovery"
    backup_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(entities_path, backup_dir / f"entities_final_snapshot_{now}.csv")
    shutil.copyfile(relations_path, backup_dir / f"relations_final_snapshot_{now}.csv")

    entity_fields = list(entities[0].keys())
    relation_fields = list(relations[0].keys())
    entity_set = {
        ((r.get("entity_name") or "").strip(), (r.get("entity_type") or "").strip())
        for r in entities
    }

    patch_control = {
        (r.get("term") or "").strip()
        for r in patch_rows
        if (r.get("entity_type") or "").strip() == "ControlMethod" and (r.get("term") or "").strip()
    }
    all_control_names = CONTROL_WHITELIST | patch_control

    added_entities: list[dict] = []
    next_entity_idx = len(entities) + 1
    for name in sorted(all_control_names):
        key = (name, "ControlMethod")
        if key in entity_set:
            continue
        new_row = {
            "entity_id": f"EFR_{next_entity_idx:06d}",
            "entity_name": name,
            "entity_type": "ControlMethod",
            "aliases": "",
            "source_docs": "D002_patch",
            "mention_count": "1",
            "degree": "0",
            "quality_level": "recovered",
            "recover_reason": "control_whitelist_recovery",
            "review_status": "accepted",
        }
        for k in entity_fields:
            new_row.setdefault(k, "")
        entities.append(new_row)
        entity_set.add(key)
        added_entities.append(new_row)
        next_entity_idx += 1

    existing_rel_keys = {
        (
            (r.get("head_name") or "").strip(),
            (r.get("head_type") or "").strip(),
            (r.get("relation_type") or "").strip(),
            (r.get("tail_name") or "").strip(),
            (r.get("tail_type") or "").strip(),
        )
        for r in relations
    }
    grouped: dict[tuple[str, str, str, str, str], dict] = {}
    for r in relations_raw:
        key = (
            (r.get("head_name") or "").strip(),
            (r.get("head_type") or "").strip(),
            (r.get("relation_type") or "").strip(),
            (r.get("tail_name") or "").strip(),
            (r.get("tail_type") or "").strip(),
        )
        if not all(key):
            continue
        h, ht, rt, t, tt = key
        if rt not in CONTROL_REL_TYPES:
            continue
        if "ControlMethod" not in {ht, tt} and h not in all_control_names and t not in all_control_names:
            continue
        ev = (r.get("evidence_sentence") or "").strip()
        if not good_evidence(ev):
            continue
        conf = float((r.get("confidence") or "0").strip() or 0.0)
        old = grouped.get(key)
        if old is None or conf > float((old.get("confidence") or "0").strip() or 0.0):
            grouped[key] = r

    added_relations: list[dict] = []
    next_rel_idx = len(relations) + 1
    for key, raw in grouped.items():
        if key in existing_rel_keys:
            continue
        h, ht, rt, t, tt = key
        if (h, ht) not in entity_set or (t, tt) not in entity_set:
            continue
        conf = float((raw.get("confidence") or "0").strip() or 0.0)
        row = {
            "relation_id": f"RFR_{next_rel_idx:06d}",
            "head_name": h,
            "head_type": ht,
            "relation_type": rt,
            "tail_name": t,
            "tail_type": tt,
            "source_documents": (raw.get("doc_id") or "").strip(),
            "pages": (raw.get("page") or "").strip(),
            "evidence_sentences": (raw.get("evidence_sentence") or "").strip(),
            "evidence_count": "1",
            "extract_methods": (raw.get("extract_method") or "").strip() or "rule_pattern",
            "confidence": f"{max(0.65, conf):.2f}",
            "quality_score": "0.6800",
            "quality_level": "recovered_B",
            "recover_reason": "control_subgraph_recovery",
            "review_status": "accepted",
        }
        for k in relation_fields:
            row.setdefault(k, "")
        relations.append(row)
        added_relations.append(row)
        next_rel_idx += 1

    degree_counter: Counter[tuple[str, str]] = Counter()
    for r in relations:
        degree_counter[((r.get("head_name") or "").strip(), (r.get("head_type") or "").strip())] += 1
        degree_counter[((r.get("tail_name") or "").strip(), (r.get("tail_type") or "").strip())] += 1
    for e in entities:
        e["degree"] = str(degree_counter.get(((e.get("entity_name") or "").strip(), (e.get("entity_type") or "").strip()), 0))

    control_method_count = sum(1 for e in entities if (e.get("entity_type") or "").strip() == "ControlMethod")
    control_rel_count = sum(1 for r in relations if (r.get("relation_type") or "").strip() in CONTROL_REL_TYPES)

    method_rel_counter: defaultdict[str, int] = defaultdict(int)
    for r in relations:
        if (r.get("relation_type") or "").strip() not in CONTROL_REL_TYPES:
            continue
        if (r.get("head_type") or "").strip() == "ControlMethod":
            method_rel_counter[(r.get("head_name") or "").strip()] += 1
        if (r.get("tail_type") or "").strip() == "ControlMethod":
            method_rel_counter[(r.get("tail_name") or "").strip()] += 1
    method_ge2 = sum(1 for _, c in method_rel_counter.items() if c >= 2)

    write_csv(entities_path, entity_fields, entities)
    write_csv(relations_path, relation_fields, relations)

    case_path = QLOG / "control_subgraph_cases.csv"
    case_fields = relation_fields
    write_csv(case_path, case_fields, added_relations[:80])

    report_path = QLOG / "control_subgraph_recovery_report.md"
    lines = [
        "# 控制子图扩容报告",
        "",
        f"- 时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 新增 ControlMethod 实体：{len(added_entities)}",
        f"- 新增控制相关关系：{len(added_relations)}",
        f"- ControlMethod 实体总数：{control_method_count}",
        f"- 控制相关关系总数：{control_rel_count}",
        f"- 至少两条关系的控制方法数量：{method_ge2}",
        "",
        "## 输出",
        "",
        f"- `{case_path.as_posix()}`",
        f"- `{report_path.as_posix()}`",
    ]
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"[OK] control_subgraph entities +{len(added_entities)}")
    print(f"[OK] control_subgraph relations +{len(added_relations)}")
    print(f"[OK] control methods={control_method_count}, control relations={control_rel_count}")


if __name__ == "__main__":
    main()
