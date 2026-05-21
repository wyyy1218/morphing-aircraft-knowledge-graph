from __future__ import annotations

import csv
import re
from collections import Counter, defaultdict
from pathlib import Path


NOISE_PATTERNS = [
    re.compile(r"^\s*$"),
    re.compile(r"^\s*\d+\s*$"),
    re.compile(r"^\s*第?\s*\d+\s*页\s*$"),
    re.compile(r"^\s*(issn|cn)\b", flags=re.IGNORECASE),
    re.compile(r"^\s*(acta|vol\.?|doi)\b", flags=re.IGNORECASE),
]


def normalize_line(line: str) -> str:
    line = re.sub(r"\s+", " ", line.strip())
    line = re.sub(r"\d+", "0", line)
    return line


def chinese_count(text: str) -> int:
    return len(re.findall(r"[\u4e00-\u9fff]", text))


def noisy_ratio(line: str) -> float:
    if not line:
        return 1.0
    weird = len(re.findall(r"[^\u4e00-\u9fffA-Za-z0-9，。；：！？、（）()【】《》“”‘’\-\s\.,:;!?/%]", line))
    return weird / max(len(line), 1)


def is_noise_line(line: str, frequent_lines: set[str]) -> bool:
    stripped = line.strip()
    if not stripped:
        return True
    for pattern in NOISE_PATTERNS:
        if pattern.search(stripped):
            return True
    if normalize_line(stripped) in frequent_lines and len(stripped) <= 45:
        return True
    if "/G" in stripped:
        return True
    if noisy_ratio(stripped) > 0.38 and chinese_count(stripped) < 6:
        return True
    return False


def merge_lines(lines: list[str]) -> str:
    merged: list[str] = []
    sentence_end = set("。！？；;!?：:")
    for line in lines:
        line = re.sub(r"\s+", " ", line).strip()
        if not line:
            continue
        if not merged:
            merged.append(line)
            continue
        prev = merged[-1]
        if prev[-1] not in sentence_end and len(line) > 0:
            merged[-1] = prev + line
        else:
            merged.append(line)
    text = "\n".join(merged)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def status_for_page(clean_text: str) -> str:
    if not clean_text:
        return "low_value"
    if "参考文献" in clean_text:
        return "ref_or_low_value"
    if re.search(r"^\s*\[\d+\]", clean_text, flags=re.MULTILINE):
        return "ref_or_low_value"
    # OCR 场景下存在中英混排、字符识别偏差，长度足够的技术正文仍按有效页处理。
    if len(clean_text) >= 120:
        return "ok"
    if chinese_count(clean_text) < 10:
        return "low_value"
    return "ok"


def main() -> None:
    project_root = Path(__file__).resolve().parents[2]
    input_csv = project_root / "data" / "raw_text" / "pdf_pages_enhanced.csv"
    output_dir = project_root / "data" / "clean_text"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_csv = output_dir / "clean_pages.csv"

    with input_csv.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    per_doc_counter: dict[str, Counter[str]] = defaultdict(Counter)
    for row in rows:
        doc_id = row.get("doc_id", "")
        text = row.get("text", "") or ""
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            key = normalize_line(line)
            if 2 <= len(key) <= 60:
                per_doc_counter[doc_id][key] += 1

    frequent_map: dict[str, set[str]] = {}
    for doc_id, counter in per_doc_counter.items():
        frequent_map[doc_id] = {line for line, c in counter.items() if c >= 3}

    out_rows: list[dict[str, str]] = []
    for row in rows:
        doc_id = row.get("doc_id", "")
        doc_name = row.get("doc_name", "")
        page = str(row.get("page", ""))
        text = row.get("text", "") or ""
        frequent_lines = frequent_map.get(doc_id, set())

        kept_lines = []
        for line in text.splitlines():
            if is_noise_line(line, frequent_lines):
                continue
            kept_lines.append(line)

        clean_text = merge_lines(kept_lines)
        clean_status = status_for_page(clean_text)
        out_rows.append(
            {
                "doc_id": doc_id,
                "doc_name": doc_name,
                "page": page,
                "clean_text": clean_text,
                "clean_status": clean_status,
            }
        )

    with output_csv.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["doc_id", "doc_name", "page", "clean_text", "clean_status"],
        )
        writer.writeheader()
        writer.writerows(out_rows)

    ok_count = sum(1 for r in out_rows if r["clean_status"] == "ok")
    print(f"清洗完成：{output_csv}")
    print(f"总页数：{len(out_rows)}")
    print(f"clean_status=ok：{ok_count} ({ok_count / max(len(out_rows), 1):.2%})")


if __name__ == "__main__":
    main()
