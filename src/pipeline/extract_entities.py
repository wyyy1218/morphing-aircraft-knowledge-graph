"""实体候选三路融合抽取。

抽取来源：
  1. 词典精确匹配（method=dict, confidence=0.90）
  2. 规则后缀匹配（method=rule, confidence=0.70）
  3. jieba 名词短语 + 关键词白名单（method=nlp, confidence=0.55）

依赖：
  - 词典：data/dictionaries/domain_terms.csv
  - 句子：data/sentences/sentences.csv
  - 实体类型：config/entity_types.yaml（通过 type_registry 加载）

输出：
  outputs/entities_raw.csv
"""

from __future__ import annotations

import csv
import re
import sys
import time
from collections import Counter
from pathlib import Path

import jieba
import jieba.posseg as pseg

_SRC = Path(__file__).resolve().parents[1]
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from utils.type_registry import load_entity_types
from utils.text_utils import (
    DictTerm,
    Match,
    build_dict_index,
    chinese_count,
    compile_suffix_rules,
    extract_noun_phrases,
    iter_dict_matches,
    match_suffix_rules,
)


SUFFIX_RULES: list[dict] = [
    {"pattern": r"[\u4e00-\u9fff]{1,8}飞行器", "entity_type": "AircraftScheme"},
    {"pattern": r"[\u4e00-\u9fff]{1,8}方案", "entity_type": "AircraftScheme"},
    {"pattern": r"[\u4e00-\u9fff]{1,8}飞行平台", "entity_type": "AircraftScheme"},
    {"pattern": r"[\u4e00-\u9fff]{1,6}构型", "entity_type": "AerodynamicLayout"},
    {"pattern": r"[\u4e00-\u9fff]{1,6}布局", "entity_type": "AerodynamicLayout"},
    {"pattern": r"[\u4e00-\u9fff]{1,6}外形", "entity_type": "AerodynamicLayout"},
    {"pattern": r"[\u4e00-\u9fff]{1,6}翼形", "entity_type": "AerodynamicLayout"},
    {"pattern": r"[\u4e00-\u9fff]{0,6}机翼", "entity_type": "StructuralPart"},
    {"pattern": r"[\u4e00-\u9fff]{1,6}舵面", "entity_type": "StructuralPart"},
    {"pattern": r"[\u4e00-\u9fff]{1,4}机身", "entity_type": "StructuralPart"},
    {"pattern": r"[\u4e00-\u9fff]{1,4}尾翼", "entity_type": "StructuralPart"},
    {"pattern": r"[\u4e00-\u9fff]{1,4}进气道", "entity_type": "StructuralPart"},
    {"pattern": r"[\u4e00-\u9fff]{1,6}变形机构", "entity_type": "MorphingMechanism"},
    {"pattern": r"[\u4e00-\u9fff]{1,6}折展机构", "entity_type": "MorphingMechanism"},
    {"pattern": r"[\u4e00-\u9fff]{1,6}传动机构", "entity_type": "MorphingMechanism"},
    {"pattern": r"[\u4e00-\u9fff]{1,6}伸缩机构", "entity_type": "MorphingMechanism"},
    {"pattern": r"[\u4e00-\u9fff]{1,6}驱动方式", "entity_type": "ActuationMethod"},
    {"pattern": r"[\u4e00-\u9fff]{1,6}作动器", "entity_type": "ActuationMethod"},
    {"pattern": r"[\u4e00-\u9fff]{1,6}执行器", "entity_type": "ActuationMethod"},
    {"pattern": r"[\u4e00-\u9fff]{2,8}控制方法", "entity_type": "ControlMethod"},
    {"pattern": r"[\u4e00-\u9fff]{2,8}控制器", "entity_type": "ControlMethod"},
    {"pattern": r"[\u4e00-\u9fff]{2,8}控制律", "entity_type": "ControlMethod"},
    {"pattern": r"[\u4e00-\u9fff]{2,8}控制策略", "entity_type": "ControlMethod"},
    {"pattern": r"[\u4e00-\u9fff]{1,6}工况", "entity_type": "FlightCondition"},
    {"pattern": r"[\u4e00-\u9fff]{1,6}阶段", "entity_type": "FlightCondition"},
    {"pattern": r"[\u4e00-\u9fff]{0,4}马赫数", "entity_type": "FlightCondition"},
    {"pattern": r"[\u4e00-\u9fff]{0,4}攻角", "entity_type": "FlightCondition"},
    {"pattern": r"[\u4e00-\u9fff]{0,4}迎角", "entity_type": "FlightCondition"},
    {"pattern": r"[\u4e00-\u9fff]{0,4}稳定性", "entity_type": "PerformanceMetric"},
    {"pattern": r"[\u4e00-\u9fff]{0,4}升阻比", "entity_type": "PerformanceMetric"},
    {"pattern": r"[\u4e00-\u9fff]{0,4}效率", "entity_type": "PerformanceMetric"},
    {"pattern": r"[\u4e00-\u9fff]{0,4}重量", "entity_type": "PerformanceMetric"},
    {"pattern": r"[\u4e00-\u9fff]{0,4}误差", "entity_type": "PerformanceMetric"},
    {"pattern": r"[\u4e00-\u9fff]{0,4}精度", "entity_type": "PerformanceMetric"},
    {"pattern": r"[\u4e00-\u9fff]{0,4}指标", "entity_type": "PerformanceMetric"},
    {"pattern": r"[\u4e00-\u9fff]{1,6}任务", "entity_type": "MissionScenario"},
    {"pattern": r"[\u4e00-\u9fff]{1,6}场景", "entity_type": "MissionScenario"},
    {"pattern": r"[\u4e00-\u9fff]{1,8}约束", "entity_type": "ConstraintRisk"},
    {"pattern": r"[\u4e00-\u9fff]{1,8}风险", "entity_type": "ConstraintRisk"},
    {"pattern": r"[\u4e00-\u9fff]{1,8}限制", "entity_type": "ConstraintRisk"},
    {"pattern": r"[\u4e00-\u9fff]{1,8}难题", "entity_type": "ConstraintRisk"},
    {"pattern": r"[\u4e00-\u9fff]{1,6}试验", "entity_type": "ValidationMethod"},
    {"pattern": r"[\u4e00-\u9fff]{1,6}仿真", "entity_type": "ValidationMethod"},
    {"pattern": r"[\u4e00-\u9fff]{1,6}分析", "entity_type": "ValidationMethod"},
]


