"""基于 relations_raw 与 entities_final 生成经互斥与聚合优化后的关系表（中间产物，供后续质控脚本使用）。"""

from __future__ import annotations

import csv
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import yaml

_SRC = Path(__file__).resolve().parents[1]
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from utils.type_registry import load_relation_patterns, load_relation_priority_and_conflict

ROOT = Path(__file__).resolve().parents[2]


def _load_name_map() -> dict[tuple[str, str], str]:
    p = ROOT / "outputs" / "entities_normalized.csv"
    m: dict[tuple[str, str], str] = {}
    with p.open("r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            raw = (r.get("entity_name") or "").strip()
            et = (r.get("entity_type") or "").strip()
            can = (r.get("canonical_name") or raw).strip()
            m[(raw, et)] = can
    return m


def _load_rules() -> dict:
    y = ROOT / "config" / "final_graph_quality_rules.yaml"
    with y.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _load_domain() -> set[tuple[str, str]]:
    s: set[tuple[str, str]] = set()
    for name in ("domain_terms.csv", "domain_terms_control_patch.csv"):
        p = ROOT / "data" / "dictionaries" / name
        if not p.exists():
            continue
        with p.open("r", encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                t, e = (r.get("term") or "").strip(), (r.get("entity_type") or "").strip()
                if t and e:
                    s.add((t, e))
    return s


def _priority_score(priority_by_type: dict[str, int], rtype: str) -> float:
    lv = int(priority_by_type.get(rtype, 7))
    return max(0.0, (8.0 - min(lv, 7)) / 7.0)


def _apply_mutex_on_group(
    items: list[dict],
    pri_cfg: dict,
) -> list[dict]:
    """items: 同 (sentence_id, h, ht, t, tt) 的多条候选（已同向）。"""
    if len(items) <= 1:
        return items
    priority_by_type = pri_cfg["priority_by_type"]
    groups = pri_cfg.get("mutual_exclusion_groups", [])

    types = [x["relation_type"] for x in items]
    drop_idx: set[int] = set()

    for g in groups:
        gtypes = g.get("types") or []
        if not gtypes or len(gtypes) < 2:
            continue
        policy = g.get("policy", "")
        pos = [i for i, t in enumerate(types) if t in gtypes]
        if len(pos) < 2:
            continue

        if policy == "prefer_type" and g.get("prefer"):
            pref = g["prefer"]
            for i in pos:
                if types[i] != pref:
                    drop_idx.add(i)
            continue

        if policy == "by_priority_and_confidence":
            best = None
            for i in pos:
                r = items[i]
                p = int(priority_by_type.get(r["relation_type"], 9))
                c = float(r["confidence"])
                key = (p, -c)
                if best is None or key < (best[0], best[1]):
                    best = (p, c, i)
            keep_i = best[2] if best else pos[0]
            for i in pos:
                if i != keep_i:
                    drop_idx.add(i)
            continue

        if policy == "drop_hierarchy_if_engineering":
            eng = set(g.get("engineering_types") or [])
            has_eng = any(types[i] in eng for i in pos)
            if not has_eng:
                continue
            for i in pos:
                if types[i] == "has_trend":
                    drop_idx.add(i)

    return [items[i] for i in range(len(items)) if i not in drop_idx]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ent_opt = ROOT / "outputs" / "entities_final.csv"
    rel_raw = ROOT / "outputs" / "relations_raw.csv"
    out_path = ROOT / "outputs" / "quality_logs" / "relations_after_optimization.csv"
    log_path = ROOT / "outputs" / "quality_logs" / "relation_optimization_report.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    allowed: set[tuple[str, str]] = set()
    with ent_opt.open("r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            a, b = (r.get("entity_name") or "").strip(), (r.get("entity_type") or "").strip()
            if a and b:
                allowed.add((a, b))
    name_map = _load_name_map()
    domain = _load_domain()
    rules = _load_rules()
    rr = (rules.get("relation_rules") or {}) if isinstance(rules, dict) else {}
    min_c_default = float(rr.get("min_confidence_default", 0.75))
    min_c_065 = 0.65
    allow_065 = bool(rr.get("allow_065_if_multi_evidence", True))
    min_ev_065 = int(rr.get("min_evidence_count_for_065", 2))

    patterns = load_relation_patterns(ROOT)
    type_cons = {p["relation_type"]: (set(p["head_types"] or []), set(p["tail_types"] or [])) for p in patterns}
    pri_cfg = load_relation_priority_and_conflict(ROOT)
    priority_by_type = pri_cfg["priority_by_type"]

    rows: list[dict] = []
    with rel_raw.open("r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            hn = name_map.get((r["head_name"], r["head_type"]), (r.get("head_name") or "").strip())
            ht = (r.get("head_type") or "").strip()
            tn = name_map.get((r["tail_name"], r["tail_type"]), (r.get("tail_name") or "").strip())
            tt = (r.get("tail_type") or "").strip()
            rtype = (r.get("relation_type") or "").strip()
            try:
                conf = float(r.get("confidence") or 0.0)
            except ValueError:
                conf = 0.0
            ev = (r.get("evidence_sentence") or "").strip()
            if not ev:
                continue
            if (hn, ht) not in allowed or (tn, tt) not in allowed:
                continue
            if hn == tn and ht == tt:
                continue
            if rtype in type_cons:
                ha, ta_ = type_cons[rtype]
                if ht not in ha or tt not in ta_:
                    continue
            rows.append(
                {
                    "head_name": hn,
                    "head_type": ht,
                    "relation_type": rtype,
                    "tail_name": tn,
                    "tail_type": tt,
                    "sentence_id": (r.get("sentence_id") or "").strip(),
                    "doc_id": (r.get("doc_id") or "").strip(),
                    "page": (r.get("page") or "").strip(),
                    "evidence_sentence": ev,
                    "confidence": conf,
                    "extract_method": (r.get("extract_method") or "").strip() or "rule_pattern",
                }
            )

    # 互斥：同一句、同一有向端点对上保留优先级最高的一条关系
    by_ep_sid: dict[tuple[str, str, str, str, str], list[dict]] = defaultdict(list)
    n_pre = 0
    for r in rows:
        if float(r["confidence"]) < min_c_065:
            continue
        n_pre += 1
        sid0 = (r["sentence_id"] or "").split("|", 1)[0]
        key = (sid0, r["head_name"], r["head_type"], r["tail_name"], r["tail_type"])
        by_ep_sid[key].append(r)

    after_mutex: list[dict] = []
    for _k, grp in by_ep_sid.items():
        for sub in _apply_mutex_on_group(grp, pri_cfg):
            after_mutex.append(sub)
    mutex_dropped = n_pre - len(after_mutex)

    # 聚合：先合入全部互斥后句级边，再在桶上应用置信度规则
    bucket: dict[tuple[str, str, str, str, str], dict] = {}
    for r in after_mutex:
        c = float(r["confidence"])
        if c < min_c_065:
            continue
        ckey = (r["head_name"], r["head_type"], r["relation_type"], r["tail_name"], r["tail_type"])
        b = bucket.get(ckey)
        if b is None:
            b = {
                "head_name": r["head_name"],
                "head_type": r["head_type"],
                "relation_type": r["relation_type"],
                "tail_name": r["tail_name"],
                "tail_type": r["tail_type"],
                "evs": [],
                "docs": set(),
                "pages": set(),
                "methods": set(),
                "max_c": 0.0,
                "confs": [],
            }
            bucket[ckey] = b
        ev = r["evidence_sentence"]
        if ev and ev not in b["evs"]:
            b["evs"].append(ev)
        b["docs"].add(r.get("doc_id", ""))
        p = (r.get("page") or "").strip()
        if p:
            b["pages"].add(p)
        b["methods"].add(r.get("extract_method", "rule"))
        c = float(r["confidence"])
        b["confs"].append(c)
        b["max_c"] = max(b["max_c"], c)

    out_rows: list[dict[str, Any]] = []
    n_reject_065 = 0
    for ckey, b in bucket.items():
        n_ev = len(b["evs"])
        max_c = b["max_c"]
        if max_c < min_c_065:
            n_reject_065 += 1
            continue
        if max_c < min_c_default and allow_065 and max_c >= min_c_065 and n_ev < min_ev_065 and max_c < 0.70:
            n_reject_065 += 1
            continue
        ev_score = min(1.0, math.log1p(n_ev) / math.log1p(5)) if n_ev else 0.0
        eq = 0.0
        for nm, et in ((b["head_name"], b["head_type"]), (b["tail_name"], b["tail_type"])):
            if (nm, et) in domain:
                eq += 0.5
        pq = _priority_score(priority_by_type, b["relation_type"])
        conf_n = b["max_c"]
        q = 0.5 * conf_n + 0.2 * ev_score + 0.2 * eq + 0.1 * pq
        if q < 0.0:
            q = 0.0
        if q > 1.0:
            q = 1.0
        out_rows.append(
            {
                "relation_id": f"RFO_{len(out_rows) + 1:06d}",
                "head_name": b["head_name"],
                "head_type": b["head_type"],
                "relation_type": b["relation_type"],
                "tail_name": b["tail_name"],
                "tail_type": b["tail_type"],
                "source_documents": " | ".join(sorted(x for x in b["docs"] if x)),
                "pages": " | ".join(sorted(b["pages"])),
                "evidence_sentences": " || ".join(b["evs"][:20]),
                "evidence_count": str(n_ev),
                "extract_methods": " | ".join(sorted(b["methods"])),
                "confidence": f"{b['max_c']:.2f}",
                "quality_score": f"{q:.4f}",
                "review_status": "pending_review" if q < 0.48 else "accepted",
            }
        )

    fieldnames = [
        "relation_id",
        "head_name",
        "head_type",
        "relation_type",
        "tail_name",
        "tail_type",
        "source_documents",
        "pages",
        "evidence_sentences",
        "evidence_count",
        "extract_methods",
        "confidence",
        "quality_score",
        "review_status",
    ]
    with out_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(out_rows)

    rtypes = Counter(r["relation_type"] for r in out_rows)
    bt = {t: 0 for t in ("belongs_to", "is_a", "compared_with")}
    for r in out_rows:
        for t in bt:
            if r["relation_type"] == t:
                bt[t] += 1
    with log_path.open("w", encoding="utf-8") as f:
        f.write("# 关系优化报告\n\n")
        f.write(f"- 输出行数：`relations_after_optimization.csv` = {len(out_rows)}\n")
        f.write(f"- 关系类型覆盖：{len(rtypes)} 类\n")
        f.write(f"- belongs_to / is_a / compared_with 条数：{bt}\n")
        f.write(f"- 因 0.65 多证据未达标丢弃：{n_reject_065}\n")
        f.write(f"- 互斥阶段估算丢弃：{mutex_dropped}\n")
    print(f"[OK] {out_path}  {len(out_rows)} rows")
    print(f"  relation types: {len(rtypes)}; belongs_to={bt['belongs_to']} is_a={bt['is_a']} compared_with={bt['compared_with']}")


if __name__ == "__main__":
    main()
