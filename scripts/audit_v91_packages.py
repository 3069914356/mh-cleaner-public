from __future__ import annotations

import json
import re
import sqlite3
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE_INDEX = ROOT / "artifacts" / "v91" / "handover_packages.json"
OUTPUT = ROOT / "artifacts" / "v91" / "handover_package_audit.json"
KEY_PATTERN = re.compile(rb"\bsk-[A-Za-z0-9_-]{24,}\b")


def main() -> int:
    index = json.loads(PACKAGE_INDEX.read_text(encoding="utf-8"))
    code_zip = Path(index["code_zip"])
    private_root = Path(index["private_root"])
    with zipfile.ZipFile(code_zip) as archive:
        names = archive.namelist()
        forbidden = [
            name for name in names
            if name.casefold().endswith((".sqlite3", ".db", ".pem", ".key", ".pfx", "/.env"))
        ]
        key_hits = []
        for name in names:
            if not name.casefold().endswith((".py", ".md", ".json", ".txt", ".toml", ".ps1", ".cmd")):
                continue
            for match in KEY_PATTERN.findall(archive.read(name)):
                key_hits.append({"file": name, "masked": match[:5].decode("ascii", "ignore") + "***"})
    database_rows = []
    for path in sorted((private_root / "data" / "production").glob("*.sqlite3")):
        with sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True) as connection:
            integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        database_rows.append({"name": path.name, "integrity": integrity})
    report_count = len(list((private_root / "reports").glob("*.docx")))
    result = {
        "code_zip": str(code_zip),
        "code_zip_exists": code_zip.is_file(),
        "code_forbidden_files": forbidden,
        "code_plaintext_key_hits": key_hits,
        "private_root": str(private_root),
        "private_database_count": len(database_rows),
        "private_database_integrity": database_rows,
        "private_report_count": report_count,
        "passed": (
            code_zip.is_file() and not forbidden and not key_hits
            and len(database_rows) == 9
            and all(row["integrity"] == "ok" for row in database_rows)
            and report_count >= 11
        ),
    }
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
