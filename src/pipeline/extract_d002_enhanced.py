from __future__ import annotations

import csv
import os
import re
import shutil
from pathlib import Path
from typing import Callable

import fitz
import numpy as np

try:
    import pytesseract
except Exception:  # pragma: no cover
    pytesseract = None

try:
    from rapidocr_onnxruntime import RapidOCR
except Exception:  # pragma: no cover
    RapidOCR = None


def load_d002_filename(config_path: Path) -> str:
    text = config_path.read_text(encoding="utf-8")
    pattern = r"-\s*id:\s*D002\s+filename:\s*(.+?)\s+level:"
    matched = re.search(pattern, text, flags=re.DOTALL)
    if not matched:
        raise ValueError("在 corpus_config.yaml 中未找到 D002。")
    return matched.group(1).strip()


def chinese_ratio(text: str) -> float:
    if not text:
        return 0.0
    chinese = len(re.findall(r"[\u4e00-\u9fff]", text))
    return chinese / max(len(text), 1)


def has_glyph_codes(text: str) -> bool:
    return bool(re.search(r"/G\d{2,}", text))


def is_readable_text(text: str) -> bool:
    if not text.strip():
        return False
    if has_glyph_codes(text):
        return False
    if chinese_ratio(text) >= 0.08:
        return True
    english_words = re.findall(r"[A-Za-z]{3,}", text)
    return len(english_words) >= 15


def page_to_numpy(page: fitz.Page, dpi: int = 300) -> np.ndarray:
    scale = dpi / 72.0
    matrix = fitz.Matrix(scale, scale)
    pix = page.get_pixmap(matrix=matrix, alpha=False)
    img = np.frombuffer(pix.samples, dtype=np.uint8)
    img = img.reshape(pix.height, pix.width, pix.n)
    if pix.n == 4:
        img = img[:, :, :3]
    return img


def build_ocr_engines() -> list[tuple[str, Callable[[np.ndarray], str]]]:
    engines: list[tuple[str, Callable[[np.ndarray], str]]] = []

    if pytesseract is not None:
        tesseract_cmd = shutil.which("tesseract")
        if not tesseract_cmd:
            candidates = [
                Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
                Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
            ]
            for candidate in candidates:
                if candidate.exists():
                    tesseract_cmd = str(candidate)
                    break
        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd

    tesseract_ready = False
    if pytesseract is not None:
        configured_cmd = pytesseract.pytesseract.tesseract_cmd
        if configured_cmd and Path(configured_cmd).exists():
            tesseract_ready = True

    if pytesseract is not None and tesseract_ready:
        def run_tesseract(img: np.ndarray) -> str:
            return pytesseract.image_to_string(img, lang="chi_sim+eng")

        engines.append(("tesseract", run_tesseract))

    # RapidOCR 作为可选第二引擎，默认关闭以避免模型首次下载阻塞。
    enable_rapidocr = os.getenv("ENABLE_RAPIDOCR", "0") == "1"
    if enable_rapidocr and RapidOCR is not None:
        rapid_ocr = RapidOCR()

        def run_rapidocr(img: np.ndarray) -> str:
            result, _ = rapid_ocr(img)
            if not result:
                return ""
            return "\n".join([line[1] for line in result if len(line) > 1])

        engines.append(("rapidocr", run_rapidocr))

    return engines


def ocr_fallback(img: np.ndarray, engines: list[tuple[str, Callable[[np.ndarray], str]]]) -> tuple[str, str]:
    best_text = ""
    best_engine = "none"
    best_score = -1.0
    for name, engine in engines:
        try:
            text = engine(img)
        except Exception:
            continue
        score = chinese_ratio(text)
        if score > best_score or (score == best_score and len(text) > len(best_text)):
            best_text = text
            best_engine = name
            best_score = score
    return best_text, best_engine


def main() -> None:
    project_root = Path(__file__).resolve().parents[2]
    config_path = project_root / "config" / "corpus_config.yaml"
    raw_pdf_dir = project_root / "data" / "raw_pdf"
    raw_text_dir = project_root / "data" / "raw_text"
    raw_text_dir.mkdir(parents=True, exist_ok=True)

    d002_filename = load_d002_filename(config_path)
    pdf_path = raw_pdf_dir / d002_filename
    if not pdf_path.exists():
        raise FileNotFoundError(f"未找到 D002 PDF：{pdf_path}")

    engines = build_ocr_engines()
    if not engines:
        raise RuntimeError("未检测到可用 OCR 引擎。请安装 tesseract 或 rapidocr_onnxruntime。")

    rows: list[dict[str, str | int]] = []
    with fitz.open(pdf_path) as doc:
        for idx, page in enumerate(doc, start=1):
            direct_text = page.get_text("text") or ""
            image = page_to_numpy(page, dpi=300)
            ocr_text, engine = ocr_fallback(image, engines)
            if ocr_text.strip():
                prefer_ocr = is_readable_text(ocr_text) or (len(ocr_text) >= len(direct_text) * 0.6)
            else:
                prefer_ocr = False
            final_text = ocr_text if prefer_ocr else direct_text
            method = f"ocr_{engine}" if prefer_ocr else "pymupdf_direct"
            rows.append(
                {
                    "doc_id": "D002",
                    "doc_name": d002_filename,
                    "page": idx,
                    "text": final_text,
                    "extract_method": method,
                    "is_readable": "1" if is_readable_text(final_text) else "0",
                }
            )

    d002_csv = raw_text_dir / "d002_pages_enhanced.csv"
    with d002_csv.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["doc_id", "doc_name", "page", "text", "extract_method", "is_readable"],
        )
        writer.writeheader()
        writer.writerows(rows)

    d002_txt = raw_text_dir / "D002_enhanced.txt"
    with d002_txt.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(f"=== Page {row['page']} ===\n")
            f.write(str(row["text"]) + "\n\n")

    # 覆盖 D002.txt，供后续步骤直接使用增强结果。
    (raw_text_dir / "D002.txt").write_text(d002_txt.read_text(encoding="utf-8"), encoding="utf-8")

    # 生成整库增强版 CSV：仅替换 D002 的页文本。
    base_csv = raw_text_dir / "pdf_pages.csv"
    merged_csv = raw_text_dir / "pdf_pages_enhanced.csv"
    if base_csv.exists():
        d002_map = {int(row["page"]): str(row["text"]) for row in rows}
        with base_csv.open("r", encoding="utf-8-sig", newline="") as fin, merged_csv.open(
            "w", encoding="utf-8-sig", newline=""
        ) as fout:
            reader = csv.DictReader(fin)
            writer = csv.DictWriter(fout, fieldnames=["doc_id", "doc_name", "page", "text"])
            writer.writeheader()
            for row in reader:
                if row.get("doc_id") == "D002":
                    page = int(row["page"])
                    row["text"] = d002_map.get(page, "")
                writer.writerow(
                    {
                        "doc_id": row.get("doc_id", ""),
                        "doc_name": row.get("doc_name", ""),
                        "page": row.get("page", ""),
                        "text": row.get("text", ""),
                    }
                )

    readable_pages = sum(1 for r in rows if str(r["is_readable"]) == "1")
    print(f"完成 D002 增强抽取：{pdf_path.name}")
    print(f"OCR 引擎链路：{', '.join([name for name, _ in engines])}")
    print(f"页数：{len(rows)}，可读页：{readable_pages}")
    print(f"输出：{d002_csv}")
    print(f"输出：{d002_txt}")
    if base_csv.exists():
        print(f"输出：{merged_csv}")


if __name__ == "__main__":
    main()