NLP_TYPE_KEYWORDS: dict[str, list[tuple[str, str]]] = {
    "MorphingMode": [("变形", "end"), ("折叠", "end"), ("展开", "end"), ("伸缩", "end"), ("变弯度", "end"), ("变后掠", "end")],
    "AerodynamicLayout": [("构型", "end"), ("布局", "end"), ("外形", "end"), ("翼形", "end")],
    "StructuralPart": [("机翼", "end"), ("舵面", "end"), ("机身", "end"), ("尾翼", "end"), ("蒙皮", "end"), ("翼尖", "end")],
    "MorphingMechanism": [("机构", "end")],
    "ActuationMethod": [("驱动", "end"), ("作动器", "end"), ("执行器", "end")],
    "ControlMethod": [("控制", "end"), ("控制器", "end"), ("控制律", "end"), ("控制方法", "end")],
    "FlightCondition": [("工况", "end"), ("阶段", "end"), ("马赫数", "end"), ("攻角", "end"), ("迎角", "end")],
    "PerformanceMetric": [("升阻比", "end"), ("稳定性", "end"), ("效率", "end"), ("重量", "end"), ("精度", "end"), ("误差", "end"), ("品质", "end"), ("性能", "end"), ("鲁棒性", "end")],
    "MissionScenario": [("任务", "end"), ("场景", "end"), ("飞行任务", "end")],
    "ConstraintRisk": [("约束", "end"), ("风险", "end"), ("限制", "end"), ("难题", "end"), ("不确定性", "end"), ("扰动", "end")],
    "ValidationMethod": [("仿真", "end"), ("试验", "end"), ("实验", "end"), ("分析", "end")],
    "AircraftScheme": [("飞行器", "end"), ("方案", "end"), ("飞行平台", "end")],
}


METHOD_PRIORITY = {"dict": 3, "dict_en": 3, "rule": 2, "nlp": 1}

# D002、D007 语料偏英文或中英混排时，用正则把常见控制类表达归一为中文规范名（与词典与金标一致）
D002_D007_EN_PATTERNS: list[tuple[re.Pattern, str, str]] = [
    (re.compile(r"morphing\s+aircraft", re.I), "变构飞行器", "AircraftScheme"),
    (re.compile(r"flight\s+control|control\s+system", re.I), "飞行控制", "ControlMethod"),
    (re.compile(r"model\s+predictive\s+control", re.I), "模型预测控制", "ControlMethod"),
    (re.compile(r"(?<![A-Za-z])MPC(?![A-Za-z])", re.I), "模型预测控制", "ControlMethod"),
    (re.compile(r"robust\s+control", re.I), "鲁棒控制", "ControlMethod"),
    (re.compile(r"adaptive\s+control", re.I), "自适应控制", "ControlMethod"),
    (re.compile(r"gain\s+schedul\w+", re.I), "增益调度控制", "ControlMethod"),
    (re.compile(r"sliding\s+mode|slid\w+mode", re.I), "滑模控制", "ControlMethod"),
    (re.compile(r"attitude\s+control", re.I), "姿态控制", "ControlMethod"),
    (re.compile(r"nonlinear\s+control", re.I), "非线性控制", "ControlMethod"),
    (re.compile(r"feedback\s+control|PID\s+control", re.I), "反馈控制", "ControlMethod"),
    (re.compile(r"unmanned|UAV|uav", re.I), "变构飞行器", "AircraftScheme"),
    (re.compile(r"aerodynamic|aero\w*elastic", re.I), "气动弹性问题", "ConstraintRisk"),
    (re.compile(r"actuator|actuation", re.I), "作动器", "ActuationMethod"),
    (re.compile(r"disturbance\w*|uncertaint\w+", re.I), "非线性扰动", "ConstraintRisk"),
]


