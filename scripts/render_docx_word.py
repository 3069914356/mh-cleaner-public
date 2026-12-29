from __future__ import annotations

import argparse
from pathlib import Path

import fitz
import win32com.client


def render(input_path: Path, output_dir: Path, dpi: int = 150) -> list[Path]:
    input_path = input_path.resolve()
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = output_dir / f"{input_path.stem}.pdf"
    word = win32com.client.DispatchEx("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    document = None
    try:
        document = word.Documents.Open(str(input_path), ReadOnly=True)
        document.ExportAsFixedFormat(str(pdf_path), 17)
    finally:
        if document is not None:
            document.Close(False)
        try:
            word.Quit()
        except Exception:
            # Some Office installations release the application proxy as soon
            # as the last automation document closes.
            pass
    scale = dpi / 72.0
    pages: list[Path] = []
    with fitz.open(pdf_path) as pdf:
        for index, page in enumerate(pdf, 1):
            pixmap = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
            target = output_dir / f"page-{index}.png"
            pixmap.save(target)
            pages.append(target)
    return pages


def main() -> int:
    parser = argparse.ArgumentParser(description="使用Microsoft Word渲染DOCX并逐页导出PNG")
    parser.add_argument("input", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--dpi", type=int, default=150)
    args = parser.parse_args()
    pages = render(args.input, args.output_dir, args.dpi)
    print(f"Rendered {len(pages)} pages to {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
