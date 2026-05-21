"""文本抽取工具：词典最长匹配、后缀规则匹配、jieba 名词短语抽取。

实体候选抽取依赖本模块。模块只提供函数接口，不直接读写文件。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable


CHINESE_RE = re.compile(r"[\u4e00-\u9fff]")
TOKEN_LEGAL_RE = re.compile(r"^[\u4e00-\u9fffA-Za-z0-9\-\u00b7]+$")


@dataclass(frozen=True)
class Match:
    name: str
    entity_type: str
    start: int
    end: int


@dataclass(frozen=True)
class DictTerm:
    surface: str
    entity_type: str
    canonical: str


def build_dict_index(terms: Iterable[DictTerm]) -> list[DictTerm]:
    """按 surface 长度倒序排序，便于最长匹配。"""
    return sorted(terms, key=lambda t: (-len(t.surface), t.surface))


def iter_dict_matches(text: str, sorted_terms: list[DictTerm]) -> list[Match]:
    """基于词典做最长匹配。同一区间被较短术语覆盖时不再重复抽取。

    返回 Match 列表，按起始位置排序。
    """
    if not text:
        return []
    n = len(text)
    occupied: list[bool] = [False] * n
    matches: list[Match] = []
    for term in sorted_terms:
        s = term.surface
        if not s:
            continue
        idx = 0
        while True:
            pos = text.find(s, idx)
            if pos < 0:
                break
            end = pos + len(s)
            if any(occupied[pos:end]):
                idx = pos + 1
                continue
            matches.append(
                Match(
                    name=term.canonical,
                    entity_type=term.entity_type,
                    start=pos,
                    end=end,
                )
            )
            for i in range(pos, end):
                occupied[i] = True
            idx = end
    matches.sort(key=lambda m: (m.start, -len(m.name)))
    return matches


@dataclass(frozen=True)
class SuffixRule:
    pattern: re.Pattern[str]
    entity_type: str
    note: str = ""


def compile_suffix_rules(rules: list[dict]) -> list[SuffixRule]:
    compiled: list[SuffixRule] = []
    for r in rules:
        pat = re.compile(r["pattern"])
        compiled.append(SuffixRule(pattern=pat, entity_type=r["entity_type"], note=r.get("note", "")))
    return compiled


def match_suffix_rules(
    text: str,
    rules: list[SuffixRule],
    occupied: list[bool] | None = None,
) -> list[Match]:
    """用后缀正则识别候选实体。可选传入已被词典占用的位置数组以避免重复抽取。"""
    if not text:
        return []
    n = len(text)
    if occupied is None:
        occupied = [False] * n
    matches: list[Match] = []
    for rule in rules:
        for m in rule.pattern.finditer(text):
            start, end = m.start(), m.end()
            name = text[start:end]
            if not _is_valid_phrase(name):
                continue
            if any(occupied[start:end]):
                continue
            matches.append(
                Match(
                    name=name,
                    entity_type=rule.entity_type,
                    start=start,
                    end=end,
                )
            )
            for i in range(start, end):
                occupied[i] = True
    matches.sort(key=lambda x: x.start)
    return matches


def _is_valid_phrase(text: str) -> bool:
    if not text or len(text) < 2 or len(text) > 16:
        return False
    if not CHINESE_RE.search(text):
        return False
    return True


def chinese_count(text: str) -> int:
    return len(CHINESE_RE.findall(text))


_NOUN_TAGS = {"n", "nz", "nl", "nt", "ng", "vn", "an"}
_MODIFIER_TAGS = {"a", "ad", "an", "b"}
_STOP_PHRASES = {
    "研究",
    "方法",
    "分析",
    "本文",
    "结果",
    "情况",
    "问题",
    "过程",
    "数据",
    "工作",
    "影响",
    "优势",
    "目的",
    "中心",
    "时间",
    "状态",
    "条件",
    "结论",
    "现状",
    "概念",
    "学报",
    "文献",
    "对应",
    "范围",
    "理论",
    "方面",
    "领域",
    "形式",
    "尺度",
    "总体",
    "基础",
    "技术",
    "项目",
    "图谱",
    "因素",
    "学科",
    "效应",
    "原理",
    "算法",
    "示意图",
    "示例",
    "实例",
    "情况",
    "材料",
    "方案",
}


def extract_noun_phrases(
    text: str,
    pseg_module,
    type_keyword_map: dict[str, list[tuple[str, str]]] | None = None,
) -> list[Match]:
    """用 jieba.posseg 切词后拼接连续名词类词性，得到名词短语。

    参数:
      pseg_module: jieba.posseg 模块（已加载用户词典）。
      type_keyword_map: {entity_type: [(suffix_or_keyword, position)]}，position
                       取值 ``end``（匹配尾部）或 ``contain``（短语包含关键字）。
                       命中后才将名词短语作为该实体类型候选保留；未命中则丢弃。

    返回 Match 列表（start/end 为短语在原文中的偏移）。
    """
    if not text:
        return []
    type_keyword_map = type_keyword_map or {}

    matches: list[Match] = []
    cursor = 0
    pieces: list[tuple[str, str, int, int]] = []
    for w, tag in pseg_module.cut(text):
        start = text.find(w, cursor)
        if start < 0:
            cursor += len(w)
            continue
        end = start + len(w)
        cursor = end
        pieces.append((w, tag, start, end))

    i = 0
    while i < len(pieces):
        w, tag, s, e = pieces[i]
        if tag in _NOUN_TAGS or tag in _MODIFIER_TAGS:
            j = i
            buf_words: list[str] = []
            buf_start = s
            buf_end = e
            while j < len(pieces) and (pieces[j][1] in _NOUN_TAGS or pieces[j][1] in _MODIFIER_TAGS):
                buf_words.append(pieces[j][0])
                buf_end = pieces[j][3]
                j += 1
            phrase = "".join(buf_words)
            if _is_valid_phrase(phrase) and chinese_count(phrase) >= 2 and phrase not in _STOP_PHRASES:
                matched_type = _match_type_by_keyword(phrase, type_keyword_map)
                if matched_type:
                    matches.append(
                        Match(
                            name=phrase,
                            entity_type=matched_type,
                            start=buf_start,
                            end=buf_end,
                        )
                    )
            i = j
        else:
            i += 1
    return matches


def _match_type_by_keyword(
    phrase: str,
    type_keyword_map: dict[str, list[tuple[str, str]]],
) -> str | None:
    best_type: str | None = None
    best_len = 0
    for etype, kws in type_keyword_map.items():
        for kw, mode in kws:
            if not kw:
                continue
            if mode == "end" and phrase.endswith(kw):
                if len(kw) > best_len:
                    best_type = etype
                    best_len = len(kw)
            elif mode == "contain" and kw in phrase:
                if len(kw) > best_len:
                    best_type = etype
                    best_len = len(kw)
    return best_type