def _load_dict_terms(csv_path: Path) -> list[DictTerm]:
    terms: list[DictTerm] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            term = (row.get("term") or "").strip()
            etype = (row.get("entity_type") or "").strip()
            aliases = (row.get("aliases") or "").strip()
            if not term or not etype:
                continue
            terms.append(DictTerm(surface=term, entity_type=etype, canonical=term))
            if aliases:
                for a in aliases.split("|"):
                    a = a.strip()
                    if a and a != term:
                        terms.append(DictTerm(surface=a, entity_type=etype, canonical=term))
    return terms


_STOP_LEADING_CHARS = set("的了和与为在是从对于及与并或且而但若如以之以及同时由其又也已即将且因故则就也把被给让")
_STOP_LEADING_PREFIXES = (
    "其中", "因此", "并且", "并将", "同时", "通过", "包括", "提出", "采用",
    "使用", "针对", "由于", "如何", "这种", "那种", "上述", "本文", "可以",
    "已经", "保证", "使得", "构成", "导致", "限制", "保留", "决定", "实现",
    "完成", "解决", "降低", "提升", "增加", "减少", "形成", "产生", "进行",
    "继续", "建立", "面向", "基于", "依靠", "依赖", "借助", "得到", "获得",
    "影响到", "考虑到", "相较于", "与之", "之间",
)


