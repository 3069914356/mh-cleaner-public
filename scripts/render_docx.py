from __future__ import annotations

import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path

import fitz


SOFFICE = Path.home() / "AppData" / "Local" / "Programs" / "LibreOfficeHeadless" / "program" / "soffice.exe"


def profile_uri(path: Path) -> str:
    return path.resolve().as_uri()


def render(input_path: Path, output_dir: Path, dpi: int, emit_pdf: bool) -> list[Path]:
    if not SOFFICE.exists():
        raise FileNotFoundError(f"LibreOffice not found: {SOFFICE}")
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="docx_render_profile_") as profile_raw, tempfile.TemporaryDirectory(
        prefix="docx_render_pdf_"
    ) as convert_raw:
        profile = Path(profile_raw)
        convert = Path(convert_raw)
        command = [
            str(SOFFICE),
            f"-env:UserInstallation={profile_uri(profile)}",
            "--invisible",
            "--headless",
            "--norestore",
            "--convert-to",
            "pdf",
            "--outdir",
            str(convert),
            str(input_path.resolve()),
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=90, check=False)
        pdf_path = convert / f"{input_path.stem}.pdf"
        if result.returncode != 0 or not pdf_path.exists() or pdf_path.stat().st_size == 0:
            raise RuntimeError(
                "DOCX to PDF conversion failed.\n"
                + f"exit={result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}"
            )
        final_pdf = output_dir / pdf_path.name
        if emit_pdf:
            shutil.copy2(pdf_path, final_pdf)
        pages: list[Path] = []
        scale = dpi / 72.0
        with fitz.open(pdf_path) as pdf:
            for index, page in enumerate(pdf, 1):
                pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
                target = output_dir / f"page-{index}.png"
                pix.save(target)
                pages.append(target)
        return pages


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("--output_dir", type=Path, required=True)
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument("--emit_pdf", action="store_true")
    args = parser.parse_args()
    pages = render(args.input, args.output_dir, args.dpi, args.emit_pdf)
    print(f"Rendered {len(pages)} pages to {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
