from __future__ import annotations

import sys
from pathlib import Path

import win32com.client


def argument_after(name: str, values: list[str]) -> str:
    try:
        return values[values.index(name) + 1]
    except (ValueError, IndexError):
        return ""


def main() -> int:
    args = sys.argv[1:]
    outdir_text = argument_after("--outdir", args)
    convert_type = argument_after("--convert-to", args).lower()
    candidates = [Path(value) for value in args if not value.startswith("-")]
    source = next((path for path in reversed(candidates) if path.exists() and path.is_file()), None)
    if not source or not outdir_text or not convert_type.startswith("pdf"):
        return 2

    output_dir = Path(outdir_text)
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f"{source.stem}.pdf"
    app = win32com.client.DispatchEx("kwps.Application")
    app.Visible = False
    document = None
    try:
        document = app.Documents.Open(str(source.resolve()))
        document.ExportAsFixedFormat(str(target.resolve()), 17)
    finally:
        if document is not None:
            document.Close(False)
        app.Quit()
    return 0 if target.exists() and target.stat().st_size > 0 else 3


if __name__ == "__main__":
    raise SystemExit(main())
