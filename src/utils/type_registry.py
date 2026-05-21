from __future__ import annotations

from pathlib import Path

import yaml


def _load_yaml(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"类型配置不存在：{path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"类型配置格式错误：{path}")
    return data


def load_entity_types(project_root: Path | None = None) -> list[dict]:
    root = project_root or Path(__file__).resolve().parents[2]
    config_path = root / "config" / "entity_types.yaml"
    items = _load_yaml(config_path).get("entity_types", [])
    if len(items) != 13:
        raise ValueError(f"实体类型数量应为 13，当前为 {len(items)}")
    return items


def load_relation_types(project_root: Path | None = None) -> list[dict]:
    root = project_root or Path(__file__).resolve().parents[2]
    config_path = root / "config" / "relation_types.yaml"
    items = _load_yaml(config_path).get("relation_types", [])
    if len(items) != 21:
        raise ValueError(f"关系类型数量应为 21，当前为 {len(items)}")
    return items


def load_relation_patterns(project_root: Path | None = None) -> list[dict]:
    """加载关系触发模板并校验：

    - relation_type 必须出现在 relation_types.yaml 的 en_name 集合中。
    - head_types / tail_types 必须出现在 entity_types.yaml 的 en_name 集合中。
    - trigger_words 至少 3 个。
    - 模板覆盖的关系类别数量不少于 15。
    """
    root = project_root or Path(__file__).resolve().parents[2]
    config_path = root / "config" / "relation_patterns.yaml"
    items = _load_yaml(config_path).get("patterns", [])
    if not items:
        raise ValueError(f"关系模板为空：{config_path}")

    valid_relations = {r["en_name"] for r in load_relation_types(root)}
    valid_entities = {e["en_name"] for e in load_entity_types(root)}

    seen_rel: set[str] = set()
    for idx, p in enumerate(items, start=1):
        rt = p.get("relation_type")
        if rt not in valid_relations:
            raise ValueError(f"模板 #{idx} relation_type 不合法：{rt}")
        triggers = p.get("trigger_words") or []
        if len(triggers) < 3:
            raise ValueError(f"模板 #{idx} ({rt}) 触发词数 {len(triggers)} < 3")
        head_types = p.get("head_types") or []
        tail_types = p.get("tail_types") or []
        for et in head_types + tail_types:
            if et not in valid_entities:
                raise ValueError(f"模板 #{idx} ({rt}) 引用了未知实体类型：{et}")
        if not head_types or not tail_types:
            raise ValueError(f"模板 #{idx} ({rt}) head_types/tail_types 不可为空")
        seen_rel.add(rt)

    if len(seen_rel) < 15:
        raise ValueError(f"关系模板覆盖的关系类型数 {len(seen_rel)} < 15，未达到最低覆盖要求")

    return items


def load_relation_priority_and_conflict(project_root: Path | None = None) -> dict:
    """加载关系优先级与互斥配置。返回 priority_by_type, exclusion_groups, raw。"""
    root = project_root or Path(__file__).resolve().parents[2]
    path = root / "config" / "relation_priority_and_conflict.yaml"
    if not path.exists():
        raise FileNotFoundError(path)
    data = _load_yaml(path)
    valid_rels = {r["en_name"] for r in load_relation_types(root)}

    priority_by_type: dict[str, int] = {}
    for block in data.get("relation_priority_levels", []) or []:
        level = int(block.get("level", 99))
        for rt in block.get("types", []) or []:
            if rt not in valid_rels:
                raise ValueError(f"未知关系类型 in priority: {rt}")
            priority_by_type[rt] = min(priority_by_type.get(rt, 99), level)

    if not priority_by_type:
        raise ValueError("relation_priority_and_conflict 未定义任何关系优先级")

    for rt in valid_rels:
        priority_by_type.setdefault(rt, 7)

    return {
        "priority_by_type": priority_by_type,
        "mutual_exclusion_groups": data.get("mutual_exclusion_groups", []),
        "raw": data,
    }
