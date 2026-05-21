from __future__ import annotations

import csv
import re
from pathlib import Path

import fitz


def load_corpus_mapping(config_path: Path) -> list[tuple[str, str]]:
    text = config_path.read_text(encoding="utf-8")
    doc_ids = re.findall(r"^\s*-\s*id:\s*(D\d{3})\s*$", text, flags=re.MULTILINE)
    filenames = re.findall(r"^\s*filename:\s*(.+?)\s*$", text, flags=re.MULTILINE)
    if len(doc_ids) != len(filenames):
        raise ValueError("corpus_config.yaml 中 id 与 filename 数量不一致。")
    return list(zip(doc_ids, filenames))


def extract_pages_text(pdf_path: Path) -> list[str]:
    pages: list[str] = []
    with fitz.open(pdf_path) as doc:
        for page in doc:
            page_text = page.get_text("text")
            pages.append(page_text if page_text is not None else "")
    return pages


def main() -> None:
    project_root = Path(__file__).resolve().parents[2]
    config_path = project_root / "config" / "corpus_config.yaml"
    raw_pdf_dir = project_root / "data" / "raw_pdf"
    raw_text_dir = project_root / "data" / "raw_text"
    raw_text_dir.mkdir(parents=True, exist_ok=True)

    mapping = load_corpus_mapping(config_path)
    csv_path = raw_text_dir / "pdf_pages.csv"

    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["doc_id", "doc_name", "page", "text"])
        writer.writeheader()

        for doc_id, doc_name in mapping:
            pdf_path = raw_pdf_dir / doc_name
            if not pdf_path.exists():
                raise FileNotFoundError(f"未找到 PDF：{pdf_path}")

            page_texts = extract_pages_text(pdf_path)
            txt_path = raw_text_dir / f"{doc_id}.txt"

            with txt_path.open("w", encoding="utf-8") as txt_file:
                for idx, text in enumerate(page_texts, start=1):
                    writer.writerow(
                        {
                            "doc_id": doc_id,
                            "doc_name": doc_name,
                            "page": idx,
                            "text": text if text is not None else "",
                        }
                    )
                    txt_file.write(f"=== Page {idx} ===\n")
                    txt_file.write((text if text is not None else "") + "\n\n")

    print(f"完成抽取：{csv_path}")
    print(f"文档数：{len(mapping)}")


if __name__ == "__main__":
    main()
