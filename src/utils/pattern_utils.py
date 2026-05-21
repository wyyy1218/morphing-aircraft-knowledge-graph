"""关系模板：句内距离、触发词命中与置信度估计（供关系抽取流水线使用）。"""

from __future__ import annotations


def parse_int_field(value: str, default: int = -1) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def sentence_sequence_from_id(sentence_id: str) -> int:
    """从 sentence_id 解析句序号，例如 S_D001_003_012 -> 12。"""
    parts = sentence_id.split("_")
    if len(parts) < 4:
        return -1
    return parse_int_field(parts[-1], -1)


def char_gap_between_spans(a_start: int, a_end: int, b_start: int, b_end: int) -> int:
    """两个实体在句内的字符间隙（用于与 max_distance 比较）。"""
    if a_start <= b_start:
        return max(0, b_start - a_end)
    return max(0, a_start - b_end)


def sentence_has_trigger(text: str, trigger_words: list[str]) -> bool:
    return any(t and t in text for t in trigger_words)


def relation_confidence_from_pattern(
    has_trigger: bool,
    distance: int,
    distance_threshold: int,
    *,
    strong_pair: bool = False,
) -> float:
    """按触发词命中、字符距离与实体抽取通道估计关系置信度。"""
    if has_trigger and distance <= min(12, distance_threshold):
        return 0.85
    if has_trigger:
        return 0.75
    if strong_pair and distance <= min(8, distance_threshold):
        return 0.75
    if distance <= min(8, distance_threshold):
        return 0.65
    return 0.0
