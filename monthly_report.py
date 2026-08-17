#!/usr/bin/env python3
"""
月報自動化腳本

用途：把一個資料夾裡的掃描文件（PDF / Excel / 圖片）依檔名順序合併成
一份完整的月報 PDF，並自動加上封面標題頁與目錄頁（含書籤）。

使用方式：
    python3 monthly_report.py --input-dir input --month 2026-08

詳細說明見 README.md。
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import img2pdf
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

PDF_EXTS = {".pdf"}
SHEET_EXTS = {".xlsx", ".xls", ".xlsm"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}
SUPPORTED_EXTS = PDF_EXTS | SHEET_EXTS | IMAGE_EXTS

FONT_NAME = "MSung-Light"  # reportlab 內建的繁體中文 CID 字型，免額外字型檔
pdfmetrics.registerFont(UnicodeCIDFont(FONT_NAME))

ORDER_PREFIX_RE = re.compile(r"^\d+[_\-.\s]+")
TRAILING_NUM_RE = re.compile(r"[_\-]\s*(\d+)\s*$")


@dataclass
class Document:
    title: str
    sources: list[Path]
    pdf_path: Path | None = None
    page_count: int = 0
    start_page: int = 1


def group_key_and_seq(stem: str) -> tuple[str, int]:
    """把 '掃描報告_01' 這類檔名拆成 (group key, 序號)，方便把同一份文件的多張
    掃描圖片依序合併成一份多頁 PDF。"""
    m = TRAILING_NUM_RE.search(stem)
    if m:
        return stem[: m.start()], int(m.group(1))
    return stem, 0


def display_title(group_key: str) -> str:
    title = ORDER_PREFIX_RE.sub("", group_key)
    title = title.replace("_", " ").replace("-", " ").strip()
    return title or group_key


def discover_documents(input_dir: Path) -> list[Document]:
    files = sorted(
        p for p in input_dir.iterdir()
        if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in SUPPORTED_EXTS
    )
    if not files:
        return []

    docs: list[Document] = []
    image_groups: dict[str, Document] = {}

    for path in files:
        ext = path.suffix.lower()
        if ext in IMAGE_EXTS:
            key, _seq = group_key_and_seq(path.stem)
            doc = image_groups.get(key)
            if doc is None:
                doc = Document(title=display_title(key), sources=[])
                image_groups[key] = doc
                docs.append(doc)
            doc.sources.append(path)
        else:
            docs.append(Document(title=display_title(path.stem), sources=[path]))

    for doc in docs:
        if len(doc.sources) > 1:
            doc.sources.sort(key=lambda p: group_key_and_seq(p.stem)[1])

    return docs


def convert_sheet_to_pdf(src: Path, work_dir: Path) -> Path:
    profile_dir = work_dir / f"lo_profile_{src.stem}"
    profile_dir.mkdir(parents=True, exist_ok=True)
    out_dir = work_dir / "converted"
    out_dir.mkdir(exist_ok=True)
    cmd = [
        "soffice",
        "--headless",
        "--norestore",
        f"-env:UserInstallation=file://{profile_dir}",
        "--convert-to", "pdf",
        "--outdir", str(out_dir),
        str(src),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    out_path = out_dir / (src.stem + ".pdf")
    if result.returncode != 0 or not out_path.exists():
        raise RuntimeError(
            f"轉換 {src.name} 失敗 (LibreOffice)：\n{result.stdout}\n{result.stderr}"
        )
    return out_path


def convert_images_to_pdf(sources: list[Path], out_path: Path) -> Path:
    with open(out_path, "wb") as f:
        f.write(img2pdf.convert([str(p) for p in sources]))
    return out_path


def materialize_document_pdf(doc: Document, work_dir: Path, index: int) -> Path:
    ext = doc.sources[0].suffix.lower()
    if ext in PDF_EXTS:
        return doc.sources[0]
    if ext in SHEET_EXTS:
        return convert_sheet_to_pdf(doc.sources[0], work_dir)
    if ext in IMAGE_EXTS:
        out_dir = work_dir / "converted"
        out_dir.mkdir(exist_ok=True)
        out_path = out_dir / f"{index:03d}_{doc.sources[0].stem}.pdf"
        return convert_images_to_pdf(doc.sources, out_path)
    raise ValueError(f"不支援的檔案類型: {ext}")


def build_cover_page(out_path: Path, title: str, subtitle: str) -> None:
    c = canvas.Canvas(str(out_path), pagesize=A4)
    width, height = A4

    c.setFont(FONT_NAME, 30)
    c.drawCentredString(width / 2, height * 0.6, title)

    c.setFont(FONT_NAME, 18)
    c.drawCentredString(width / 2, height * 0.6 - 14 * mm, subtitle)

    c.setFont(FONT_NAME, 10)
    generated = datetime.now().strftime("%Y-%m-%d %H:%M")
    c.drawCentredString(width / 2, 20 * mm, f"產出時間：{generated}")

    c.showPage()
    c.save()


ENTRIES_PER_TOC_PAGE = 32


def build_toc_pages(out_path: Path, docs: list[Document]) -> int:
    width, height = A4
    top_margin = 30 * mm
    bottom_margin = 25 * mm
    line_height = 8 * mm
    usable_height = height - top_margin - bottom_margin
    entries_per_page = max(1, int(usable_height // line_height))

    c = canvas.Canvas(str(out_path), pagesize=A4)
    page_count = 0
    i = 0
    while i < len(docs) or page_count == 0:
        page_count += 1
        c.setFont(FONT_NAME, 16)
        c.drawString(20 * mm, height - 18 * mm, "目錄")
        c.setFont(FONT_NAME, 11)
        y = height - top_margin
        for _ in range(entries_per_page):
            if i >= len(docs):
                break
            doc = docs[i]
            num = f"{i + 1:02d}."
            label = f"{num}  {doc.title}"
            page_no = str(doc.start_page)
            dots_width = width - 40 * mm
            c.drawString(20 * mm, y, label)
            c.drawRightString(20 * mm + dots_width, y, page_no)
            y -= line_height
            i += 1
        c.showPage()
        if i >= len(docs):
            break
    c.save()
    return page_count


def assemble_report(input_dir: Path, output_path: Path, title: str, month_label: str, keep_temp: bool) -> None:
    docs = discover_documents(input_dir)
    if not docs:
        raise SystemExit(f"在 {input_dir} 找不到任何可用的檔案 (支援: {sorted(SUPPORTED_EXTS)})")

    work_dir = Path(tempfile.mkdtemp(prefix="monthly_report_"))
    try:
        print(f"發現 {len(docs)} 份文件，開始轉換...")
        for idx, doc in enumerate(docs, start=1):
            print(f"  [{idx}/{len(docs)}] {doc.title} ({len(doc.sources)} 個檔案)")
            doc.pdf_path = materialize_document_pdf(doc, work_dir, idx)
            doc.page_count = len(PdfReader(str(doc.pdf_path)).pages)

        toc_page_count_estimate = max(1, -(-len(docs) // ENTRIES_PER_TOC_PAGE))
        page_cursor = 1 + toc_page_count_estimate + 1  # 封面(1頁) + 目錄(估算) -> 下一頁起始
        for doc in docs:
            doc.start_page = page_cursor
            page_cursor += doc.page_count

        cover_path = work_dir / "cover.pdf"
        build_cover_page(cover_path, title, month_label)

        toc_path = work_dir / "toc.pdf"
        actual_toc_pages = build_toc_pages(toc_path, docs)
        if actual_toc_pages != toc_page_count_estimate:
            shift = actual_toc_pages - toc_page_count_estimate
            for doc in docs:
                doc.start_page += shift
            toc_path.unlink()
            build_toc_pages(toc_path, docs)

        writer = PdfWriter()
        writer.append(str(cover_path), import_outline=False)
        writer.append(str(toc_path), import_outline=False)
        for doc in docs:
            base_page = len(writer.pages)
            writer.append(str(doc.pdf_path), import_outline=False)
            writer.add_outline_item(doc.title, base_page)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "wb") as f:
            writer.write(f)
        print(f"完成！月報已輸出至: {output_path}")
    finally:
        if keep_temp:
            print(f"暫存檔保留在: {work_dir}")
        else:
            shutil.rmtree(work_dir, ignore_errors=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="把資料夾內的掃描文件合併成一份月報 PDF")
    parser.add_argument("--input-dir", default="input", help="來源檔案資料夾 (預設: input)")
    parser.add_argument("--output", default=None, help="輸出 PDF 路徑 (預設: output/月報_<月份>.pdf)")
    parser.add_argument("--month", default=None, help="月份標籤，格式 YYYY-MM (預設: 當月)")
    parser.add_argument("--title", default="月報", help="封面主標題 (預設: 月報)")
    parser.add_argument("--keep-temp", action="store_true", help="保留轉換過程的暫存檔，方便除錯")
    parser.add_argument("--dry-run", action="store_true", help="只列出偵測到的文件與順序，不產生 PDF")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    input_dir = Path(args.input_dir)
    if not input_dir.is_dir():
        raise SystemExit(f"找不到輸入資料夾: {input_dir}")

    month_label = args.month or datetime.now().strftime("%Y-%m")
    try:
        datetime.strptime(month_label, "%Y-%m")
    except ValueError:
        raise SystemExit("--month 格式錯誤，請使用 YYYY-MM，例如 2026-08")
    month_display = f"{month_label[:4]}年{int(month_label[5:7])}月"

    output_path = Path(args.output) if args.output else Path("output") / f"月報_{month_label}.pdf"

    if args.dry_run:
        docs = discover_documents(input_dir)
        if not docs:
            print(f"在 {input_dir} 找不到任何可用的檔案 (支援: {sorted(SUPPORTED_EXTS)})")
            return
        print(f"偵測到 {len(docs)} 份文件（合併順序如下）：")
        for i, doc in enumerate(docs, start=1):
            names = ", ".join(p.name for p in doc.sources)
            print(f"  {i:02d}. {doc.title}  <- {names}")
        return

    assemble_report(input_dir, output_path, args.title, month_display, args.keep_temp)


if __name__ == "__main__":
    main()
