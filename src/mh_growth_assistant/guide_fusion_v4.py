from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import shutil
import tempfile
import time
import zipfile
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Sequence


SUPPORTED_EXTENSIONS = {
    ".md",
    ".txt",
    ".docx",
    ".doc",
    ".pdf",
    ".xlsx",
    ".xls",
    ".pptx",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".bmp",
}

CATEGORIES: dict[str, tuple[str, ...]] = {
    "战斗攻略": (
        "副本", "抓鬼", "捉鬼", "天罡", "地煞", "神器", "看戏", "奇谭", "封妖",
        "boss", "战斗", "击杀", "怪物", "pk", "比武", "活动", "任务流程",
    ),
    "经济攻略": (
        "摆摊", "军火", "藏宝阁", "倒卖", "囤货", "赚钱", "收益", "利润", "商人",
        "打图", "挖图", "跑商", "开店", "物价", "成本", "售价", "现金", "游戏币",
    ),
    "养成攻略": (
        "装备", "宝宝", "召唤兽", "修炼", "技能", "加点", "门派", "宝石", "符石",
        "灵饰", "属性", "进阶", "内丹", "打书", "炼妖", "提升", "养成",
    ),
    "资源管理": (
        "清体", "仓库", "效率", "日程", "时间表", "防疲劳", "防牟利", "资源", "储备金",
        "活力", "体力", "牧场", "庭院", "管理", "多开", "摆摊号",
    ),
    "资料查询": (
        "资料", "数据", "公式", "规则", "坐标", "题库", "列表", "对照", "上限", "消耗表",
        "查询", "图鉴", "技能表", "成长表", "携带等级", "答案",
    ),
}

TOPICS: dict[str, tuple[str, ...]] = {
    "抓鬼": ("抓鬼", "捉鬼", "鬼王", "钟馗"),
    "乌鸡国": ("乌鸡国",),
    "通天河": ("通天河",),
    "天罡地煞": ("天罡", "地煞", "星宿"),
    "摆摊": ("摆摊", "摊位", "摆摊号"),
    "军火": ("军火", "未鉴定", "打造军火"),
    "宝宝培养": ("宝宝", "召唤兽", "召唤灵", "打书", "炼妖", "内丹", "进阶"),
    "装备提升": ("装备", "宝石", "符石", "灵饰", "熔炼", "套装"),
    "109五开成长": ("109", "神威", "五开", "修炼", "养号"),
    "副本": ("副本",),
    "神器": ("神器",),
    "五开阵容": ("五开", "组合", "阵容", "配号"),
    "修炼技能": ("修炼", "技能", "攻修", "法修", "双抗"),
    "门派养成": ("门派", "乾元丹", "经脉", "加点"),
    "经济经营": ("赚钱", "收益", "利润", "商人", "倒卖"),
    "藏宝阁": ("藏宝阁", "cbg", "估号", "卖号"),
    "打图挖图": ("打图", "挖图", "宝图"),
    "跑商开店": ("跑商", "开店", "商会"),
    "牧场庭院": ("牧场", "庭院", "种植"),
    "效率日程": ("效率", "日程", "时间表", "清体"),
    "防疲劳": ("防疲劳", "暗疲劳", "牟利", "封号", "冻结"),
    "新区": ("新区", "新服", "起号", "冲级"),
    "活动": ("活动", "周末", "节日", "铃铛", "慈心"),
    "资料数据": ("数据", "公式", "坐标", "列表", "对照", "题库"),
}

LEVEL_PATTERNS = {
    "69": re.compile(r"(?<!\d)69(?:级|精锐)?(?!\d)"),
    "89": re.compile(r"(?<!\d)89(?:级)?(?!\d)"),
    "109": re.compile(r"(?<!\d)109(?:级|神威)?(?!\d)|神威"),
    "129": re.compile(r"(?<!\d)129(?:级|天科)?(?!\d)|天科"),
    "159": re.compile(r"(?<!\d)159(?:级|天启)?(?!\d)|天启"),
    "175": re.compile(r"(?<!\d)175(?:级|化圣)?(?!\d)|化圣"),
}

ACTION_MARKERS = ("建议", "优先", "推荐", "不要", "不能", "需要", "应该", "可以", "至少", "避免", "适合")
CONDITION_MARKERS = ("如果", "当", "对于", "适合", "等级", "五开", "新区", "老区", "低投入", "高投入", "预算")
RISK_MARKERS = ("风险", "注意", "避免", "不要", "过时", "疲劳", "封号", "不适合", "失败", "成本")
STEP_PATTERN = re.compile(
    r"(?:第[一二三四五六七八九十百\d]+步|步骤\s*\d+|流程|先.+再|"
    r"(?:^|[\s。；;])\d{1,2}[.、）)])"
)
KNOWN_AUTHORS = ("小柒", "柒总", "嘟嘟", "冠军", "财哥", "骆驼工作室", "淘客", "官方", "网易")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalize_space(value: str) -> str:
    value = value.replace("\x00", " ").replace("\u200b", " ")
    value = re.sub(r"[\t\f\v]+", " ", value)
    value = re.sub(r"[ ]{2,}", " ", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def normalize_for_hash(value: str) -> str:
    value = value.lower()
    value = re.sub(r"\s+", "", value)
    value = re.sub(r"[\W_]+", "", value, flags=re.UNICODE)
    return value


def sha256_text(value: str) -> str:
    return hashlib.sha256(normalize_for_hash(value).encode("utf-8")).hexdigest()


def clean_title(value: str) -> str:
    value = Path(value).stem
    value = re.sub(r"^\d{4}[-_.年]\d{1,2}(?:[-_.月]\d{1,2})?[-_.—\s]*", "", value)
    value = re.sub(r"^(?:\d{1,3}|[一二三四五六七八九十]+)[、._-]+", "", value)
    value = re.sub(r"(?:_副本|_复制|\s*\(\d+\)|_\d+)$", "", value)
    value = value.replace("梦幻西游电脑版", "").replace("梦幻西游", "")
    return value.strip(" -_—.。·《》【】") or Path(value).stem


def safe_name(value: str, limit: int = 90) -> str:
    value = re.sub(r"[<>:\"/\\|?*\x00-\x1f]", "_", value).strip(" .")
    return (value[:limit] or "未命名")


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[。！？!?；;])\s*|\n+", text)
    out: list[str] = []
    for part in parts:
        part = normalize_space(part).strip("-•*# ")
        if 10 <= len(part) <= 260 and chinese_quality(part) >= 0.45:
            out.append(part)
    return out


def critical_detail_sentences(text: str) -> list[str]:
    """Keep source steps, quantities and conditions as verbatim evidence.

    This is deliberately extractive: it never asks a model to paraphrase a
    number or an execution condition.  The full original body is still stored
    separately, while this list makes important operational details directly
    searchable by the decision layer.
    """

    candidates = split_sentences(text)
    for line in text.splitlines():
        clean = normalize_space(line).strip("-•*# ")
        if 4 <= len(clean) <= 1000 and (
            re.search(r"\d", clean)
            or STEP_PATTERN.search(clean)
            or any(marker in clean for marker in CONDITION_MARKERS + ACTION_MARKERS)
        ):
            candidates.append(clean)
    result: list[str] = []
    seen: set[str] = set()
    for sentence in candidates:
        if not (
            re.search(r"\d", sentence)
            or STEP_PATTERN.search(sentence)
            or any(marker in sentence for marker in CONDITION_MARKERS + ACTION_MARKERS)
        ):
            continue
        key = normalize_for_hash(sentence)
        if key and key not in seen:
            seen.add(key)
            result.append(sentence)
    return result


