from __future__ import annotations

import importlib.util
import os
from pathlib import Path


RENDERER = Path(
    r"C:\Users\Administrator\.codex\plugins\cache\openai-primary-runtime"
    r"\documents\26.812.11052\skills\documents\render_docx.py"
)


def load_renderer():
    spec = importlib.util.spec_from_file_location("codex_documents_render_docx", RENDERER)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载文档渲染器：{RENDERER}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> None:
    renderer = load_renderer()

    def convert_to_pdf_fixed(
        doc_path: str,
        user_profile: str,
        convert_tmp_dir: str,
        stem: str,
        verbose: bool,
    ) -> tuple[str, str]:
        renderer._prepend_bundled_runtime_bin()
        env = renderer._build_lo_env(user_profile)
        profile_uri = Path(user_profile).resolve().as_uri()
        cmd = [
            "soffice",
            f"-env:UserInstallation={profile_uri}",
            "--invisible",
            "--headless",
            "--norestore",
            "--convert-to",
            "pdf",
            "--outdir",
            convert_tmp_dir,
            doc_path,
        ]
        proc = renderer._run_cmd(cmd, env=env, verbose=verbose)
        pdf = os.path.join(convert_tmp_dir, f"{stem}.pdf")
        debug = (
            "Windows URI-safe LibreOffice conversion\n"
            f"CMD: {' '.join(cmd)}\nEXIT: {proc.returncode}\n"
            f"STDOUT: {proc.stdout or ''}\nSTDERR: {proc.stderr or ''}"
        )
        return (pdf if os.path.isfile(pdf) and os.path.getsize(pdf) > 0 else "", debug)

    # The bundled renderer's generic file:// concatenation is invalid for a Windows
    # drive-letter path.  Only the URI construction is replaced; PDF rasterization,
    # naming and all other render/QA behavior remain the bundled implementation.
    renderer.convert_to_pdf = convert_to_pdf_fixed
    renderer.main()


if __name__ == "__main__":
    main()
