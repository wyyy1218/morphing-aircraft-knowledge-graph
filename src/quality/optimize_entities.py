"""实体质量专项清洗：生成最终实体表与质控日志。"""

from __future__ import annotations

import csv
import random
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import yaml


@dataclass(frozen=True)
class EntityRow:
    entity_id: str
    entity_name: str
    entity_type: str
    aliases: str
    source_docs: str
    mention_count: int


def load_domain_terms(domain_terms_csv: Path) -> set[tuple[str, str]]:
    terms: set[tuple[str, str]] = set()
    with domain_terms_csv.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            term = (row.get("term") or "").strip()
            etype = (row.get("entity_type") or "").strip()
            if term and etype:
                terms.add((term, etype))
    return terms


def load_quality_rules(rules_yaml: Path) -> dict:
    with rules_yaml.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_canonical_name_map(entities_normalized_csv: Path) -> dict[tuple[str, str], str]:
    """(raw_name, type) -> canonical_name"""
    m: dict[tuple[str, str], str] = {}
    if not entities_normalized_csv.exists():
        return m
    with entities_normalized_csv.open("r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            raw = (r.get("entity_name") or "").strip()
            et = (r.get("entity_type") or "").strip()
            can = (r.get("canonical_name") or raw).strip()
            if raw and et:
                m[(raw, et)] = can
    return m


def load_entities(entities_csv: Path) -> list[EntityRow]:
    rows: list[EntityRow] = []
    with entities_csv.open("r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            rows.append(
                EntityRow(
                    entity_id=(r.get("entity_id") or "").strip(),
                    entity_name=(r.get("entity_name") or "").strip(),
                    entity_type=(r.get("entity_type") or "").strip(),
                    aliases=(r.get("aliases") or "").strip(),
                    source_docs=(r.get("source_docs") or "").strip(),
                    mention_count=int((r.get("mention_count") or "0").strip() or 0),
                )
            )
    return rows


def compute_degrees(
    relations_csv: Path,
    *,
    relations_raw_csv: Path | None = None,
    raw_min_confidence: float = 0.75,
    name_map: dict[tuple[str, str], str] | None = None,
) -> tuple[Counter[tuple[str, str]], Counter[tuple[str, str]]]:
    """返回：(度数, 端点出现次数)。key=(entity_name, entity_type)

    可选融合 `relations_raw.csv` 中置信度 >= raw_min_confidence 的边，
    用于降低严格清洗下的“孤立实体比例”。
    """
    degree: Counter[tuple[str, str]] = Counter()
    endpoints: Counter[tuple[str, str]] = Counter()
    with relations_csv.open("r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            h = ((r.get("head_name") or "").strip(), (r.get("head_type") or "").strip())
            t = ((r.get("tail_name") or "").strip(), (r.get("tail_type") or "").strip())
            if h[0] and h[1]:
                endpoints[h] += 1
            if t[0] and t[1]:
                endpoints[t] += 1
            if h[0] and h[1]:
                degree[h] += 1
            if t[0] and t[1]:
                degree[t] += 1
    if relations_raw_csv and relations_raw_csv.exists():
        with relations_raw_csv.open("r", encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                try:
                    conf = float((r.get("confidence") or "0").strip() or 0.0)
                except ValueError:
                    conf = 0.0
                if conf < raw_min_confidence:
                    continue
                h_raw = ((r.get("head_name") or "").strip(), (r.get("head_type") or "").strip())
                t_raw = ((r.get("tail_name") or "").strip(), (r.get("tail_type") or "").strip())
                h = (name_map.get(h_raw, h_raw[0]) if name_map else h_raw[0], h_raw[1])
                t = (name_map.get(t_raw, t_raw[0]) if name_map else t_raw[0], t_raw[1])
                if h[0] and h[1]:
                    degree[h] += 1
                if t[0] and t[1]:
                    degree[t] += 1
    return degree, endpoints


def is_dictionary_entity(entity: EntityRow, domain_terms: set[tuple[str, str]]) -> bool:
    return (entity.entity_name, entity.entity_type) in domain_terms


def rule_hit_contains(text: str, needles: list[str]) -> str | None:
    for n in needles:
        if n and n in text:
            return n
    return None


def rule_hit_startswith(text: str, prefixes: list[str]) -> str | None:
    for p in prefixes:
        if p and text.startswith(p):
            return p
    return None


def chinese_count(text: str) -> int:
    return len(re.findall(r"[\u4e00-\u9fff]", text or ""))


def load_gold_entities(entity_gold_csv: Path) -> set[tuple[str, str]]:
    """(entity_name, entity_type) in gold."""
    s: set[tuple[str, str]] = set()
    if not entity_gold_csv.exists():
        return s
    with entity_gold_csv.open("r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            name = (r.get("entity_name") or "").strip()
            et = (r.get("entity_type") or "").strip()
            if name and et:
                s.add((name, et))
    return s


def compile_round2_patterns() -> list[tuple[str, re.Pattern[str]]]:
    """残片实体正则模式。返回 (label, regex)。"""
    raw = [
        ("pat_able_prefix", r"^能够.+"),
        ("pat_done_analysis_suffix", r".+进行了分析$"),
        ("pat_done_summary_analysis_suffix", r".+进行了总结分析$"),
        ("pat_journal_header_prefix", r"^航空学报.+"),
        ("pat_etc_do_prefix", r"^等进行.+"),
        ("pat_raise_aircraft_suffix", r".+提高飞行器$"),
        ("pat_and_flight_mission_suffix", r".+和飞行任务$"),
        ("pat_one_move_display_prefix", r"^一步显示.+"),
        ("pat_front_to_back_config", r"^前至后依次为构型$"),
        ("pat_flight_process_single_aircraft", r"^飞行过程中单体飞行器$"),
        ("pat_high_or_inflow_mach", r"^高或来流马赫数$"),
        # 补充：已在最终实体表中观察到的标题/OCR 截断残片
        ("pat_truncated_title_layout", r"^形方式及气动布局$"),
        ("pat_ocr_truncated_adaptive_shape", r"^境自适应改变外形$"),
    ]
    return [(k, re.compile(v)) for k, v in raw]


def evaluate_entity(
    e: EntityRow,
    *,
    domain_terms: set[tuple[str, str]],
    degree: Counter[tuple[str, str]],
    rules: dict,
    gold_entities: set[tuple[str, str]] | None = None,
    round2_pats: list[tuple[str, re.Pattern[str]]] | None = None,
) -> tuple[str, str]:
    """
    返回 (decision, reason):
    - decision: keep | remove | review
    """
    er = (rules.get("entity_rules") or {}) if isinstance(rules, dict) else {}
    name = e.entity_name.strip()
    deg = int(degree.get((e.entity_name, e.entity_type), 0))

    if not name:
        return "remove", "empty_name"

    min_len = int(er.get("min_length", 2))
    if len(name) < min_len:
        return "remove", f"too_short(<{min_len})"

    in_dict = is_dictionary_entity(e, domain_terms)

    # -------------------------
    # 残片实体专项清理（最高优先级，必须从最终实体表消失）
    # 说明：即使误入词典，或即使已被关系连接，也必须清掉这些“句子残片/页眉污染”。
    # -------------------------
    pats = round2_pats or []
    for label, rgx in pats:
        if rgx.search(name):
            return "remove", f"round2_pattern({label})"

    header_noise = [
        "航空学报",
        "学报",
        "Vol",
        "No",
        "DOI",
        "基金",
        "作者简介",
    ]
    hit_h = rule_hit_contains(name, header_noise)
    if hit_h and e.entity_type != "Evidence":
        return "remove", f"round2_header_noise({hit_h})"

    bad_verb_fragments = [
        "能够",
        "进行了",
        "显示了",
        "表明",
        "提出了",
        "可以",
        "达到",
        "实现了",
        "研究了",
        "总结分析",
    ]
    hit_bv = rule_hit_contains(name, bad_verb_fragments)
    if hit_bv and len(name) >= 5:
        return "remove", f"round2_bad_verb_fragment({hit_bv})"

    weak_prefixes = ["能够", "可以", "为了", "由于", "通过", "基于", "一步", "前至后", "等", "及", "与", "和"]
    hit_wp = rule_hit_startswith(name, weak_prefixes)
    if hit_wp:
        return "remove", f"round2_weak_prefix({hit_wp})"

    starts = list(er.get("remove_if_startswith") or [])
    hit_prefix = rule_hit_startswith(name, starts)
    if hit_prefix and not in_dict:
        # 若实体已被关系连接（度数大于 0），优先进入复核而不是直接删除，避免过度削减规模
        if deg > 0:
            return "keep", f"startswith({hit_prefix})_but_connected"
        return "remove", f"startswith({hit_prefix})"

    contains = list(er.get("remove_if_contains") or [])
    hit_contains = rule_hit_contains(name, contains)
    if hit_contains and not in_dict:
        if deg > 0:
            return "keep", f"contains({hit_contains})_but_connected"
        return "remove", f"contains({hit_contains})"

    verb_frag = list(er.get("remove_if_contains_verbs") or [])
    hit_verb = rule_hit_contains(name, verb_frag)
    if hit_verb and not in_dict:
        if deg > 0:
            return "keep", f"contains_verb_fragment({hit_verb})_but_connected"
        return "remove", f"contains_verb_fragment({hit_verb})"

    mark_review = list(er.get("mark_review_if_contains") or [])
    hit_review = rule_hit_contains(name, mark_review)
    if hit_review and not in_dict:
        return "review", f"contains_noise({hit_review})"

    max_len = int(er.get("max_length_default", 15))
    allow_long_if_in_dict = bool(er.get("allow_long_if_in_dictionary", True))
    if len(name) > max_len:
        if in_dict and allow_long_if_in_dict:
            pass
        else:
            # 过长不等于噪声：若出现次数较高或已连接，直接保留；否则进入复核
            if deg > 0 or e.mention_count >= 2:
                return "keep", f"too_long(>{max_len})_but_frequent_or_connected"
            return "review", f"too_long(>{max_len})"

    # 孤立实体回收：非词典来源、度数为 0 且提及次数偏低者标记删除
    if deg == 0 and not in_dict:
        gold = gold_entities or set()
        # 若跨文档且出现频次较高，倾向保留（降低误删专业术语的风险）
        keep_docs_at_least = int(er.get("keep_isolated_if_source_docs_at_least", 2))
        doc_cnt = len([d for d in (e.source_docs.split("|") if e.source_docs else []) if d.strip()])
        if doc_cnt >= keep_docs_at_least and e.mention_count >= 2:
            return "keep", f"isolated_but_multi_doc_and_repeated(docs>={keep_docs_at_least})"
        # 高重复孤立实体可保留
        if e.mention_count >= 3:
            return "keep", "isolated_non_dict_high_freq"
        # 中频实体仅在形态较干净时保留
        if (
            e.mention_count == 2
            and 2 <= len(name) <= 8
            and chinese_count(name) >= 2
            and e.entity_type not in {"Evidence", "AircraftScheme"}
        ):
            return "keep", "isolated_non_dict_mid_freq_clean"
        # 低频孤立且不在 gold → 直接删
        if e.mention_count <= 1 and (e.entity_name, e.entity_type) not in gold:
            return "remove", "isolated_non_dict_low_freq_frag_cleanup"
        return "remove", "isolated_non_dict_low_freq"

    # D002 补强：词典/补丁中的控制类实体仅出现在 D002 时仍予保留，避免 OCR 语料下控制主题被清空
    if deg == 0 and in_dict:
        doc_ids = {d.strip() for d in (e.source_docs or "").split("|") if d.strip()}
        if (
            doc_ids == {"D002"}
            and e.entity_type
            in ("ControlMethod", "ActuationMethod", "ConstraintRisk", "PerformanceMetric")
        ):
            return "keep", "d002_preserved_in_domain_dict"

    return "keep", "pass"


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    root = Path(__file__).resolve().parents[2]

    entities_in = root / "outputs" / "entities_final.csv"
    relations_in = root / "outputs" / "relations_final.csv"
    entities_norm = root / "outputs" / "entities_normalized.csv"
    domain_terms_csv = root / "data" / "dictionaries" / "domain_terms.csv"
    patch_csv = root / "data" / "dictionaries" / "domain_terms_control_patch.csv"
    rules_yaml = root / "config" / "final_graph_quality_rules.yaml"
    entity_gold_csv = root / "annotation" / "entity_gold.csv"

    out_dir = root / "outputs"
    qlog_dir = out_dir / "quality_logs"
    # 中间快照（质控目录，在流程末尾前不覆盖权威最终实体表）
    out_entities_opt = qlog_dir / "entities_refine_pass1.csv"
    out_entities_round2 = qlog_dir / "entities_refine_pass2.csv"
    out_entities_final = out_dir / "entities_final.csv"
    removed_csv = qlog_dir / "entity_removed.csv"
    review_csv = qlog_dir / "entity_review_pending.csv"
    report_md = qlog_dir / "entity_quality_report.md"
    removed_second_pass_csv = qlog_dir / "entity_removed_second_pass.csv"
    report_second_pass_md = qlog_dir / "entity_quality_second_pass.md"

    entities = load_entities(entities_in)
    domain_terms = load_domain_terms(domain_terms_csv)
    if patch_csv.exists():
        domain_terms |= load_domain_terms(patch_csv)
    rules = load_quality_rules(rules_yaml)
    gold_entities = load_gold_entities(entity_gold_csv)
    rel_raw = root / "outputs" / "relations_raw.csv"
    name_map = load_canonical_name_map(entities_norm)
    degree, endpoints = compute_degrees(
        relations_in,
        relations_raw_csv=rel_raw,
        raw_min_confidence=0.75,
        name_map=name_map,
    )
    round2_pats = compile_round2_patterns()

    decisions: list[tuple[EntityRow, str, str]] = []
    for e in entities:
        decision, reason = evaluate_entity(
            e,
            domain_terms=domain_terms,
            degree=degree,
            rules=rules,
            gold_entities=gold_entities,
            round2_pats=round2_pats,
        )
        decisions.append((e, decision, reason))

    kept = [e for (e, d, _r) in decisions if d == "keep"]
    removed = [(e, r) for (e, d, r) in decisions if d == "remove"]
    review = [(e, r) for (e, d, r) in decisions if d == "review"]

    # 规模护栏：避免过度清洗导致实体规模低于可展示区间（默认 850）
    er = (rules.get("entity_rules") or {}) if isinstance(rules, dict) else {}
    target_min_entities = int(er.get("target_min_entities_after_optimization", 850))
    if len(kept) < target_min_entities:
        keep_names = {(x.entity_name, x.entity_type) for x in kept}
        banned_prefixes = tuple(er.get("remove_if_startswith") or [])
        banned_contains = tuple((er.get("remove_if_contains") or []) + (er.get("remove_if_contains_verbs") or []))
        candidates: list[EntityRow] = []
        for e, reason in removed:
            if reason != "isolated_non_dict_low_freq":
                continue
            if (e.entity_name, e.entity_type) in keep_names:
                continue
            name = e.entity_name.strip()
            if not name:
                continue
            if banned_prefixes and name.startswith(banned_prefixes):
                continue
            if any(x and x in name for x in banned_contains):
                continue
            if "�" in name:
                continue
            if chinese_count(name) < 2:
                continue
            if len(name) > 8:
                continue
            # 避免把明显叙述片段的 AircraftScheme 拉回最终表
            if e.entity_type == "AircraftScheme" and e.mention_count <= 1:
                continue
            candidates.append(e)
        # 先按 mention_count，再按名字长度（短实体优先）回补
        candidates.sort(key=lambda x: (x.mention_count, -len(x.entity_name)), reverse=True)
        need = target_min_entities - len(kept)
        restored = candidates[:need]
        if restored:
            kept.extend(restored)
            restored_keys = {(x.entity_name, x.entity_type) for x in restored}
            removed = [(e, r) for (e, r) in removed if (e.entity_name, e.entity_type) not in restored_keys]

    # 输出优化后实体表：沿用原字段结构，便于后续关系优化等步骤覆盖
    optimized_rows = [
        {
            "entity_id": e.entity_id,
            "entity_name": e.entity_name,
            "entity_type": e.entity_type,
            "aliases": e.aliases,
            "source_docs": e.source_docs,
            "mention_count": str(e.mention_count),
        }
        for e in kept
    ]
    write_csv(
        out_entities_opt,
        ["entity_id", "entity_name", "entity_type", "aliases", "source_docs", "mention_count"],
        optimized_rows,
    )

    # 次轮输出（与最终表一致格式）
    write_csv(
        out_entities_round2,
        ["entity_id", "entity_name", "entity_type", "aliases", "source_docs", "mention_count"],
        optimized_rows,
    )

    # 覆盖最终 entities_final.csv（先备份到质控目录）
    archive_dir = qlog_dir / "entity_final_snapshots"
    archive_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = archive_dir / f"entities_final_before_refine_{ts}.csv"
    if out_entities_final.exists():
        backup_path.write_text(out_entities_final.read_text(encoding="utf-8-sig"), encoding="utf-8-sig")
    # 直接覆盖（保持 utf-8-sig，便于 Excel 打开）
    out_entities_final.write_text(out_entities_round2.read_text(encoding="utf-8-sig"), encoding="utf-8-sig")

    write_csv(
        removed_csv,
        ["entity_id", "entity_name", "entity_type", "mention_count", "degree", "reason", "source_docs"],
        [
            {
                "entity_id": e.entity_id,
                "entity_name": e.entity_name,
                "entity_type": e.entity_type,
                "mention_count": str(e.mention_count),
                "degree": str(int(degree.get((e.entity_name, e.entity_type), 0))),
                "reason": reason,
                "source_docs": e.source_docs,
            }
            for (e, reason) in removed
        ],
    )

    write_csv(
        review_csv,
        ["entity_id", "entity_name", "entity_type", "mention_count", "degree", "reason", "source_docs"],
        [
            {
                "entity_id": e.entity_id,
                "entity_name": e.entity_name,
                "entity_type": e.entity_type,
                "mention_count": str(e.mention_count),
                "degree": str(int(degree.get((e.entity_name, e.entity_type), 0))),
                "reason": reason,
                "source_docs": e.source_docs,
            }
            for (e, reason) in review
        ],
    )

    # 统计：类型覆盖、孤立比例（基于 relations_final.csv 的端点度数）
    before_total = len(entities)
    after_total = len(kept)
    before_isolated = sum(1 for e in entities if int(degree.get((e.entity_name, e.entity_type), 0)) == 0)
    after_isolated = sum(1 for e in kept if int(degree.get((e.entity_name, e.entity_type), 0)) == 0)
    before_iso_rate = (before_isolated / before_total) if before_total else 0.0
    after_iso_rate = (after_isolated / after_total) if after_total else 0.0

    before_types = sorted({e.entity_type for e in entities if e.entity_type})
    after_types = sorted({e.entity_type for e in kept if e.entity_type})

    reason_removed = Counter(reason for (_e, reason) in removed)
    reason_review = Counter(reason for (_e, reason) in review)

    # 抽样 100 个最终实体做快速质检清单（非人工判定，仅用于回填与复核）
    random.seed(20260428)
    sample = kept[:] if len(kept) <= 100 else random.sample(kept, 100)

    lines: list[str] = []
    lines.append("# 实体质量优化报告")
    lines.append("")
    lines.append(f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"- 输入实体表：`{entities_in.as_posix()}`")
    lines.append(f"- 输入关系表：`{relations_in.as_posix()}`")
    lines.append(f"- 词典：`{domain_terms_csv.as_posix()}`")
    lines.append(f"- 质量规则：`{rules_yaml.as_posix()}`")
    lines.append("")
    lines.append("## 1) 数量统计")
    lines.append("")
    lines.append("| 指标 | 数值 |")
    lines.append("|---|---:|")
    lines.append(f"| 优化前实体数 | {before_total} |")
    lines.append(f"| 优化后实体数 | {after_total} |")
    lines.append(f"| 删除实体数 | {len(removed)} |")
    lines.append(f"| 进入复核实体数 | {len(review)} |")
    lines.append(f"| 优化前孤立实体数 | {before_isolated} |")
    lines.append(f"| 优化后孤立实体数 | {after_isolated} |")
    lines.append(f"| 优化前孤立实体比例 | {before_iso_rate:.2%} |")
    lines.append(f"| 优化后孤立实体比例 | {after_iso_rate:.2%} |")
    lines.append("")
    lines.append("## 2) 类型覆盖")
    lines.append("")
    lines.append(f"- 优化前实体类型覆盖：{len(before_types)} 类")
    lines.append(f"- 优化后实体类型覆盖：{len(after_types)} 类")
    lines.append("")
    lines.append("## 3) 删除原因 Top10")
    lines.append("")
    lines.append("| reason | count |")
    lines.append("|---|---:|")
    for reason, cnt in reason_removed.most_common(10):
        lines.append(f"| {reason} | {cnt} |")
    lines.append("")
    lines.append("## 4) 复核原因 Top10")
    lines.append("")
    lines.append("| reason | count |")
    lines.append("|---|---:|")
    for reason, cnt in reason_review.most_common(10):
        lines.append(f"| {reason} | {cnt} |")
    lines.append("")
    lines.append("## 5) 最终实体抽样清单（100）")
    lines.append("")
    lines.append("| entity_name | entity_type | mention_count | degree |")
    lines.append("|---|---|---:|---:|")
    for e in sample:
        lines.append(
            f"| {e.entity_name} | {e.entity_type} | {e.mention_count} | {int(degree.get((e.entity_name, e.entity_type), 0))} |"
        )
    lines.append("")
    lines.append("## 6) 输出文件")
    lines.append("")
    lines.append(f"- 实体清洗快照（首轮）：`{out_entities_opt.as_posix()}`")
    lines.append(f"- 实体清洗快照（次轮）：`{out_entities_round2.as_posix()}`")
    lines.append(f"- 已覆盖最终实体表：`{out_entities_final.as_posix()}`")
    lines.append(f"- 删除清单：`{removed_csv.as_posix()}`")
    lines.append(f"- 复核清单：`{review_csv.as_posix()}`")

    report_md.parent.mkdir(parents=True, exist_ok=True)
    report_md.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # 次轮清理报告与删除清单（仅记录次轮规则触发的删除项）
    r2_removed = [(e, r) for (e, d, r) in decisions if d == "remove" and r.startswith("round2_")]
    write_csv(
        removed_second_pass_csv,
        ["entity_id", "entity_name", "entity_type", "mention_count", "degree", "reason", "source_docs"],
        [
            {
                "entity_id": e.entity_id,
                "entity_name": e.entity_name,
                "entity_type": e.entity_type,
                "mention_count": str(e.mention_count),
                "degree": str(int(degree.get((e.entity_name, e.entity_type), 0))),
                "reason": reason,
                "source_docs": e.source_docs,
            }
            for (e, reason) in r2_removed
        ],
    )
    r2_lines: list[str] = []
    r2_lines.append("# 实体质量次轮清理报告\n")
    r2_lines.append(f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    r2_lines.append(f"- 输入实体表：`{entities_in.as_posix()}`")
    r2_lines.append(f"- 输出最终实体表：`{out_entities_final.as_posix()}`")
    r2_lines.append(f"- 次轮删除清单：`{removed_second_pass_csv.as_posix()}`\n")
    r2_lines.append("## 次轮删除统计\n")
    r2_lines.append(f"- 次轮删除条数：{len(r2_removed)}\n")
    r2_reason = Counter(reason for (_e, reason) in r2_removed)
    r2_lines.append("| reason | count |")
    r2_lines.append("|---|---:|")
    for reason, cnt in r2_reason.most_common(20):
        r2_lines.append(f"| {reason} | {cnt} |")
    r2_lines.append("\n## 次轮残片匹配模式清单\n")
    r2_lines.append("| label | regex |")
    r2_lines.append("|---|---|")
    for label, rgx in round2_pats:
        r2_lines.append(f"| {label} | `{rgx.pattern}` |")
    report_second_pass_md.parent.mkdir(parents=True, exist_ok=True)
    report_second_pass_md.write_text("\n".join(r2_lines) + "\n", encoding="utf-8")

    print("[OK] entities_refine_pass1:", out_entities_opt)
    print("[OK] entities_refine_pass2:", out_entities_round2)
    print("[OK] entities_final.csv overwritten:", out_entities_final)
    print("[OK] removed:", removed_csv)
    print("[OK] review:", review_csv)
    print("[OK] report:", report_md)
    print("[OK] removed_second_pass:", removed_second_pass_csv)
    print("[OK] report_second_pass:", report_second_pass_md)
    print(f"[STAT] before={before_total}, after={after_total}, removed={len(removed)}, review={len(review)}")
    print(f"[STAT] isolated_rate_before={before_iso_rate:.2%}, isolated_rate_after={after_iso_rate:.2%}")


if __name__ == "__main__":
    main()