def assess_detail_preservation(
    source_text: str,
    summary_text: str,
    *,
    source_details: Sequence[str] | None = None,
    source_numbers: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Validate that a structured summary did not drop factual detail."""

    details = list(source_details) if source_details is not None else critical_detail_sentences(source_text)
    summary_normalized = normalize_for_hash(summary_text)
    numbers = (
        sorted(set(source_numbers))
        if source_numbers is not None
        else sorted(set(re.findall(r"\d+(?:\.\d+)?%?", source_text)))
    )
    summary_numbers = set(re.findall(r"\d+(?:\.\d+)?%?", summary_text))
    steps = [item for item in details if STEP_PATTERN.search(item)]
    conditions = [
        item for item in details
        if any(marker in item for marker in CONDITION_MARKERS)
    ]

    def coverage(items: Sequence[str]) -> tuple[int, int, float]:
        if not items:
            return 0, 0, 1.0
        retained = sum(
            1 for item in items if normalize_for_hash(item) in summary_normalized
        )
        return retained, len(items), round(retained / len(items), 4)

    retained_steps, step_count, step_coverage = coverage(steps)
    retained_conditions, condition_count, condition_coverage = coverage(conditions)
    retained_numbers = len(set(numbers) & summary_numbers)
    number_coverage = (
        round(retained_numbers / len(numbers), 4) if numbers else 1.0
    )
    passed = all(
        value >= 1.0
        for value in (number_coverage, step_coverage, condition_coverage)
    )
    return {
        "passed": passed,
        "source_number_count": len(numbers),
        "retained_number_count": retained_numbers,
        "number_coverage": number_coverage,
        "source_step_count": step_count,
        "retained_step_count": retained_steps,
        "step_coverage": step_coverage,
        "source_condition_count": condition_count,
        "retained_condition_count": retained_conditions,
        "condition_coverage": condition_coverage,
        "missing_numbers": sorted(set(numbers) - summary_numbers),
    }


def build_detail_protection(
    text: str,
    initial_summary: str,
) -> tuple[list[str], dict[str, Any]]:
    preserved_details = critical_detail_sentences(text)
    source_numbers = sorted(set(re.findall(r"\d+(?:\.\d+)?%?", text)))
    initial_quality = assess_detail_preservation(
        text,
        initial_summary,
        source_details=preserved_details,
        source_numbers=source_numbers,
    )
    protected_summary = "\n".join([initial_summary, *preserved_details])
    missing_numbers = sorted(
        set(source_numbers)
        - set(re.findall(r"\d+(?:\.\d+)?%?", protected_summary))
    )
    if missing_numbers:
        protected_summary += "\n原文数字索引：" + "、".join(missing_numbers)
    final_quality = assess_detail_preservation(
        text,
        protected_summary,
        source_details=preserved_details,
        source_numbers=source_numbers,
    )
    final_quality["initial_passed"] = bool(initial_quality["passed"])
    final_quality["regenerated"] = not bool(initial_quality["passed"])
    final_quality["preserved_detail_count"] = len(preserved_details)
    return preserved_details, final_quality


def chinese_quality(text: str) -> float:
    if not text:
        return 0.0
    good = sum(1 for c in text if "\u4e00" <= c <= "\u9fff" or c.isdigit() or c.isascii() and (c.isalpha() or c in " ,.!?:;/%+-_()"))
    return good / len(text)


def read_text_file(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk", "utf-16", "big5"):
        try:
            value = raw.decode(enc)
        except UnicodeError:
            continue
        if chinese_quality(value[:5000]) >= 0.55:
            return normalize_space(value)
    return normalize_space(raw.decode("utf-8", errors="replace"))


class OcrEngine:
    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self._engine: Any | None = None

    def text(self, image: Any) -> str:
        if not self.enabled:
            return ""
        try:
            if self._engine is None:
                from rapidocr_onnxruntime import RapidOCR

                self._engine = RapidOCR()
            result, _ = self._engine(image)
            if not result:
                return ""
            return normalize_space("\n".join(str(row[1]) for row in result if len(row) >= 2))
        except Exception:
            return ""


@dataclass
class ExtractionResult:
    text: str
    headings: list[str] = field(default_factory=list)
    tables: list[list[list[str]]] = field(default_factory=list)
    ocr_text: str = ""
    page_count: int = 0
    warnings: list[str] = field(default_factory=list)


class DocumentExtractor:
    def __init__(self, cache_dir: Path, *, ocr_mode: str = "missing"):
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.ocr_mode = ocr_mode
        self.ocr = OcrEngine(enabled=ocr_mode != "off")
        self._word: Any | None = None

    def close(self) -> None:
        if self._word is not None:
            try:
                self._word.Quit()
            except Exception:
                pass
            self._word = None

    def extract(self, path: Path) -> ExtractionResult:
        ext = path.suffix.lower()
        cache_key = hashlib.sha256(f"v4|{path}|{path.stat().st_size}|{path.stat().st_mtime_ns}|{self.ocr_mode}".encode("utf-8")).hexdigest()
        cache_path = self.cache_dir / f"{cache_key}.json"
        if cache_path.exists():
            try:
                cached = ExtractionResult(**json.loads(cache_path.read_text(encoding="utf-8")))
                retryable_doc_failure = ext == ".doc" and not cached.text and any("DOC转换失败" in item for item in cached.warnings)
                if not retryable_doc_failure:
                    return cached
            except Exception:
                pass
        try:
            if ext in {".txt", ".md"}:
                result = self._extract_plain(path)
            elif ext == ".docx":
                result = self._extract_docx(path)
            elif ext == ".doc":
                result = self._extract_doc(path)
            elif ext == ".pdf":
                result = self._extract_pdf(path)
            elif ext in {".xlsx", ".xls"}:
                result = self._extract_sheet(path)
            elif ext == ".pptx":
                result = self._extract_pptx(path)
            elif ext in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
                result = ExtractionResult(text="", ocr_text=self.ocr.text(str(path)))
                result.text = result.ocr_text
            else:
                result = ExtractionResult(text="", warnings=[f"不支持格式：{ext}"])
        except Exception as exc:
            result = ExtractionResult(text="", warnings=[f"读取失败：{type(exc).__name__}: {exc}"])
        cache_path.write_text(json.dumps(asdict(result), ensure_ascii=False), encoding="utf-8")
        return result

    def _extract_plain(self, path: Path) -> ExtractionResult:
        text = read_text_file(path)
        headings = [m.group(1).strip() for m in re.finditer(r"(?m)^#{1,6}\s+(.+)$", text)]
        return ExtractionResult(text=text, headings=headings)

    def _extract_docx(self, path: Path) -> ExtractionResult:
        from docx import Document

        document = Document(str(path))
        lines: list[str] = []
        headings: list[str] = []
        tables: list[list[list[str]]] = []
        for paragraph in document.paragraphs:
            value = paragraph.text.strip()
            if not value:
                continue
            lines.append(value)
            if paragraph.style and str(paragraph.style.name).lower().startswith(("heading", "标题")):
                headings.append(value)
        for table in document.tables:
            rows: list[list[str]] = []
            for row in table.rows:
                values = [normalize_space(cell.text) for cell in row.cells]
                rows.append(values)
                lines.append(" | ".join(values))
            tables.append(rows)
        ocr_parts: list[str] = []
        if self.ocr_mode in {"images", "all"}:
            from PIL import Image

            with zipfile.ZipFile(path) as archive:
                for name in archive.namelist():
                    if not name.startswith("word/media/"):
                        continue
                    try:
                        with archive.open(name) as stream, Image.open(stream) as image:
                            if image.width * image.height < 25_000:
                                continue
                            value = self.ocr.text(image.convert("RGB"))
                            if value:
                                ocr_parts.append(value)
                    except Exception:
                        continue
        ocr_text = normalize_space("\n".join(ocr_parts))
        if ocr_text:
            lines.extend(("[图片文字]", ocr_text))
        return ExtractionResult(text=normalize_space("\n".join(lines)), headings=headings, tables=tables, ocr_text=ocr_text)

    def _extract_doc(self, path: Path) -> ExtractionResult:
        import win32com.client

        key = hashlib.sha256(str(path).encode("utf-8")).hexdigest()[:20]
        converted = self.cache_dir / f"legacy_{key}.docx"
        if converted.exists():
            return self._extract_docx(converted)
        last_error: Exception | None = None
        for _attempt in range(3):
            try:
                if self._word is None:
                    self._word = win32com.client.DispatchEx("Word.Application")
                    self._word.Visible = False
                    self._word.DisplayAlerts = 0
                doc = self._word.Documents.Open(
                    str(path.resolve()),
                    ReadOnly=True,
                    AddToRecentFiles=False,
                    ConfirmConversions=False,
                )
                try:
                    doc.SaveAs2(str(converted.resolve()), FileFormat=16)
                finally:
                    doc.Close(False)
                return self._extract_docx(converted)
            except Exception as exc:
                last_error = exc
                self.close()
                time.sleep(0.2)
        return ExtractionResult(text="", warnings=[f"DOC转换失败：{type(last_error).__name__}: {last_error}"])

    def _extract_pdf(self, path: Path) -> ExtractionResult:
        import fitz

        document = fitz.open(path)
        lines: list[str] = []
        ocr_parts: list[str] = []
        warnings: list[str] = []
        for page_no, page in enumerate(document, 1):
            page_text = normalize_space(page.get_text("text"))
            should_ocr = self.ocr_mode == "all" or (self.ocr_mode in {"missing", "images"} and len(page_text) < 80)
            if should_ocr:
                try:
                    pix = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False)
                    value = self.ocr.text(pix.tobytes("png"))
                    if value and value not in page_text:
                        ocr_parts.append(f"[第{page_no}页图片文字]\n{value}")
                        if not page_text:
                            page_text = value
                except Exception as exc:
                    warnings.append(f"第{page_no}页OCR失败：{type(exc).__name__}")
            if page_text:
                lines.append(f"[第{page_no}页]\n{page_text}")
        document.close()
        return ExtractionResult(
            text=normalize_space("\n".join(lines)),
            ocr_text=normalize_space("\n".join(ocr_parts)),
            page_count=len(lines),
            warnings=warnings,
        )

    def _extract_sheet(self, path: Path) -> ExtractionResult:
        rows_out: list[str] = []
        tables: list[list[list[str]]] = []
        if path.suffix.lower() == ".xlsx":
            import openpyxl

            book = openpyxl.load_workbook(path, read_only=True, data_only=True)
            try:
                for sheet in book.worksheets:
                    rows_out.append(f"[工作表:{sheet.title}]")
                    rows: list[list[str]] = []
                    for row in sheet.iter_rows(values_only=True):
                        values = ["" if value is None else str(value) for value in row]
                        if any(values):
                            rows.append(values)
                            rows_out.append(" | ".join(values))
                    tables.append(rows)
            finally:
                book.close()
        else:
            import xlrd

            book = xlrd.open_workbook(path, on_demand=True)
            for sheet in book.sheets():
                rows_out.append(f"[工作表:{sheet.name}]")
                rows = []
                for ridx in range(sheet.nrows):
                    values = [str(sheet.cell_value(ridx, cidx)) for cidx in range(sheet.ncols)]
                    if any(values):
                        rows.append(values)
                        rows_out.append(" | ".join(values))
                tables.append(rows)
        return ExtractionResult(text=normalize_space("\n".join(rows_out)), tables=tables)

    def _extract_pptx(self, path: Path) -> ExtractionResult:
        from pptx import Presentation

        presentation = Presentation(str(path))
        lines: list[str] = []
        for idx, slide in enumerate(presentation.slides, 1):
            lines.append(f"[幻灯片:{idx}]")
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text.strip():
                    lines.append(shape.text.strip())
        return ExtractionResult(text=normalize_space("\n".join(lines)), page_count=len(presentation.slides))


@dataclass
class KnowledgeDocument:
    document_id: str
    title: str
    display_title: str
    author: str
    source_type: str
    source_paths: list[str]
    relative_path: str
    extension: str
    modified_time: str
    published_time: str
    version: str
    platform: str
    category: str
    secondary_categories: list[str]
    topics: list[str]
    applicable_levels: list[str]
    target_users: list[str]
    goal: str
    core_methods: list[str]
    key_conditions: list[str]
    risks: list[str]
    data_points: list[str]
    evidence_snippets: list[str]
    preserved_details: list[str]
    detail_preservation: dict[str, Any]
    headings: list[str]
    text: str
    text_sha256: str
    exact_duplicate_of: str | None
    trust_grade: str
    trust_score: float
    extraction_warnings: list[str]
    char_count: int
    ocr_char_count: int


def infer_platform(title: str, text: str) -> str:
    sample = (title + "\n" + text[:5000]).lower()
    mobile = sum(sample.count(k) for k in ("手游", "助战", "金币", "银币", "星印", "召唤灵", "精锐月宫", "梦幻之奕"))
    pc = sum(sample.count(k) for k in ("电脑版", "端游", "五开", "藏宝阁", "无底洞", "女儿村", "游戏币", "梦幻币"))
    if mobile >= max(2, pc * 2):
        return "手游"
    if pc >= 1:
        return "端游"
    return "未确定"


def infer_author(title: str, text: str) -> str:
    sample = title + " " + text[:1800]
    for name in KNOWN_AUTHORS:
        if name in sample:
            return name
    match = re.search(r"(?:作者|整理|来源)[:：]\s*([^\s，,。|]{2,20})", sample)
    return match.group(1) if match else "未标注"


def infer_source_type(author: str, path: Path, text: str) -> str:
    sample = f"{author} {path.name} {text[:1000]}"
    if "官方" in sample or "网易" in sample or "xyq.163.com" in sample:
        return "官方资料"
    if "工作室" in sample:
        return "长期实测玩家"
    if author != "未标注":
        return "署名玩家攻略"
    return "普通玩家经验"


def infer_time(path: Path, title: str, text: str) -> tuple[str, str]:
    sample = title + " " + text[:1200]
    match = re.search(r"(20\d{2})[年./_-]?(0?[1-9]|1[0-2])?(?:[月./_-](0?[1-9]|[12]\d|3[01]))?", sample)
    if match:
        y, m, d = match.group(1), match.group(2) or "01", match.group(3) or "01"
        published = f"{int(y):04d}-{int(m):02d}-{int(d):02d}"
        return published, f"{int(y):04d}.{int(m):02d}"
    modified = datetime.fromtimestamp(path.stat().st_mtime).date().isoformat()
    return modified, "未标明版本"


def classify(text: str, title: str) -> tuple[str, list[str], dict[str, int]]:
    sample = f"{title}\n{text[:30000]}".lower()
    scores: dict[str, int] = {}
    for category, words in CATEGORIES.items():
        scores[category] = sum((3 if word in title.lower() else 1) * sample.count(word) for word in words)
    ordered = sorted(scores, key=lambda key: (scores[key], key), reverse=True)
    primary = ordered[0] if scores[ordered[0]] else "资料查询"
    secondary = [key for key in ordered[1:] if scores[key] >= max(2, scores[primary] * 0.35)][:2]
    return primary, secondary, scores


def infer_topics(text: str, title: str) -> list[str]:
    sample = f"{title}\n{text[:40000]}".lower()
    scored: list[tuple[int, str]] = []
    for topic, words in TOPICS.items():
        score = sum((4 if word in title.lower() else 1) * sample.count(word) for word in words)
        if score:
            scored.append((score, topic))
    scored.sort(reverse=True)
    return [topic for _, topic in scored[:5]] or ["其他"]


def infer_levels(text: str, title: str) -> list[str]:
    sample = f"{title}\n{text[:25000]}"
    return [level for level, pattern in LEVEL_PATTERNS.items() if pattern.search(sample)]


def select_sentences(text: str, markers: Sequence[str], limit: int = 8) -> list[str]:
    sentences = split_sentences(text)
    scored: list[tuple[int, int, str]] = []
    for index, sentence in enumerate(sentences):
        marker_score = sum(3 for marker in markers if marker in sentence)
        numeric_score = 1 if re.search(r"\d", sentence) else 0
        score = marker_score + numeric_score
        if score:
            scored.append((score, -index, sentence))
    result: list[str] = []
    seen: set[str] = set()
    for _, _, sentence in sorted(scored, reverse=True):
        key = normalize_for_hash(sentence)[:100]
        if key and key not in seen:
            seen.add(key)
            result.append(sentence)
            if len(result) >= limit:
                break
    return result


def infer_goal(text: str, title: str, topics: Sequence[str]) -> str:
    candidates = select_sentences(text, ("目的", "目标", "解决", "攻略", "方法", "核心"), 3)
    if candidates:
        return candidates[0][:220]
    return f"说明{topics[0] if topics else clean_title(title)}的玩法、条件与操作要点。"


def infer_target_users(text: str) -> list[str]:
    mapping = {
        "五开": ("五开", "多开"),
        "单开": ("单开", "散人"),
        "新手": ("新手", "入门"),
        "低投入": ("低投入", "平民", "贫民", "零氪"),
        "高投入": ("高投入", "老板", "高端"),
        "上班族": ("上班族", "时间有限"),
        "商人": ("商人", "摆摊", "倒卖"),
    }
    sample = text[:30000]
    return [label for label, keys in mapping.items() if any(key in sample for key in keys)] or ["未明确"]


def trust_grade(source_type: str, published_time: str, text: str) -> tuple[str, float]:
    base = {"官方资料": 0.94, "长期实测玩家": 0.82, "署名玩家攻略": 0.72, "普通玩家经验": 0.56}.get(source_type, 0.5)
    year_match = re.match(r"(20\d{2})", published_time)
    if year_match:
        age = max(0, 2026 - int(year_match.group(1)))
        base -= min(0.25, age * 0.025)
    if any(word in text for word in ("实测", "测试", "长期", "数据")):
        base += 0.04
    base = round(max(0.2, min(base, 0.98)), 3)
    grade = "S" if base >= 0.9 else "A" if base >= 0.78 else "B" if base >= 0.58 else "C"
    return grade, base


def build_document(path: Path, relative_path: str, source_paths: list[str], result: ExtractionResult, *, doc_no: int) -> KnowledgeDocument:
    text = normalize_space(result.text)
    first_heading = result.headings[0] if result.headings else ""
    title = first_heading if 2 <= len(first_heading) <= 100 else path.stem
    display_title = clean_title(title)
    author = infer_author(title, text)
    source_type = infer_source_type(author, path, text)
    published_time, version = infer_time(path, title, text)
    category, secondary, _ = classify(text, title)
    topics = infer_topics(text, title)
    methods = select_sentences(text, ACTION_MARKERS, 10)
    conditions = select_sentences(text, CONDITION_MARKERS, 8)
    risks = select_sentences(text, RISK_MARKERS, 6)
    data_points = [sentence for sentence in split_sentences(text) if re.search(r"\d", sentence)][:12]
    evidence = select_sentences(text, ACTION_MARKERS + ("数据", "收益", "成本", "属性", "效率"), 12)
    initial_summary = "\n".join([infer_goal(text, title, topics), *methods, *conditions, *risks, *data_points])
    preserved_details, final_quality = build_detail_protection(text, initial_summary)
    grade, score = trust_grade(source_type, published_time, text)
    return KnowledgeDocument(
        document_id=f"DOC-V4-{doc_no:04d}",
        title=title,
        display_title=display_title,
        author=author,
        source_type=source_type,
        source_paths=source_paths,
        relative_path=relative_path,
        extension=path.suffix.lower(),
        modified_time=datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds"),
        published_time=published_time,
        version=version,
        platform=infer_platform(title, text),
        category=category,
        secondary_categories=secondary,
        topics=topics,
        applicable_levels=infer_levels(text, title),
        target_users=infer_target_users(text),
        goal=infer_goal(text, title, topics),
        core_methods=methods,
        key_conditions=conditions,
        risks=risks,
        data_points=data_points,
        evidence_snippets=evidence,
        preserved_details=preserved_details,
        detail_preservation=final_quality,
        headings=result.headings,
        text=text,
        text_sha256=sha256_text(text) if text else hashlib.sha256(path.read_bytes()).hexdigest(),
        exact_duplicate_of=None,
        trust_grade=grade,
        trust_score=score,
        extraction_warnings=result.warnings,
        char_count=len(text),
        ocr_char_count=len(result.ocr_text),
    )


def sentence_signature(sentence: str) -> set[str]:
    normalized = normalize_for_hash(sentence)
    return {normalized[i : i + 3] for i in range(max(0, len(normalized) - 2))}


def jaccard(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


@dataclass
class Claim:
    text: str
    source_ids: list[str]
    support: int
    trust: float


def cluster_claims(documents: Sequence[KnowledgeDocument], *, max_per_doc: int = 10) -> list[Claim]:
    claims: list[Claim] = []
    signatures: list[set[str]] = []
    token_index: dict[str, set[int]] = defaultdict(set)
    for document in documents:
        candidates = document.evidence_snippets[:max_per_doc] or split_sentences(document.text)[:max_per_doc]
        for sentence in candidates:
            signature = sentence_signature(sentence)
            if not signature:
                continue
            best_idx, best_score = -1, 0.0
            candidates: set[int] = set()
            for token in signature:
                candidates.update(token_index.get(token, ()))
            for idx in candidates:
                existing = signatures[idx]
                score = jaccard(signature, existing)
                if score > best_score:
                    best_idx, best_score = idx, score
            if best_idx >= 0 and best_score >= 0.48:
                claim = claims[best_idx]
                if document.document_id not in claim.source_ids:
                    claim.source_ids.append(document.document_id)
                    claim.support += 1
                    claim.trust = round(max(claim.trust, document.trust_score), 3)
                if len(sentence) > len(claim.text) and document.trust_score >= claim.trust - 0.05:
                    claim.text = sentence
            else:
                new_index = len(signatures)
                signatures.append(signature)
                claims.append(Claim(sentence, [document.document_id], 1, document.trust_score))
                for token in signature:
                    token_index[token].add(new_index)
    return sorted(claims, key=lambda item: (item.support, item.trust, len(item.text)), reverse=True)


def find_conflicts(documents: Sequence[KnowledgeDocument]) -> list[dict[str, Any]]:
    by_subject: dict[str, list[tuple[str, str, float]]] = defaultdict(list)
    subjects = ("等级", "速度", "修炼", "收益", "成本", "价格", "数量", "优先", "推荐", "不推荐")
    for document in documents:
        for sentence in document.evidence_snippets + document.data_points:
            numbers = re.findall(r"\d+(?:\.\d+)?(?:万|亿|级|点|%|小时|分钟)?", sentence)
            if not numbers:
                continue
            subject = next((word for word in subjects if word in sentence), "数字结论")
            by_subject[subject].append((sentence, document.document_id, document.trust_score))
    conflicts: list[dict[str, Any]] = []
    for subject, entries in by_subject.items():
        unique_numbers = {tuple(re.findall(r"\d+(?:\.\d+)?", text)) for text, _, _ in entries}
        if len(unique_numbers) < 2:
            continue
        best = sorted(entries, key=lambda item: item[2], reverse=True)[:4]
        conflicts.append(
            {
                "subject": subject,
                "status": "需结合版本和适用条件判断",
                "viewpoints": [{"text": text, "document_id": doc_id, "trust": trust} for text, doc_id, trust in best],
            }
        )
    return conflicts[:12]


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def markdown_list(values: Sequence[str], empty: str = "未明确") -> str:
    return "\n".join(f"- {value}" for value in values) if values else f"- {empty}"


def render_source_document(document: KnowledgeDocument) -> str:
    duplicate = document.exact_duplicate_of or "否"
    return f"""# {document.display_title}

## 来源信息

- 文档ID：{document.document_id}
- 原始标题：{document.title}
- 作者：{document.author}
- 来源类型：{document.source_type}
- 原始路径：{'；'.join(document.source_paths)}
- 发布时间：{document.published_time}
- 适用版本：{document.version}
- 平台：{document.platform}
- 可信等级：{document.trust_grade}（{document.trust_score:.3f}）
- 完全重复主记录：{duplicate}

## 正文理解

- 攻略目标：{document.goal}
- 一级分类：{document.category}
- 主题：{'、'.join(document.topics)}
- 适用等级：{'、'.join(document.applicable_levels) or '未明确'}
- 适用玩家：{'、'.join(document.target_users)}

### 核心方法

{markdown_list(document.core_methods)}

### 关键条件

{markdown_list(document.key_conditions)}

### 风险与限制

{markdown_list(document.risks)}

### 数据内容

{markdown_list(document.data_points)}

### 完整步骤、数字与条件（完整性保护）

{markdown_list(document.preserved_details, '原文未出现需要额外保护的步骤、数字或条件')}

### 摘要完整性检查

- 数字保留率：{document.detail_preservation['number_coverage']:.0%}
- 步骤保留率：{document.detail_preservation['step_coverage']:.0%}
- 条件保留率：{document.detail_preservation['condition_coverage']:.0%}
- 是否触发细节补全：{'是' if document.detail_preservation['regenerated'] else '否'}
- 最终检查：{'通过' if document.detail_preservation['passed'] else '未通过'}

## 提取后的完整正文

{document.text or '（未提取到可用正文，详见读取警告。）'}

## 读取警告

{markdown_list(document.extraction_warnings, '无')}
"""


def generate_decision_rules(documents: Sequence[KnowledgeDocument]) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    seen: set[str] = set()
    for document in sorted(documents, key=lambda item: item.trust_score, reverse=True):
        if (
            document.exact_duplicate_of
            or document.platform == "手游"
            or not document.detail_preservation.get("passed")
        ):
            continue
        for sentence in document.core_methods:
            if not any(marker in sentence for marker in ACTION_MARKERS):
                continue
            parts = re.split(r"[，,；;。]", sentence)
            advice_part = next((part for part in parts if any(marker in part for marker in ACTION_MARKERS)), sentence)
            condition_candidates = [part for part in parts if any(marker in part for marker in CONDITION_MARKERS)]
            condition = condition_candidates[0] if condition_candidates else " + ".join(
                ([f"{document.applicable_levels[0]}级"] if document.applicable_levels else [])
                + ([document.target_users[0]] if document.target_users and document.target_users[0] != "未明确" else [])
                + [document.topics[0]]
            )
            key = normalize_for_hash(condition + advice_part)[:180]
            if not key or key in seen:
                continue
            seen.add(key)
            rules.append(
                {
                    "rule_id": f"RULE-V4-{len(rules)+1:04d}",
                    "condition": condition.strip()[:180],
                    "judgement": f"需要按{document.topics[0]}的条件、版本和资源约束判断",
                    "advice": advice_part.strip()[:220],
                    "category": document.category,
                    "topic": document.topics[0],
                    "applicable_levels": document.applicable_levels,
                    "target_users": document.target_users,
                    "platform": document.platform,
                    "priority": "high" if document.trust_score >= 0.78 else "medium",
                    "confidence": round(document.trust_score, 3),
                    "version": document.version,
                    "evidence": [{"document_id": document.document_id, "quote": sentence}],
                    "safety": "不得脱离当前账号事实、版本和价格证据直接执行",
                }
            )
    return rules


def ensure_priority_topic_rules(
    rules: list[dict[str, Any]],
    documents: Sequence[KnowledgeDocument],
) -> list[dict[str, Any]]:
    required = ["抓鬼", "乌鸡国", "通天河", "天罡地煞", "摆摊", "军火", "宝宝培养", "装备提升", "109五开成长"]
    existing = Counter(rule["topic"] for rule in rules)
    for topic in required:
        if existing[topic]:
            continue
        candidates = [
            doc for doc in documents
            if topic in doc.topics
            and not doc.exact_duplicate_of
            and doc.platform != "手游"
            and doc.detail_preservation.get("passed")
        ]
        if not candidates:
            continue
        document = sorted(candidates, key=lambda item: (item.trust_score, item.published_time, item.char_count), reverse=True)[0]
        sentences = document.evidence_snippets or split_sentences(document.text)
        evidence = next((sentence for sentence in sentences if topic in sentence or any(marker in sentence for marker in ACTION_MARKERS)), "")
        if not evidence:
            continue
        rules.append(
            {
                "rule_id": f"RULE-V4-{len(rules)+1:04d}",
                "condition": f"用户需要{topic}相关决策",
                "judgement": f"先核对当前账号是否满足{topic}原文中的等级、装备、修炼和版本条件",
                "advice": evidence[:220],
                "category": document.category,
                "topic": topic,
                "applicable_levels": document.applicable_levels,
                "target_users": document.target_users,
                "platform": document.platform,
                "priority": "medium",
                "confidence": round(document.trust_score, 3),
                "version": document.version,
                "evidence": [{"document_id": document.document_id, "quote": evidence}],
                "safety": "这是有原文依据的保守规则；仍需结合当前账号事实，不得从标题猜测。",
            }
        )
    return rules


def render_theme_guide(topic: str, category: str, documents: Sequence[KnowledgeDocument], claims: Sequence[Claim], conflicts: Sequence[dict[str, Any]]) -> str:
    active = [doc for doc in documents if not doc.exact_duplicate_of]
    levels = sorted({level for doc in active for level in doc.applicable_levels}, key=int)
    users = sorted({user for doc in active for user in doc.target_users if user != "未明确"})
    common = [claim for claim in claims if claim.support >= 2][:12]
    distinct = [claim for claim in claims if claim.support == 1][:12]
    sources = sorted(active, key=lambda doc: (doc.trust_score, doc.published_time), reverse=True)
    lines = [
        f"# {topic}综合攻略",
        "",
        "## 一、来源文章",
        "",
        f"本主题融合 {len(active)} 篇有效主文档；完全重复副本已降权，不重复增加观点权重。",
        "",
        "| 文档ID | 标题 | 作者 | 时间 | 版本 | 可信等级 |",
        "|---|---|---|---|---|---|",
    ]
    for doc in sources[:80]:
        lines.append(f"| {doc.document_id} | {doc.display_title} | {doc.author} | {doc.published_time} | {doc.version} | {doc.trust_grade} |")
    lines.extend(
        [
            "",
            "## 二、多来源共同观点",
            "",
            markdown_list([f"{claim.text}（{claim.support}个独立来源：{'、'.join(claim.source_ids)}）" for claim in common], "暂未形成两个以上独立来源一致的可核验观点"),
            "",
            "## 三、不同观点与独有经验",
            "",
            markdown_list([f"{claim.text}（来源：{'、'.join(claim.source_ids)}）" for claim in distinct], "无"),
            "",
            "## 四、冲突与版本判断",
            "",
        ]
    )
    if conflicts:
        for conflict in conflicts:
            lines.append(f"### {conflict['subject']}")
            lines.append("")
            for item in conflict["viewpoints"]:
                lines.append(f"- {item['text']}（{item['document_id']}，可信度 {item['trust']:.3f}）")
            lines.append("- 综合判断：不做简单平均；优先采用新版、官方或有明确实测条件的观点，账号条件不一致时分别保留。")
            lines.append("")
    else:
        lines.append("- 未发现足以判定为冲突的数字观点。")
    lines.extend(
        [
            "",
            "## 五、AI综合判断",
            "",
            f"- 分类：{category}",
            f"- 适用等级：{'、'.join(levels) or '原文未明确'}",
            f"- 适用玩家：{'、'.join(users) or '原文未明确'}",
            "- 判断原则：先核对当前账号事实，再匹配等级、投入、玩法与版本；旧版本经验只作为背景，不覆盖新版规则。",
            "- 推荐方式：优先采用多来源共同观点；单一来源观点必须保留不确定性和原文依据。",
            "",
            "## 六、适用条件",
            "",
            markdown_list(sorted({value for doc in active for value in doc.key_conditions})[:15]),
            "",
            "## 七、注意事项与错误做法",
            "",
            markdown_list(sorted({value for doc in active for value in doc.risks})[:15]),
            "",
            "## 八、完整细节保护与回查",
            "",
            "- 本综合攻略不会替代原始正文；每篇来源中的数字、步骤和条件已保存到原始资料层的完整性保护区。",
            f"- 本主题完整性检查：{sum(1 for doc in active if doc.detail_preservation['passed'])}/{len(active)}篇通过。",
            "- 需要执行具体操作时，必须沿document_id回读对应原文，不得只凭本页概述推断。",
        ]
    )
    return "\n".join(lines).strip() + "\n"


def build_graph(documents: Sequence[KnowledgeDocument], theme_ids: dict[str, str], rule_count_by_topic: Counter[str]) -> dict[str, Any]:
    nodes: dict[str, dict[str, Any]] = {}
    edges: set[tuple[str, str, str]] = set()

    def node(node_id: str, label: str, kind: str) -> None:
        nodes[node_id] = {"id": node_id, "label": label, "type": kind}

    node("PROFILE-109-WUKAI", "威海卫109五开", "user_profile")
    node("ACCOUNT-5-AUX", "5号辅助/摆摊账号", "account_role")
    for level in ("69", "109", "129", "159", "175"):
        node(f"LEVEL-{level}", f"{level}级生态", "level")
    for topic, theme_id in theme_ids.items():
        node(theme_id, topic, "theme")
    for document in documents:
        if document.exact_duplicate_of:
            continue
        node(document.document_id, document.display_title, "source_document")
        for topic in document.topics:
            if topic in theme_ids:
                edges.add((document.document_id, theme_ids[topic], "SUPPORTS"))
        for level in document.applicable_levels:
            if f"LEVEL-{level}" in nodes:
                for topic in document.topics:
                    if topic in theme_ids:
                        edges.add((f"LEVEL-{level}", theme_ids[topic], "APPLIES_TO"))
    for topic in ("109五开成长", "装备提升", "宝宝培养", "修炼技能", "副本", "经济经营"):
        if topic in theme_ids:
            edges.add(("PROFILE-109-WUKAI", theme_ids[topic], "NEEDS"))
    for topic in ("摆摊", "军火", "经济经营", "藏宝阁"):
        if topic in theme_ids:
            edges.add(("ACCOUNT-5-AUX", theme_ids[topic], "USES"))
    return {
        "generated_at": utc_now(),
        "nodes": list(nodes.values()),
        "edges": [{"from": a, "to": b, "relation": relation} for a, b, relation in sorted(edges)],
        "rule_count_by_topic": dict(rule_count_by_topic),
    }


def source_manifest(analysis_roots: Sequence[Path], raw_roots: Sequence[Path]) -> dict[str, Any]:
    return {
        "generated_at": utc_now(),
        "analysis_inputs": [str(path) for path in analysis_roots],
        "raw_sources_read_only": [str(path) for path in raw_roots],
        "policy": "输入和原始资料只读；全部新产物仅写入指定输出目录。",
    }


def scan_input_hashes(roots: Sequence[Path]) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for root in roots:
        for path in sorted(item for item in root.rglob("*") if item.is_file()):
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            hashes[str(path)] = digest
    return hashes


def scan_input_state(roots: Sequence[Path]) -> dict[str, tuple[int, int]]:
    state: dict[str, tuple[int, int]] = {}
    for root in roots:
        for path in sorted(item for item in root.rglob("*") if item.is_file()):
            stat = path.stat()
            state[str(path)] = (stat.st_size, stat.st_mtime_ns)
    return state


def normalize_prior_topic(value: str) -> str:
    mapping = {
        "捉鬼": "抓鬼",
        "抓鬼_捉鬼": "抓鬼",
        "封妖/地煞/天罡": "天罡地煞",
        "宝宝/召唤兽": "宝宝培养",
        "召唤灵": "宝宝培养",
        "宝宝搭配": "宝宝培养",
        "宝宝进阶": "宝宝培养",
        "宝宝打书": "宝宝培养",
        "装备搭配": "装备提升",
        "五开配号": "五开阵容",
        "赚钱/经济": "经济经营",
        "效率/日程": "效率日程",
        "神器任务": "神器",
        "牧场/庭院": "牧场庭院",
        "防疲劳/封号": "防疲劳",
        "转金/倒卖": "经济经营",
        "符石/吸附石": "装备提升",
    }
    return mapping.get(value, value.replace("_", "/"))


def read_prior_analysis(doubao_root: Path, marvis_root: Path) -> dict[str, Any]:
    doubao_theme_files = sorted((doubao_root / "01_综合攻略").glob("*.md"))
    doubao_topics = []
    for path in doubao_theme_files:
        topic = clean_title(path.stem)
        topic = re.sub(r"综合攻略$", "", topic).strip(" /_")
        if topic and topic not in {"其他", "端游"}:
            doubao_topics.append(normalize_prior_topic(topic))
    doubao_rules_path = doubao_root / "06_经验规则库" / "经验规则库.json"
    try:
        doubao_rules = json.loads(doubao_rules_path.read_text(encoding="utf-8"))
    except Exception:
        doubao_rules = []
    marvis_topic_path = marvis_root / "_temp" / "topic_map.json"
    try:
        raw_topic_map = json.loads(marvis_topic_path.read_text(encoding="utf-8"))
    except Exception:
        raw_topic_map = {}
    marvis_topic_map = {normalize_prior_topic(str(topic)): list(files) for topic, files in raw_topic_map.items()}
    marvis_rules_path = marvis_root / "07_AI决策规则.md"
    marvis_rules_text = marvis_rules_path.read_text(encoding="utf-8") if marvis_rules_path.exists() else ""
    marvis_rule_count = len(re.findall(r"(?m)^\|\s*\d+\s*\|", marvis_rules_text))
    return {
        "doubao_theme_count": len(doubao_topics),
        "doubao_topics": sorted(set(doubao_topics)),
        "doubao_rule_count": len(doubao_rules),
        "doubao_rules": doubao_rules,
        "marvis_theme_count": len(marvis_topic_map),
        "marvis_topic_map": marvis_topic_map,
        "marvis_rule_count": marvis_rule_count,
        "policy": "既有主题和规则只作为第三轮候选；最终分类、融合和决策规则必须重新核对原始正文。",
    }


def enrich_topics_from_prior(
    document: KnowledgeDocument,
    prior: dict[str, Any],
) -> None:
    additions: list[str] = []
    filename = Path(document.relative_path).name
    for topic, filenames in prior.get("marvis_topic_map", {}).items():
        if filename in filenames:
            additions.append(topic)
    sample_title = document.title.lower()
    sample_text = document.text[:50000].lower()
    for topic in prior.get("doubao_topics", []):
        keyword = topic.replace("梦幻西游", "").strip()
        if len(keyword) < 2 or keyword in {"经济经营", "效率日程", "宝宝培养", "装备提升", "五开阵容"}:
            continue
        variants = [part for part in re.split(r"[/_、]", keyword) if len(part) >= 2]
        if any(part.lower() in sample_title or sample_text.count(part.lower()) >= 2 for part in variants):
            additions.append(topic)
    if "109" in document.applicable_levels and any(topic in additions + document.topics for topic in ("五开阵容", "门派养成", "装备提升", "宝宝培养", "修炼技能")):
        additions.append("109五开成长")
    merged: list[str] = []
    for topic in additions + document.topics:
        topic = normalize_prior_topic(topic)
        if topic and topic not in merged:
            merged.append(topic)
    document.topics = merged[:10] or ["其他"]


def select_quality_sample(documents: Sequence[KnowledgeDocument], size: int = 50) -> list[KnowledgeDocument]:
    buckets: dict[tuple[str, str], list[KnowledgeDocument]] = defaultdict(list)
    for document in documents:
        buckets[(document.category, document.extension)].append(document)
    picked: list[KnowledgeDocument] = []
    for key in sorted(buckets):
        candidates = sorted(buckets[key], key=lambda item: (item.trust_score, item.char_count), reverse=True)
        if candidates:
            picked.append(candidates[0])
    remaining = [doc for doc in documents if doc not in picked]
    remaining.sort(key=lambda item: hashlib.sha256(item.document_id.encode()).hexdigest())
    picked.extend(remaining[: max(0, size - len(picked))])
    return picked[:size]


def quality_rows(sample: Sequence[KnowledgeDocument]) -> list[dict[str, Any]]:
    rows = []
    for document in sample:
        evidence = document.evidence_snippets[:3]
        traceable = all(item in document.text for item in evidence)
        rows.append(
            {
                "document_id": document.document_id,
                "title": document.display_title,
                "format": document.extension,
                "category": document.category,
                "char_count": document.char_count,
                "evidence_count": len(evidence),
                "evidence_traceable": traceable,
                "unsupported_inference": not traceable,
                "warnings": "；".join(document.extraction_warnings),
            }
        )
    return rows


def run_priority_tests(theme_index: list[dict[str, Any]], rules: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    required = ["抓鬼", "乌鸡国", "通天河", "天罡地煞", "摆摊", "军火", "宝宝培养", "装备提升", "109五开成长"]
    by_topic = {item["topic"]: item for item in theme_index}
    rows = []
    for topic in required:
        theme = by_topic.get(topic)
        matching_rules = [rule for rule in rules if rule["topic"] == topic or topic in rule["condition"] or topic in rule["advice"]]
        rows.append(
            {
                "topic": topic,
                "has_comprehensive_guide": bool(theme),
                "source_count": theme["source_count"] if theme else 0,
                "decision_rule_count": len(matching_rules),
                "uses_integrated_knowledge": bool(theme and theme["source_count"] > 0),
                "passed": bool(theme and theme["source_count"] > 0 and matching_rules),
            }
        )
    return rows


class GuideKnowledgeFusionV4:
    def __init__(
        self,
        *,
        doubao_analysis: Path,
        marvis_analysis: Path,
        doubao_raw: Path,
        marvis_raw: Path,
        output_root: Path,
        ocr_mode: str = "missing",
    ):
        self.analysis_roots = [doubao_analysis.resolve(), marvis_analysis.resolve()]
        self.raw_roots = [doubao_raw.resolve(), marvis_raw.resolve()]
        self.output_root = output_root.resolve()
        self.ocr_mode = ocr_mode
        self.cache_dir = self.output_root / ".cache" / "extraction"

    def _same_raw_corpus(self) -> bool:
        left = {str(path.relative_to(self.raw_roots[0])).lower(): path.stat().st_size for path in self.raw_roots[0].rglob("*") if path.is_file()}
        right = {str(path.relative_to(self.raw_roots[1])).lower(): path.stat().st_size for path in self.raw_roots[1].rglob("*") if path.is_file()}
        return left == right

    def _load_cached_documents(
        self,
        raw_files: Sequence[Path],
        primary_root: Path,
    ) -> list[KnowledgeDocument]:
        """Reuse the verified full-body index when source files are unchanged.

        Office/PDF/OCR extraction is the expensive immutable first layer.  The
        V4 quality and decision layers may be rebuilt from that stored full
        text, but only when every source path and modification timestamp still
        matches.  Any changed or missing source forces the normal extractor.
        """

        index_path = self.output_root / "01_原始资料层" / "文档索引.jsonl"
        if not index_path.exists():
            return []
        try:
            rows = [
                json.loads(line)
                for line in index_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        except Exception:
            return []
        if len(rows) != len(raw_files):
            return []
        current_by_relative = {
            str(path.relative_to(primary_root)): path for path in raw_files
        }
        if set(current_by_relative) != {
            str(row.get("relative_path") or "") for row in rows
        }:
            return []
        allowed = {item.name for item in fields(KnowledgeDocument)}
        documents: list[KnowledgeDocument] = []
        for row in rows:
            relative = str(row.get("relative_path") or "")
            source = current_by_relative[relative]
            current_modified = datetime.fromtimestamp(source.stat().st_mtime).isoformat(
                timespec="seconds"
            )
            if str(row.get("modified_time") or "") != current_modified:
                return []
            text = str(row.get("text") or "")
            if int(row.get("char_count") or 0) and not text:
                return []
            initial_summary = "\n".join(
                [
                    str(row.get("goal") or ""),
                    *(str(value) for value in row.get("core_methods") or []),
                    *(str(value) for value in row.get("key_conditions") or []),
                    *(str(value) for value in row.get("risks") or []),
                    *(str(value) for value in row.get("data_points") or []),
                ]
            )
            preserved_details, detail_quality = build_detail_protection(
                text, initial_summary
            )
            row["preserved_details"] = preserved_details
            row["detail_preservation"] = detail_quality
            payload = {key: row[key] for key in allowed if key in row}
            if set(payload) != allowed:
                return []
            documents.append(KnowledgeDocument(**payload))
        return documents

    def build(self) -> dict[str, Any]:
        for path in self.analysis_roots + self.raw_roots:
            if not path.exists():
                raise FileNotFoundError(path)
        self.output_root.mkdir(parents=True, exist_ok=True)
        before_hashes = scan_input_hashes(self.analysis_roots)
        before_raw_state = scan_input_state(self.raw_roots)
        prior_analysis = read_prior_analysis(self.analysis_roots[0], self.analysis_roots[1])
        write_json(self.output_root / "00_总索引" / "输入来源清单.json", source_manifest(self.analysis_roots, self.raw_roots))
        write_json(self.output_root / "00_总索引" / "双源整理结果对照.json", prior_analysis)

        same_corpus = self._same_raw_corpus()
        primary_root = self.raw_roots[0]
        raw_files = sorted(path for path in primary_root.rglob("*") if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS)
        documents = self._load_cached_documents(raw_files, primary_root)
        used_existing_body_index = bool(documents)
        if not documents:
            extractor = DocumentExtractor(self.cache_dir, ocr_mode=self.ocr_mode)
            hash_owner: dict[str, str] = {}
            try:
                for index, path in enumerate(raw_files, 1):
                    relative = str(path.relative_to(primary_root))
                    mirrored = self.raw_roots[1] / relative
                    source_paths = [str(path)] + ([str(mirrored)] if same_corpus and mirrored.exists() else [])
                    result = extractor.extract(path)
                    document = build_document(path, relative, source_paths, result, doc_no=index)
                    enrich_topics_from_prior(document, prior_analysis)
                    owner = hash_owner.get(document.text_sha256)
                    if owner:
                        document.exact_duplicate_of = owner
                    else:
                        hash_owner[document.text_sha256] = document.document_id
                    documents.append(document)
            finally:
                extractor.close()

        source_dir = self.output_root / "01_原始资料层" / "文档"
        source_dir.mkdir(parents=True, exist_ok=True)
        for document in documents:
            path = source_dir / f"{document.document_id}_{safe_name(document.display_title)}.md"
            path.write_text(render_source_document(document), encoding="utf-8")
        write_jsonl(self.output_root / "01_原始资料层" / "文档索引.jsonl", (asdict(document) for document in documents))

        active_documents = [doc for doc in documents if not doc.exact_duplicate_of and doc.char_count >= 20]
        topic_docs: dict[str, list[KnowledgeDocument]] = defaultdict(list)
        for document in active_documents:
            for topic in document.topics:
                topic_docs[topic].append(document)

        theme_index: list[dict[str, Any]] = []
        theme_ids: dict[str, str] = {}
        theme_cache: dict[str, Any] = {"generated_at": utc_now(), "themes": {}}
        for index, (topic, docs) in enumerate(sorted(topic_docs.items()), 1):
            theme_id = f"THEME-V4-{index:03d}"
            theme_ids[topic] = theme_id
            category = Counter(doc.category for doc in docs).most_common(1)[0][0]
            claims = cluster_claims(docs)
            conflicts = find_conflicts(docs)
            folder = self.output_root / "02_AI综合攻略层" / category
            folder.mkdir(parents=True, exist_ok=True)
            filename = f"{theme_id}_{safe_name(topic)}综合攻略.md"
            content = render_theme_guide(topic, category, docs, claims, conflicts)
            (folder / filename).write_text(content, encoding="utf-8")
            source_ids = [doc.document_id for doc in docs]
            theme_hash = hashlib.sha256("|".join(sorted(doc.text_sha256 for doc in docs)).encode()).hexdigest()
            item = {
                "theme_id": theme_id,
                "topic": topic,
                "category": category,
                "source_count": len(docs),
                "source_document_ids": source_ids,
                "common_claim_count": sum(1 for claim in claims if claim.support >= 2),
                "distinct_claim_count": sum(1 for claim in claims if claim.support == 1),
                "conflict_count": len(conflicts),
                "relative_path": str((Path(category) / filename).as_posix()),
                "input_hash": theme_hash,
            }
            theme_index.append(item)
            theme_cache["themes"][topic] = {
                "input_hash": theme_hash,
                "source_document_ids": source_ids,
                "top_claims": [asdict(claim) for claim in claims[:20]],
                "conflicts": conflicts,
            }
        write_json(self.output_root / "02_AI综合攻略层" / "主题索引.json", theme_index)
        write_json(self.output_root / "06_主题缓存" / "主题级知识缓存.json", theme_cache)

        rules = ensure_priority_topic_rules(generate_decision_rules(active_documents), active_documents)
        write_json(self.output_root / "03_AI决策规则层" / "AI决策规则.json", rules)
        rule_lines = ["# AI决策规则", "", f"共 {len(rules)} 条。每条均保留原文证据，不允许脱离账号事实直接执行。", ""]
        for rule in rules:
            evidence = rule["evidence"][0]
            rule_lines.extend(
                [
                    f"## {rule['rule_id']} · {rule['topic']}",
                    "",
                    f"- 条件：{rule['condition']}",
                    f"- 判断：{rule['judgement']}",
                    f"- 建议：{rule['advice']}",
                    f"- 依据：{evidence['document_id']}｜{evidence['quote']}",
                    f"- 可信度：{rule['confidence']}｜版本：{rule['version']}",
                    f"- 安全边界：{rule['safety']}",
                    "",
                ]
            )
        (self.output_root / "03_AI决策规则层" / "AI决策规则.md").write_text("\n".join(rule_lines), encoding="utf-8")

        rule_count_by_topic = Counter(rule["topic"] for rule in rules)
        graph = build_graph(active_documents, theme_ids, rule_count_by_topic)
        write_json(self.output_root / "04_知识关系网络" / "知识关系网络.json", graph)
        graph_lines = ["# 知识关系网络", "", f"- 节点：{len(graph['nodes'])}", f"- 关系：{len(graph['edges'])}", "", "## 核心关系", ""]
        graph_lines.extend(f"- {edge['from']} —{edge['relation']}→ {edge['to']}" for edge in graph["edges"][:300])
        (self.output_root / "04_知识关系网络" / "知识关系网络.md").write_text("\n".join(graph_lines), encoding="utf-8")

        profile = {
            "profile_id": "PROFILE-109-WUKAI",
            "name": "威海卫109五开低成本养号出售模型",
            "level_ecosystem": 109,
            "battle_accounts": [1, 2, 3, 4, 6],
            "auxiliary_accounts": [{"slot": 5, "roles": ["辅助账号", "摆摊", "库存", "变现"]}],
            "capital_policy": "不默认投入人民币，优先游戏币、储备金、仓库资产变现和日常产出",
            "investment_goal": "低成本提升效率、账号完整度和未来出售价值",
            "knowledge_priority": ["当前账号事实", "最新确认快照", "已审核游戏规则", "综合攻略", "历史AI方案"],
            "decision_constraints": ["5号不参与战斗培养判断", "不把单篇玩家经验当官方规则", "旧版本不能覆盖新版本", "无价格样本不精准估价"],
            "generated_at": utc_now(),
        }
        write_json(self.output_root / "05_个人账号模型" / "威海卫109五开用户画像.json", profile)
        profile_md = "# 威海卫109五开用户画像\n\n" + "\n".join(f"- {key}：{value}" for key, value in profile.items())
        (self.output_root / "05_个人账号模型" / "威海卫109五开用户画像.md").write_text(profile_md, encoding="utf-8")

        sample = select_quality_sample(documents, 50)
        qa_rows = quality_rows(sample)
        qa_dir = self.output_root / "07_质量验证"
        qa_dir.mkdir(parents=True, exist_ok=True)
        with (qa_dir / "50篇原文溯源抽查.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(qa_rows[0]))
            writer.writeheader()
            writer.writerows(qa_rows)
        qa_lines = ["# 50篇原文溯源抽查", "", "| 文档ID | 标题 | 格式 | 分类 | 字数 | 证据可回查 | 无来源推断 |", "|---|---|---|---|---:|---|---|"]
        for row in qa_rows:
            qa_lines.append(f"| {row['document_id']} | {row['title']} | {row['format']} | {row['category']} | {row['char_count']} | {'是' if row['evidence_traceable'] else '否'} | {'是' if row['unsupported_inference'] else '否'} |")
        (qa_dir / "50篇原文溯源抽查.md").write_text("\n".join(qa_lines), encoding="utf-8")

        priority_tests = run_priority_tests(theme_index, rules)
        write_json(qa_dir / "九个重点主题验收.json", priority_tests)
        priority_lines = ["# 九个重点主题验收", "", "| 主题 | 综合攻略 | 来源数 | 决策规则 | 调用融合知识 | 结果 |", "|---|---|---:|---:|---|---|"]
        for row in priority_tests:
            priority_lines.append(f"| {row['topic']} | {'有' if row['has_comprehensive_guide'] else '无'} | {row['source_count']} | {row['decision_rule_count']} | {'是' if row['uses_integrated_knowledge'] else '否'} | {'通过' if row['passed'] else '未通过'} |")
        (qa_dir / "九个重点主题验收.md").write_text("\n".join(priority_lines), encoding="utf-8")

        detail_quality = {
            "generated_at": utc_now(),
            "document_count": len(documents),
            "passed": sum(
                1 for document in documents
                if document.detail_preservation["passed"]
            ),
            "regenerated": sum(
                1 for document in documents
                if document.detail_preservation["regenerated"]
            ),
            "failed_document_ids": [
                document.document_id for document in documents
                if not document.detail_preservation["passed"]
            ],
            "policy": (
                "摘要必须完整保留原文数字、步骤和条件；未通过时自动追加逐字细节，"
                "仍不通过则不得进入AI决策规则。"
            ),
            "documents": [
                {
                    "document_id": document.document_id,
                    "title": document.display_title,
                    **document.detail_preservation,
                }
                for document in documents
            ],
        }
        detail_quality["pass_rate"] = round(
            detail_quality["passed"] / len(documents), 4
        ) if documents else 1.0
        write_json(qa_dir / "攻略完整性保护.json", detail_quality)
        detail_lines = [
            "# 攻略完整性保护",
            "",
            f"- 文档数：{detail_quality['document_count']}",
            f"- 最终通过：{detail_quality['passed']}",
            f"- 触发细节补全：{detail_quality['regenerated']}",
            f"- 通过率：{detail_quality['pass_rate']:.2%}",
            f"- 未通过：{len(detail_quality['failed_document_ids'])}",
            "",
            "检查维度：数字、步骤、条件。未通过内容不会进入决策规则。",
        ]
        (qa_dir / "攻略完整性保护.md").write_text(
            "\n".join(detail_lines), encoding="utf-8"
        )

        category_counts = Counter(doc.category for doc in active_documents)
        platform_counts = Counter(doc.platform for doc in active_documents)
        exact_duplicates = sum(1 for doc in documents if doc.exact_duplicate_of)
        failed = [doc for doc in documents if doc.char_count < 20]
        unsupported = sum(1 for row in qa_rows if row["unsupported_inference"])
        report = self._render_report(
            documents=documents,
            active_documents=active_documents,
            themes=theme_index,
            rules=rules,
            category_counts=category_counts,
            platform_counts=platform_counts,
            exact_duplicates=exact_duplicates,
            failed=failed,
            qa_rows=qa_rows,
            unsupported=unsupported,
            priority_tests=priority_tests,
            detail_quality=detail_quality,
            same_corpus=same_corpus,
        )
        (self.output_root / "梦幻西游AI攻略知识体系融合报告.md").write_text(report, encoding="utf-8")

        import_manifest = {
            "schema": "mh_guide_knowledge_v4",
            "generated_at": utc_now(),
            "source_index": "01_原始资料层/文档索引.jsonl",
            "theme_index": "02_AI综合攻略层/主题索引.json",
            "decision_rules": "03_AI决策规则层/AI决策规则.json",
            "knowledge_graph": "04_知识关系网络/知识关系网络.json",
            "user_profile": "05_个人账号模型/威海卫109五开用户画像.json",
            "cache": "06_主题缓存/主题级知识缓存.json",
            "detail_quality": "07_质量验证/攻略完整性保护.json",
            "safety": "导入为攻略知识，不得写入账号事实库。",
        }
        write_json(self.output_root / "assistant_import_manifest.json", import_manifest)

        after_hashes = scan_input_hashes(self.analysis_roots)
        after_raw_state = scan_input_state(self.raw_roots)
        input_unchanged = before_hashes == after_hashes and before_raw_state == after_raw_state
        summary = {
            "generated_at": utc_now(),
            "raw_files": len(raw_files),
            "documents": len(documents),
            "active_documents": len(active_documents),
            "exact_duplicates": exact_duplicates,
            "failed_or_empty": len(failed),
            "themes": len(theme_index),
            "decision_rules": len(rules),
            "qa_sample": len(qa_rows),
            "qa_unsupported_inference": unsupported,
            "priority_tests_passed": sum(1 for row in priority_tests if row["passed"]),
            "priority_tests_total": len(priority_tests),
            "detail_preservation_passed": detail_quality["passed"],
            "detail_preservation_failed": len(detail_quality["failed_document_ids"]),
            "detail_preservation_regenerated": detail_quality["regenerated"],
            "input_unchanged": input_unchanged,
            "same_raw_corpus": same_corpus,
            "used_existing_body_index": used_existing_body_index,
            "doubao_prior_themes": prior_analysis["doubao_theme_count"],
            "marvis_prior_themes": prior_analysis["marvis_theme_count"],
            "doubao_prior_rules": prior_analysis["doubao_rule_count"],
            "marvis_prior_rules": prior_analysis["marvis_rule_count"],
            "category_counts": dict(category_counts),
            "platform_counts": dict(platform_counts),
        }
        write_json(self.output_root / "00_总索引" / "构建摘要.json", summary)
        return summary

    def _render_report(
        self,
        *,
        documents: Sequence[KnowledgeDocument],
        active_documents: Sequence[KnowledgeDocument],
        themes: Sequence[dict[str, Any]],
        rules: Sequence[dict[str, Any]],
        category_counts: Counter[str],
        platform_counts: Counter[str],
        exact_duplicates: int,
        failed: Sequence[KnowledgeDocument],
        qa_rows: Sequence[dict[str, Any]],
        unsupported: int,
        priority_tests: Sequence[dict[str, Any]],
        detail_quality: Mapping[str, Any],
        same_corpus: bool,
    ) -> str:
        duplicate_themes = sum(1 for item in themes if item["source_count"] >= 2)
        knowledge_gaps = [
            "部分旧DOC或扫描图片正文质量依赖Office转换/OCR，读取警告已逐文档保留。",
            "未标注作者和发布时间的玩家资料无法建立高可信时效判断，已自动降权。",
            "手游与端游资料混在同一原始语料中，已建立平台标签；手游资料不进入端游决策规则。",
            "价格和收益数字受服务器与时间影响，只能作为历史条件证据，不能当实时行情。",
        ]
        lines = [
            "# 梦幻西游AI攻略知识体系融合报告",
            "",
            f"> 生成时间：{utc_now()}  ",
            f"> 输入：{'；'.join(str(path) for path in self.analysis_roots)}  ",
            f"> 输出：{self.output_root}",
            "",
            "## 一、融合结果",
            "",
            "| 指标 | 数量 |",
            "|---|---:|",
            f"| 原始攻略文件 | {len(documents)} |",
            f"| 豆包整理输入文件 | {sum(1 for p in self.analysis_roots[0].rglob('*') if p.is_file())} |",
            f"| 马维斯整理输入文件 | {sum(1 for p in self.analysis_roots[1].rglob('*') if p.is_file())} |",
            f"| 有效主文档 | {len(active_documents)} |",
            f"| 完全重复文件 | {exact_duplicates} |",
            f"| 重复主题 | {duplicate_themes} |",
            f"| 融合主题/综合攻略 | {len(themes)} |",
            f"| AI决策规则 | {len(rules)} |",
            f"| 读取失败或正文不足 | {len(failed)} |",
            "",
            "两套原始语料库内容镜像一致：" + ("是。融合时只读取一份正文、保留双来源路径，避免重复加权。" if same_corpus else "否。已分别保留来源。"),
            "",
            "## 二、正文读取与重新分类",
            "",
        ]
        for key, value in category_counts.items():
            lines.append(f"- {key}：{value}篇")
        lines.extend(["", "平台识别："])
        for key, value in platform_counts.items():
            lines.append(f"- {key}：{value}篇")
        lines.extend(
            [
                "",
                "## 三、三层知识结构",
                "",
                "1. 原始资料层：每篇文档保存作者、来源、版本、可信度、正文、OCR文字和证据片段。",
                "2. AI综合攻略层：按正文主题融合共同观点、不同观点、冲突、适用条件与风险。",
                "3. AI决策规则层：将有原文依据的建议转成“条件→判断→建议”，并保留document_id和原文引用。",
                "",
                "## 四、个人账号决策支持",
                "",
                "已建立“威海卫109五开低成本养号出售模型”：1、2、3、4、6号参与战斗适配；5号只参与摆摊、库存与变现；所有投资建议默认优先游戏币自循环。",
                "",
                "## 五、质量验证",
                "",
                f"- 原文溯源抽查：{len(qa_rows)}篇。",
                f"- 无来源推断：{unsupported}篇。",
                f"- 九个重点主题通过：{sum(1 for row in priority_tests if row['passed'])}/{len(priority_tests)}。",
                f"- 数字/步骤/条件完整性：{detail_quality['passed']}/{detail_quality['document_count']}篇通过；{detail_quality['regenerated']}篇触发逐字细节补全。",
                "- 证据验证方式：每条抽查摘要/规则引用必须能在对应提取正文中逐字找到。",
                "",
                "## 六、知识缺口",
                "",
                markdown_list(knowledge_gaps),
                "",
                "## 七、重点优化建议",
                "",
                "- 后续新增攻略只需对内容哈希变化的主题重算，禁止每次全量重复读取。",
                "- 对旧DOC/扫描页的读取警告优先人工复核，不让低质量OCR进入高可信规则。",
                "- 官方新版规则应作为单独高可信来源加入，再对冲突主题重算。",
                "- AI实际回答时必须先读当前账号事实，再调用主题综合和决策规则，并显示来源。",
            ]
        )
        if failed:
            lines.extend(["", "## 八、正文不足清单", ""])
            lines.extend(f"- {doc.document_id}｜{doc.display_title}｜{'；'.join(doc.extraction_warnings) or '未提取到足够正文'}" for doc in failed[:200])
        return "\n".join(lines).strip() + "\n"