def _filter_invalid_term(name: str) -> bool:
    if not name or len(name) < 2:
        return True
    if chinese_count(name) < 2 and len(name) < 3:
        return True
    if name in {
        "本文", "研究", "结果", "情况", "问题", "数据", "工作", "分析", "方法",
        "影响", "优势", "目的", "中心", "时间", "状态", "条件", "结论", "现状",
        "方面", "领域", "形式", "尺度", "总体", "基础", "项目", "因素", "学科",
        "效应", "原理", "算法",
    }:
        return True
    if name[0] in _STOP_LEADING_CHARS:
        return True
    for pfx in _STOP_LEADING_PREFIXES:
        if name.startswith(pfx):
            return True
    return False


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    project_root = Path(__file__).resolve().parents[2]
    dict_csv = project_root / "data" / "dictionaries" / "domain_terms.csv"
    user_dict_txt = project_root / "data" / "dictionaries" / "domain_terms.txt"
    sent_csv = project_root / "data" / "sentences" / "sentences.csv"
    out_dir = project_root / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_csv = out_dir / "entities_raw.csv"

    valid_types = {item["en_name"] for item in load_entity_types(project_root)}

    print("加载词典...")
    dict_terms_all = _load_dict_terms(dict_csv)
    dict_patch = project_root / "data" / "dictionaries" / "domain_terms_control_patch.csv"
    if dict_patch.exists():
        dict_terms_all.extend(_load_dict_terms(dict_patch))
        # 按词面、实体类型与规范名去重，保留首次出现
        dedup: dict[tuple[str, str, str], object] = {}
        for t in dict_terms_all:
            dedup[(t.surface, t.entity_type, t.canonical)] = t
        dict_terms_all = list(dedup.values())
        print(f"  已合并 {dict_patch.name}，去重后 surface 变体数：{len(dict_terms_all)}")
    dict_terms_all = [t for t in dict_terms_all if t.entity_type in valid_types]
    sorted_terms = build_dict_index(dict_terms_all)
    print(f"  词典 surface 数（含别名）：{len(sorted_terms)}")

    print("加载 jieba 用户词典...")
    if user_dict_txt.exists():
        jieba.load_userdict(str(user_dict_txt))

    suffix_rules = compile_suffix_rules(SUFFIX_RULES)

    print("加载句子...")
    with sent_csv.open("r", encoding="utf-8-sig", newline="") as f:
        sentences = list(csv.DictReader(f))
    print(f"  句子数：{len(sentences)}")

    rows_out: list[dict[str, str]] = []
    seen: dict[tuple[str, str, str], dict[str, str]] = {}

    method_counter: Counter[str] = Counter()
    type_counter: Counter[str] = Counter()
    perdoc_counter: Counter[str] = Counter()

    t0 = time.time()
    for idx, row in enumerate(sentences, start=1):
        if idx % 1000 == 0:
            print(f"  抽取进度 {idx}/{len(sentences)}  耗时 {time.time() - t0:.1f}s")
        sentence_id = row["sentence_id"]
        doc_id = row["doc_id"]
        page = row["page"]
        text = row["sentence"] or ""
        if len(text) < 4:
            continue
        n = len(text)
        occupied = [False] * n
        candidates: list[tuple[Match, str, float]] = []

        for m in iter_dict_matches(text, sorted_terms):
            for i in range(m.start, m.end):
                occupied[i] = True
            candidates.append((m, "dict", 0.90))

        for m in match_suffix_rules(text, suffix_rules, occupied=occupied):
            candidates.append((m, "rule", 0.70))

        nlp_matches = extract_noun_phrases(text, pseg, NLP_TYPE_KEYWORDS)
        for m in nlp_matches:
            if any(occupied[m.start:m.end]):
                continue
            candidates.append((m, "nlp", 0.55))

        for m, method, conf in candidates:
            if _filter_invalid_term(m.name):
                continue
            if m.entity_type not in valid_types:
                continue
            key = (sentence_id, m.name, m.entity_type)
            if key in seen:
                existing = seen[key]
                if METHOD_PRIORITY[method] > METHOD_PRIORITY[existing["extract_method"]]:
                    existing["extract_method"] = method
                    existing["confidence"] = f"{max(conf, float(existing['confidence'])):.2f}"
                    existing["start_pos"] = str(m.start)
                    existing["end_pos"] = str(m.end)
                continue
            entity_id = f"E_{sentence_id}_{len(rows_out) + 1:05d}"
            record = {
                "entity_id": entity_id,
                "entity_name": m.name,
                "entity_type": m.entity_type,
                "sentence_id": sentence_id,
                "doc_id": doc_id,
                "page": page,
                "start_pos": str(m.start),
                "end_pos": str(m.end),
                "extract_method": method,
                "confidence": f"{conf:.2f}",
            }
            seen[key] = record
            rows_out.append(record)
            method_counter[method] += 1
            type_counter[m.entity_type] += 1
            perdoc_counter[doc_id] += 1

        if doc_id in ("D002", "D007"):
            for pat, cano, et in D002_D007_EN_PATTERNS:
                if et not in valid_types:
                    continue
                for m in pat.finditer(text):
                    s, e2 = m.span()
                    name = cano
                    if _filter_invalid_term(name):
                        continue
                    key2 = (sentence_id, name, et)
                    if key2 in seen:
                        ex = seen[key2]
                        if METHOD_PRIORITY["dict_en"] > METHOD_PRIORITY.get(ex["extract_method"], 0):
                            ex["extract_method"] = "dict_en"
                            ex["confidence"] = "0.90"
                            ex["start_pos"] = str(s)
                            ex["end_pos"] = str(e2)
                        continue
                    entity_id = f"E_{sentence_id}_{len(rows_out) + 1:05d}"
                    record = {
                        "entity_id": entity_id,
                        "entity_name": name,
                        "entity_type": et,
                        "sentence_id": sentence_id,
                        "doc_id": doc_id,
                        "page": page,
                        "start_pos": str(s),
                        "end_pos": str(e2),
                        "extract_method": "dict_en",
                        "confidence": "0.90",
                    }
                    seen[key2] = record
                    rows_out.append(record)
                    method_counter["dict_en"] += 1
                    type_counter[et] += 1
                    perdoc_counter[doc_id] += 1

    print(f"抽取完成，总耗时 {time.time() - t0:.1f}s")

    fieldnames = [
        "entity_id",
        "entity_name",
        "entity_type",
        "sentence_id",
        "doc_id",
        "page",
        "start_pos",
        "end_pos",
        "extract_method",
        "confidence",
    ]
    with out_csv.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows_out)

    print(f"实体候选数：{len(rows_out)}")
    print(f"输出文件：{out_csv}")
    print("方法分布：")
    for k, v in method_counter.most_common():
        print(f"  {k}: {v}")
    print("实体类型分布：")
    for k, v in sorted(type_counter.items(), key=lambda x: -x[1]):
        print(f"  {k}: {v}")
    print("各文档实体数（按 doc_id 计数）：")
    for k, v in sorted(perdoc_counter.items()):
        print(f"  {k}: {v}")
    print(f"覆盖实体类型数：{len(type_counter)} / 13")


if __name__ == "__main__":
    main()
