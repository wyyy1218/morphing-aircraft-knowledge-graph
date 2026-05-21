from __future__ import annotations

import csv
import sys
from collections import Counter
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1]
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from utils.type_registry import load_entity_types

CATEGORY_MIN: dict[str, int] = {
    "MorphingMode": 40,
    "AerodynamicLayout": 50,
    "StructuralPart": 50,
    "MorphingMechanism": 40,
    "ActuationMethod": 25,
    "ControlMethod": 40,
    "FlightCondition": 40,
    "PerformanceMetric": 50,
    "ConstraintRisk": 35,
    "MissionScenario": 25,
}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")

    project_root = Path(__file__).resolve().parents[2]
    dict_dir = project_root / "data" / "dictionaries"
    csv_path = dict_dir / "domain_terms.csv"
    user_dict_path = dict_dir / "domain_terms.txt"

    if not csv_path.exists():
        raise FileNotFoundError(csv_path)

    valid_types = {item["en_name"] for item in load_entity_types(project_root)}

    rows: list[dict[str, str]] = []
    seen_pair: set[tuple[str, str]] = set()
    cross_type: dict[str, list[str]] = {}

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            term = (r.get("term") or "").strip()
            etype = (r.get("entity_type") or "").strip()
            if not term or not etype:
                continue
            if etype not in valid_types:
                raise ValueError(f"非法实体类型：{etype} (term={term})")
            pair = (term, etype)
            if pair in seen_pair:
                raise ValueError(f"词典中存在 (term, entity_type) 重复：{pair}")
            seen_pair.add(pair)
            cross_type.setdefault(term, []).append(etype)
            rows.append(
                {
                    "term": term,
                    "entity_type": etype,
                    "aliases": (r.get("aliases") or "").strip(),
                    "priority": (r.get("priority") or "2").strip(),
                    "source": (r.get("source") or "").strip(),
                    "note": (r.get("note") or "").strip(),
                }
            )

    patch_path = dict_dir / "domain_terms_control_patch.csv"
    if patch_path.exists():
        with patch_path.open("r", encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                term = (r.get("term") or "").strip()
                etype = (r.get("entity_type") or "").strip()
                if not term or not etype:
                    continue
                if etype not in valid_types:
                    raise ValueError(f"非法实体类型：{etype} (term={term})")
                pair = (term, etype)
                if pair in seen_pair:
                    continue
                seen_pair.add(pair)
                cross_type.setdefault(term, []).append(etype)
                rows.append(
                    {
                        "term": term,
                        "entity_type": etype,
                        "aliases": (r.get("aliases") or "").strip(),
                        "priority": (r.get("priority") or "2").strip(),
                        "source": (r.get("source") or "").strip(),
                        "note": (r.get("note") or "").strip(),
                    }
                )
        print(f"已合并控制补丁词典：{patch_path.name}")

    type_counter: Counter[str] = Counter(r["entity_type"] for r in rows)

    print(f"词典总术语数：{len(rows)}")
    print("各实体类型术语数（按 en_name 统计）：")
    for et, c in sorted(type_counter.items(), key=lambda x: -x[1]):
        flag = ""
        if et in CATEGORY_MIN and c < CATEGORY_MIN[et]:
            flag = f"  [不达标，最低 {CATEGORY_MIN[et]}]"
        print(f"  {et}: {c}{flag}")

    failed: list[str] = []
    for et, mn in CATEGORY_MIN.items():
        if type_counter.get(et, 0) < mn:
            failed.append(f"{et} ({type_counter.get(et, 0)} < {mn})")

    alias_count = sum(1 for r in rows if r["aliases"])
    print(f"携带别名的术语数：{alias_count}")

    multi_type_terms = [t for t, types in cross_type.items() if len(types) > 1]
    if multi_type_terms:
        print(f"提示：共有 {len(multi_type_terms)} 个术语在多个实体类型中出现，dict 匹配时会同时输出多类候选。")

    unique_terms = sorted({r["term"] for r in rows})
    user_dict_path.write_text(
        "\n".join(f"{t} 1000 n" for t in unique_terms) + "\n",
        encoding="utf-8",
    )
    print(f"已生成 jieba 用户词典（去重后术语 {len(unique_terms)}）：{user_dict_path}")

    if failed:
        print("以下类别未达到最低数量门槛：")
        for item in failed:
            print(f"  - {item}")
        sys.exit(1)

    if len(rows) < 400:
        print(f"词典总数 {len(rows)} 低于 400，验收不通过")
        sys.exit(1)

    print("词典验收通过：总数 >= 400 且各类别均达标。")


if __name__ == "__main__":
    main()
