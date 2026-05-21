from __future__ import annotations

import csv
import re
from pathlib import Path


SPLIT_PATTERN = re.compile(r"[。！？；;!?：:，,\n]+")


def chinese_count(text: str) -> int:
    return len(re.findall(r"[\u4e00-\u9fff]", text))


def is_valid_sentence(sentence: str) -> bool:
    sentence = sentence.strip()
    if not sentence:
        return False
    if len(sentence) < 6:
        return False
    return True


def split_sentences(text: str) -> list[str]:
    parts = SPLIT_PATTERN.split(text)
    cleaned: list[str] = []
    for part in parts:
        sent = re.sub(r"\s+", " ", part).strip(" \t\r\n-")
        if is_valid_sentence(sent):
            cleaned.append(sent)
    return cleaned


def main() -> None:
    project_root = Path(__file__).resolve().parents[2]
    input_csv = project_root / "data" / "clean_text" / "clean_pages.csv"
    output_dir = project_root / "data" / "sentences"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_csv = output_dir / "sentences.csv"

    with input_csv.open("r", encoding="utf-8-sig", newline="") as f:
        pages = list(csv.DictReader(f))

    sentence_rows: list[dict[str, str]] = []
    for row in pages:
        if row.get("clean_status") == "ref_or_low_value":
            continue
        doc_id = row.get("doc_id", "")
        doc_name = row.get("doc_name", "")
        page_num = int(row.get("page", "0") or 0)
        page_text = row.get("clean_text", "") or ""
        sentences = split_sentences(page_text)
        for idx, sent in enumerate(sentences, start=1):
            sentence_rows.append(
                {
                    "sentence_id": f"S_{doc_id}_{page_num:03d}_{idx:03d}",
                    "doc_id": doc_id,
                    "doc_name": doc_name,
                    "page": str(page_num),
                    "sentence": sent,
                }
            )

    with output_csv.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["sentence_id", "doc_id", "doc_name", "page", "sentence"],
        )
        writer.writeheader()
        writer.writerows(sentence_rows)

    a_docs = {"D001", "D002", "D003", "D004", "D005"}
    a_count = sum(1 for row in sentence_rows if row["doc_id"] in a_docs)
    print(f"句子切分完成：{output_csv}")
    print(f"有效句子数：{len(sentence_rows)}")
    print(f"A类文档有效句子数：{a_count}")


if __name__ == "__main__":
    main()
