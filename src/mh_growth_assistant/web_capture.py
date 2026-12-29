from __future__ import annotations

"""Unified WebView2 capture, preview and review-candidate pipeline.

Remote pages only contribute inert DOM metadata and browser screenshots.  This
module never receives an account repository and therefore cannot modify account
facts, assets, investments, prices or snapshots.
"""

import base64
import hashlib
import json
import mimetypes
import re
import shutil
import uuid
from difflib import SequenceMatcher
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import unquote_to_bytes, urlparse
from urllib.request import Request, build_opener

import numpy as np
from PIL import Image

from .knowledge_parsing import build_tags, classify_document, make_summary, normalize_content
from .runtime_database import RuntimeKnowledgeRepository
from .web_learning import _SafeRedirectHandler, _validate_public_url


CAPTURE_METHODS = {
    "PAGE_READ",
    "ELEMENT_READ",
    "REGION_READ",
    "PAGE_LONG_SCREENSHOT",
    "REGION_LONG_SCREENSHOT",
}
CONTENT_SCOPES = {"TEXT", "TEXT_IMAGES", "TEXT_IMAGES_TABLES", "FULL"}
MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_CAPTURE_IMAGES = 120
MAX_LONG_IMAGE_HEIGHT = 30_000

OFFICIAL_DOMAINS = {"xyq.163.com", "xyq.cbg.163.com"}


def content_source_profile(url: str, dom: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Classify one user-opened page without crawling the surrounding site."""
    domain = (urlparse(str(url or "")).hostname or "").casefold()
    dom = dict(dom or {})
    author = _clean(
        dom.get("author") or dom.get("creator") or dom.get("account_name")
        or dom.get("publisher") or "",
        200,
    )
    if domain in OFFICIAL_DOMAINS or domain.endswith(".xyq.163.com"):
        return {
            "adapter": "OFFICIAL_WEB_ARTICLE", "platform": "NETEASE_OFFICIAL",
            "source_type": "OFFICIAL", "default_trust_level": "S",
            "author": author or "梦幻西游电脑版官方",
        }
    if domain == "mp.weixin.qq.com" or domain.endswith(".weixin.qq.com"):
        return {
            "adapter": "WECHAT_ARTICLE", "platform": "WECHAT",
            "source_type": "CREATOR_EXPERIENCE", "default_trust_level": "B" if author else "C",
            "author": author or "未识别公众号",
        }
    if "toutiao.com" in domain:
        return {
            "adapter": "TOUTIAO_ARTICLE", "platform": "TOUTIAO",
            "source_type": "CREATOR_EXPERIENCE", "default_trust_level": "B" if author else "C",
            "author": author or "未识别头条作者",
        }
    return {
        "adapter": "GENERAL_WEB_ARTICLE", "platform": "GENERAL_WEB",
        "source_type": "GENERAL_WEB", "default_trust_level": "C",
        "author": author or "未署名作者",
    }


def classify_fact_and_opinion(text: str, *, source_type: str) -> dict[str, list[str]]:
    """Keep official facts, creator tests and subjective advice in separate layers."""
    result = {"official_facts": [], "measured_experience": [], "subjective_opinions": []}
    sentences = [
        row.strip() for row in re.split(r"(?<=[。！？!?；;])|\n+", str(text or ""))
        if len(row.strip()) >= 6
    ]
    for sentence in sentences[:300]:
        if re.search(r"官方|维护公告|更新公告|规则|调整为|技能效果", sentence):
            result["official_facts"].append(sentence[:500])
        elif re.search(r"实测|测试|统计|经过\d+|样本|我跑了|实际体验", sentence):
            result["measured_experience"].append(sentence[:500])
        elif re.search(r"我认为|个人认为|建议|推荐|感觉|最好|值得|不建议", sentence):
            result["subjective_opinions"].append(sentence[:500])
        elif source_type == "OFFICIAL":
            result["official_facts"].append(sentence[:500])
        else:
            result["measured_experience"].append(sentence[:500])
    return {key: values[:80] for key, values in result.items()}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def content_hash(value: str | bytes) -> str:
    raw = value if isinstance(value, bytes) else value.encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _clean(value: Any, limit: int = 100_000) -> str:
    text = re.sub(r"[ \t]+", " ", str(value or ""))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text[:limit]


def canonical_source_url(value: str) -> str:
    """Remove volatile share/tracking parameters while preserving article identity."""

    from urllib.parse import parse_qsl, urlencode, urlunparse

    url = str(value or "").strip()
    if not url:
        return ""
    parsed = urlparse(url)
    volatile = {
        "app", "category_new", "module_name", "share_did", "share_token", "share_uid",
        "timestamp", "tt_from", "upstream_biz", "utm_campaign", "utm_medium", "utm_source",
        "source", "wid", "from", "scene", "clicktime",
    }
    query = [(key, val) for key, val in parse_qsl(parsed.query, keep_blank_values=True) if key.casefold() not in volatile]
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, urlencode(query), ""))


def _slug(value: str, fallback: str = "web") -> str:
    result = re.sub(r"[^\w\u4e00-\u9fff.-]+", "-", str(value or ""), flags=re.UNICODE)
    return result.strip("-._")[:80] or fallback


def _image_extension(content_type: str, url: str) -> str:
    extension = mimetypes.guess_extension(str(content_type or "").split(";", 1)[0].strip())
    if extension in {".jpe", ".jpeg"}:
        return ".jpg"
    if extension:
        return extension
    suffix = Path(urlparse(url).path).suffix.lower()
    return suffix if suffix in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"} else ".bin"


def download_public_image(url: str) -> tuple[bytes, str]:
    """Download one public image with the same SSRF policy as webpage reading."""

    value = str(url or "").strip()
    if value.startswith("data:image/"):
        header, encoded = value.split(",", 1)
        content_type = header[5:].split(";", 1)[0]
        raw = base64.b64decode(encoded) if ";base64" in header else unquote_to_bytes(encoded)
        if len(raw) > MAX_IMAGE_BYTES:
            raise ValueError("网页图片超过单图安全上限")
        return raw, content_type
    safe_url = _validate_public_url(value)
    opener = build_opener(_SafeRedirectHandler())
    request = Request(
        safe_url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MHAccountAdvisor/1.2",
            "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
        },
    )
    with opener.open(request, timeout=20) as response:
        content_type = str(response.headers.get("Content-Type") or "application/octet-stream")
        raw = response.read(MAX_IMAGE_BYTES + 1)
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError("网页图片超过单图安全上限")
    return raw, content_type


def _best_visual_overlap(previous: Image.Image, current: Image.Image, maximum: int = 260) -> int:
    width = min(previous.width, current.width)
    max_overlap = min(maximum, previous.height // 2, current.height // 2)
    if width < 20 or max_overlap < 30:
        return 0
    sample_width = min(width, 720)
    x0 = max(0, (width - sample_width) // 2)
    left = np.asarray(previous.convert("L").crop((x0, previous.height - max_overlap, x0 + sample_width, previous.height)), dtype=np.int16)
    right = np.asarray(current.convert("L").crop((x0, 0, x0 + sample_width, max_overlap)), dtype=np.int16)
    best_overlap, best_score = 0, float("inf")
    for overlap in range(40, max_overlap + 1, 4):
        score = float(np.mean(np.abs(left[-overlap:] - right[:overlap])))
        if score < best_score:
            best_overlap, best_score = overlap, score
    return best_overlap if best_score <= 12.0 else 0


def stitch_viewport_images(
    image_paths: Sequence[Path],
    output_path: Path,
    *,
    scroll_positions: Sequence[int] | None = None,
    crop_box: Mapping[str, int] | None = None,
    maximum_height: int = MAX_LONG_IMAGE_HEIGHT,
    progress: Callable[[str, int], None] | None = None,
) -> list[Path]:
    """Stitch viewport captures using actual scroll deltas and visual overlap fallback.

    Oversized pages are split into numbered parts rather than allocating an
    unbounded bitmap.  The source images are opened read-only.
    """

    if not image_paths:
        raise ValueError("没有可拼接的网页截图")
    frames: list[Image.Image] = []
    for path in image_paths:
        image = Image.open(path).convert("RGB")
        if crop_box:
            left = max(0, int(crop_box.get("left") or 0))
            top = max(0, int(crop_box.get("top") or 0))
            width = max(1, int(crop_box.get("width") or image.width - left))
            height = max(1, int(crop_box.get("height") or image.height - top))
            image = image.crop((left, top, min(image.width, left + width), min(image.height, top + height)))
        frames.append(image)
    width = min(frame.width for frame in frames)
    frames = [frame.crop((0, 0, width, frame.height)) for frame in frames]
    pieces: list[Image.Image] = [frames[0]]
    total_height = frames[0].height
    for index, frame in enumerate(frames[1:], start=1):
        overlap = 0
        if scroll_positions and index < len(scroll_positions):
            delta = max(0, int(scroll_positions[index]) - int(scroll_positions[index - 1]))
            if delta:
                overlap = max(0, frame.height - min(frame.height, delta))
        if not overlap:
            overlap = _best_visual_overlap(frames[index - 1], frame)
        append = frame.crop((0, min(frame.height, overlap), width, frame.height))
        if append.height:
            pieces.append(append)
            total_height += append.height
        if progress:
            progress("正在智能去重拼接……", int(index * 100 / max(1, len(frames) - 1)))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_files: list[Path] = []
    current: list[Image.Image] = []
    current_height = 0
    part = 1

    def flush() -> None:
        nonlocal current, current_height, part
        if not current:
            return
        target = output_path if total_height <= maximum_height else output_path.with_name(
            f"{output_path.stem}_part{part:02d}{output_path.suffix}"
        )
        canvas = Image.new("RGB", (width, current_height), "white")
        y = 0
        for image in current:
            canvas.paste(image, (0, y))
            y += image.height
        canvas.save(target, format="PNG", optimize=True)
        output_files.append(target)
        current, current_height = [], 0
        part += 1

    for piece in pieces:
        remaining = piece
        while remaining.height:
            available = maximum_height - current_height
            if available <= 0:
                flush()
                available = maximum_height
            take = min(remaining.height, available)
            current.append(remaining.crop((0, 0, width, take)))
            current_height += take
            remaining = remaining.crop((0, take, width, remaining.height)) if take < remaining.height else remaining.crop((0, 0, 0, 0))
    flush()
    return output_files


def infer_knowledge_type(title: str, text: str) -> tuple[str, str, str]:
    combined = f"{title}\n{text}".casefold()
    if any(token in combined for token in ("维护公告", "版本更新", "门派调整", "技能调整")):
        return "VERSION_UPDATE", "GAME_RULE", "版本更新"
    if any(token in combined for token in ("召唤兽", "宝宝", "宠物")):
        return ("SKILL" if "技能" in combined else "PET"), "GAME_RULE", "召唤兽"
    if any(token in combined for token in ("装备", "武器", "衣服", "项链", "鞋子", "灵饰")):
        return "EQUIPMENT", "GAME_RULE", "装备规则"
    if any(token in combined for token in ("角色", "门派", "种族")):
        return "CHARACTER", "GAME_RULE", "角色门派"
    if any(token in combined for token in ("价格", "成交", "摆摊", "售价")):
        return "MARKET_REFERENCE", "PUBLIC", "市场参考"
    return "GUIDE", "GUIDE", classify_document(title, text)


def evidence_tags(title: str, text: str, category: str, *, official: bool) -> str:
    generated = [token for token in build_tags(title, text, category, "WEB").split("、") if token]
    evidence_tokens = (
        "召唤兽", "宝宝", "技能", "高级技能", "物理", "法术", "装备", "武器",
        "角色", "门派", "维护公告", "版本更新", "副本", "活动",
    )
    combined = f"{title}\n{text}"
    for token in evidence_tokens:
        if token in combined and token not in generated:
            generated.append(token)
    if official and "来源官方" not in generated:
        generated.append("来源官方")
    return "、".join(generated[:16])


def _document_sections(title: str, dom: Mapping[str, Any], text: str) -> list[dict[str, Any]]:
    """Create stable section boundaries without sentence-level fragmentation."""

    blocks = [dict(row) for row in dom.get("blocks") or [] if isinstance(row, Mapping)]
    headings = [dict(row) for row in dom.get("headings") or [] if isinstance(row, Mapping)]
    paragraphs = [_clean(row, 20_000) for row in dom.get("paragraphs") or [] if _clean(row, 20_000)]
    sections: list[dict[str, Any]] = []
    if blocks:
        current: dict[str, Any] | None = None
        for block in blocks:
            block_type = str(block.get("type") or "PARAGRAPH").upper()
            value = _clean(block.get("text"), 20_000)
            if not value:
                continue
            if block_type == "HEADING":
                current = {
                    "section_id": f"section-{len(sections) + 1:03d}",
                    "title": value[:500],
                    "level": max(1, int(block.get("level") or 1)),
                    "paragraphs": [],
                }
                sections.append(current)
                continue
            if current is None:
                current = {
                    "section_id": "section-001", "title": title,
                    "level": 1, "paragraphs": [],
                }
                sections.append(current)
            rendered = f"- {value}" if block_type == "LIST_ITEM" else value
            if rendered not in current["paragraphs"]:
                current["paragraphs"].append(rendered)
    elif headings:
        # The rendered DOM extractor currently returns headings and paragraphs
        # independently.  Preserve every heading and distribute paragraphs in
        # document order instead of turning each sentence into a record.
        usable = [row for row in headings if _clean(row.get("text"), 500)]
        if usable:
            per_section = max(1, (len(paragraphs) + len(usable) - 1) // len(usable))
            offset = 0
            for index, row in enumerate(usable):
                assigned = paragraphs[offset: offset + per_section]
                offset += len(assigned)
                sections.append({
                    "section_id": f"section-{index + 1:03d}",
                    "title": _clean(row.get("text"), 500),
                    "level": max(1, int(row.get("level") or 1)),
                    "paragraphs": assigned,
                })
            if offset < len(paragraphs):
                sections[-1]["paragraphs"].extend(paragraphs[offset:])
    if not sections:
        sections = [{
            "section_id": "section-001", "title": title,
            "level": 1, "paragraphs": paragraphs or [text],
        }]
    # Lists and tables remain structural children of the document; they are
    # not emitted as independent review candidates.
    for listing in dom.get("lists") or []:
        values = listing.get("items") if isinstance(listing, Mapping) else listing
        rows = [f"- {_clean(value, 4000)}" for value in values or [] if _clean(value, 4000)]
        if rows:
            sections[-1]["paragraphs"].append("\n".join(rows))
    return sections


def _document_chunks(document_id: str, sections: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Split by complete themes, normally 300-1000 Chinese characters."""

    draft: list[dict[str, Any]] = []
    for section in sections:
        heading = _clean(section.get("title"), 500)
        buffer: list[str] = []
        length = 0
        for paragraph in section.get("paragraphs") or []:
            value = normalize_content(str(paragraph or ""))
            if not value:
                continue
            # Keep a long paragraph whole up to a generous upper bound.  Only
            # use sentence boundaries when a single paragraph is exceptionally
            # large; never create one-sentence records by default.
            parts = [value]
            if len(value) > 1800:
                sentences = [row.strip() for row in re.split(r"(?<=[。！？；])", value) if row.strip()]
                parts, current, current_len = [], [], 0
                for sentence in sentences:
                    if current and current_len + len(sentence) > 1000:
                        parts.append("".join(current))
                        current, current_len = [], 0
                    current.append(sentence)
                    current_len += len(sentence)
                if current:
                    parts.append("".join(current))
            for part in parts:
                if buffer and length + len(part) > 1000 and length >= 300:
                    draft.append({
                        "section_id": str(section.get("section_id") or ""),
                        "heading": heading, "content": "\n\n".join(buffer),
                    })
                    buffer, length = [], 0
                buffer.append(part)
                length += len(part)
        if buffer:
            draft.append({
                "section_id": str(section.get("section_id") or ""),
                "heading": heading, "content": "\n\n".join(buffer),
            })
    if not draft:
        return []
    chunks: list[dict[str, Any]] = []
    for index, row in enumerate(draft):
        chunk_id = f"{document_id}-C{index + 1:04d}"
        chunks.append({
            **row, "chunk_id": chunk_id, "chunk_index": index,
            "content_hash": content_hash(row["content"]),
            "estimated_chars": len(row["content"]),
            "previous_chunk_id": f"{document_id}-C{index:04d}" if index else "",
            "next_chunk_id": f"{document_id}-C{index + 2:04d}" if index + 1 < len(draft) else "",
        })
    return chunks


def _core_conclusions(text: str, limit: int = 8) -> list[str]:
    rows = [row.strip() for row in re.split(r"[\r\n]+|(?<=[。！？])", text) if len(row.strip()) >= 12]
    return rows[:limit]


class WebCaptureService:
    """Temporary capture -> preview -> review candidate -> confirmed memory."""

    def __init__(self, runtime_repository: RuntimeKnowledgeRepository, asset_root: Path | None = None):
        self.runtime_repository = runtime_repository
        self.asset_root = Path(asset_root or runtime_repository.database_path.parent / "web_capture_assets").resolve()

    def _asset_dir(self, capture_id: str) -> Path:
        path = self.asset_root / _slug(capture_id, "capture")
        path.mkdir(parents=True, exist_ok=True)
        return path

    def ingest_capture(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        capture_id = str(payload.get("capture_id") or uuid.uuid4().hex)
        method = str(payload.get("capture_method") or "PAGE_READ").upper()
        if method not in CAPTURE_METHODS:
            raise ValueError("不支持的网页采集方式")
        scope = str(payload.get("content_scope") or "FULL").upper()
        if scope not in CONTENT_SCOPES:
            raise ValueError("不支持的网页采集范围")
        source_mode = str(payload.get("source_mode") or "WEBVIEW").upper()
        requested_url = str(payload.get("current_url") or "").strip()
        if requested_url:
            url = _validate_public_url(requested_url)
        elif source_mode == "USER_SHARED_SCREENSHOT":
            # A phone screenshot may legitimately have no source link.  Keep
            # the URL empty instead of inventing a web address.
            url = ""
        else:
            raise ValueError("网页采集缺少当前网址")
        domain = urlparse(url).hostname or ""
        original_url = str(payload.get("original_url") or requested_url or "").strip()
        if original_url:
            original_url = _validate_public_url(original_url)
        resolved_url = str(payload.get("resolved_url") or url or "").strip()
        if resolved_url:
            resolved_url = _validate_public_url(resolved_url)
        canonical_url = canonical_source_url(resolved_url or url)
        page_title = _clean(payload.get("page_title") or domain, 500)
        source_level = str(payload.get("source_level") or "C").upper()
        source_name = _clean(payload.get("source_name") or domain, 200)
        dom = dict(payload.get("dom") or {})
        if method in {"REGION_READ", "REGION_LONG_SCREENSHOT"}:
            region = dict(payload.get("selected_region") or {})
            if int(region.get("width") or 0) <= 0 or int(region.get("height") or 0) <= 0:
                raise ValueError("区域读取缺少有效框选坐标，已阻止退化为整页读取")
            strategy = str(dom.get("extraction_strategy") or "")
            if method == "REGION_READ" and strategy not in {
                "REGION_DOM_EXACT", "DOM_WITH_OCR_FALLBACK", "OCR_FALLBACK_NO_TEXT"
            }:
                raise ValueError("区域读取范围未生效，已阻止使用整页正文")
        source_profile = content_source_profile(url, dom)
        if source_mode == "USER_SHARED_SCREENSHOT":
            source_profile = {
                "adapter": "USER_SHARED_SCREENSHOT",
                "platform": "USER_SHARED_SCREENSHOT",
                "source_type": "CREATOR_EXPERIENCE",
                "default_trust_level": "C",
                "author": _clean(dom.get("author") or "用户分享，作者未确认", 200),
            }
        if source_profile["source_type"] == "OFFICIAL":
            source_level = "S"
        elif source_profile["source_type"] == "CREATOR_EXPERIENCE":
            # A user-provided URL classification must never elevate a creator
            # article to an official/transaction-grade source. Named creators
            # are B-level experience at most; anonymous posts remain C-level.
            source_level = str(source_profile["default_trust_level"])
        elif source_profile["source_type"] == "GENERAL_WEB":
            source_level = "C"
        creator_id = self.runtime_repository.upsert_content_creator_source(
            {
                "creator_name": source_profile["author"],
                "platform": source_profile["platform"],
                "source_type": source_profile["source_type"],
                "trust_level": source_level,
                "source_domain": domain,
            }
        )
        screenshots = list(payload.get("screenshots") or [])
        captured_at = str(payload.get("captured_at") or utc_now())
        session_payload = {
            "capture_id": capture_id,
            "current_url": url,
            "page_title": page_title,
            "source_name": source_name,
            "source_domain": domain,
            "source_level": source_level,
            "started_at": str(payload.get("started_at") or captured_at),
            "captured_at": captured_at,
            "capture_method": method,
            "content_scope": scope,
            "selected_region": payload.get("selected_region") or {},
            "dom_node": payload.get("dom_node") or {},
            "image_count": len(dom.get("images") or []),
            "text_count": len(dom.get("paragraphs") or []),
            "table_count": len(dom.get("tables") or []),
            "screenshot_count": len(screenshots),
            "final_status": "PROCESSING",
            "metadata": {
                "scroll_container": payload.get("scroll_container") or {},
                "scroll_positions": payload.get("scroll_positions") or [],
                "page_publish_time": dom.get("published_at") or "",
                "related_links": dom.get("related_links") or [],
                "content_source_adapter": source_profile["adapter"],
                "knowledge_source_type": source_profile["source_type"],
                "author": source_profile["author"],
                "platform": source_profile["platform"],
                "content_creator_id": creator_id,
                "source_mode": source_mode,
                "source_url_provided": bool(url),
                "original_url": original_url,
                "resolved_url": resolved_url,
                "canonical_url": canonical_url,
                "selection_diagnostics": dom.get("selection_diagnostics") or payload.get("capture_diagnostics") or {},
                "region_notice": dom.get("region_notice") or "",
            },
        }
        self.runtime_repository.upsert_web_capture_session(session_payload)
        asset_dir = self._asset_dir(capture_id)
        dom_path = asset_dir / "dom_capture.json"
        dom_json = json.dumps(dom, ensure_ascii=False, sort_keys=True, indent=2)
        dom_path.write_text(dom_json, encoding="utf-8")
        self.runtime_repository.save_web_capture_artifact(
            {
                "capture_id": capture_id,
                "artifact_type": "DOM",
                "local_path": str(dom_path),
                "content_hash": content_hash(dom_json),
                "metadata": {"capture_method": method, "content_scope": scope},
            }
        )

        saved_screenshots = []
        for index, screenshot in enumerate(screenshots):
            path = Path(str(screenshot.get("path") or ""))
            if not path.is_file():
                continue
            raw = path.read_bytes()
            image = Image.open(BytesIO(raw))
            suffix = path.suffix.lower() if path.suffix else ".png"
            persisted_path = asset_dir / f"screenshot-{index + 1:03d}-{content_hash(raw)[:12]}{suffix}"
            if path.resolve() != persisted_path.resolve():
                shutil.copy2(path, persisted_path)
            else:
                persisted_path = path.resolve()
            artifact_id = self.runtime_repository.save_web_capture_artifact(
                {
                    "capture_id": capture_id,
                    "artifact_type": str(screenshot.get("type") or "SCREENSHOT"),
                    "local_path": str(persisted_path),
                    "content_hash": content_hash(raw),
                    "width": image.width,
                    "height": image.height,
                    "sequence_no": index,
                    "metadata": {key: value for key, value in screenshot.items() if key != "path"},
                }
            )
            saved_screenshots.append({"artifact_id": artifact_id, "path": str(persisted_path)})

        saved_images = self._save_images(capture_id, url, dom.get("images") or [], asset_dir, scope)
        items = self._build_items(
            capture_id=capture_id,
            url=url,
            title=page_title,
            source_level=source_level,
            dom=dom,
            saved_images=saved_images,
            screenshots=saved_screenshots,
            method=method,
            scope=scope,
            selected_region=payload.get("selected_region") or {},
            dom_node=payload.get("dom_node") or {},
            source_profile=source_profile,
            original_url=original_url,
            resolved_url=resolved_url,
        )
        if method == "REGION_READ" and not items:
            raise ValueError("所选区域没有读取到可确认文字；没有使用整页内容替代")
        for item in items:
            self.runtime_repository.save_web_capture_item(item)
        session_payload.update(
            final_status="PREVIEW_READY",
            completed_at=utc_now(),
            image_count=len(saved_images),
            text_count=len(dom.get("paragraphs") or []),
            table_count=len(dom.get("tables") or []),
            screenshot_count=len(saved_screenshots),
        )
        self.runtime_repository.upsert_web_capture_session(session_payload)
        return self.preview(capture_id)

    def _save_images(
        self,
        capture_id: str,
        source_url: str,
        images: Sequence[Mapping[str, Any]],
        asset_dir: Path,
        scope: str,
    ) -> list[dict[str, Any]]:
        if scope == "TEXT":
            return []
        saved: list[dict[str, Any]] = []
        seen: set[str] = set()
        for index, row in enumerate(images[:MAX_CAPTURE_IMAGES]):
            url = str(row.get("src") or row.get("url") or "").strip()
            if not url:
                continue
            try:
                raw, content_type = download_public_image(url)
            except Exception:
                continue
            digest = content_hash(raw)
            if digest in seen:
                continue
            seen.add(digest)
            image_id = uuid.uuid5(uuid.NAMESPACE_URL, f"{capture_id}:{digest}:{url}").hex
            extension = _image_extension(content_type, url)
            local_path = asset_dir / f"image-{index + 1:03d}-{digest[:12]}{extension}"
            local_path.write_bytes(raw)
            item = {
                "image_id": image_id,
                "capture_id": capture_id,
                "original_url": url,
                "local_path": str(local_path),
                "image_hash": digest,
                "caption": _clean(row.get("caption") or row.get("alt") or row.get("title"), 1000),
                "context_text": _clean(row.get("context") or row.get("nearby_text"), 2000),
                "source_url": source_url,
                "status": "TEMPORARY",
            }
            self.runtime_repository.save_web_capture_image(item)
            saved.append(item)
        return saved

    def _build_items(
        self,
        *,
        capture_id: str,
        url: str,
        title: str,
        source_level: str,
        dom: Mapping[str, Any],
        saved_images: Sequence[Mapping[str, Any]],
        screenshots: Sequence[Mapping[str, Any]],
        method: str,
        scope: str,
        selected_region: Mapping[str, Any],
        dom_node: Mapping[str, Any],
        source_profile: Mapping[str, Any],
        original_url: str = "",
        resolved_url: str = "",
    ) -> list[dict[str, Any]]:
        repeated = [dict(row) for row in (dom.get("repeated_groups") or []) if isinstance(row, Mapping)]
        full_text = self._dom_text(dom)
        # Region capture must be built from the exact selected rectangle.  Even
        # if a browser DOM selector resolves to ``body`` (a common ancestor for
        # a drag selection), never let the generic page text replace the
        # region-only text that the host extracted or OCR recovered.
        if method in {"REGION_READ", "REGION_LONG_SCREENSHOT"}:
            region_text = normalize_content(str(dom.get("raw_selected_text") or ""))
            if region_text:
                full_text = region_text
        # Repeated cards (skills, equipment rows, table records) are internal
        # children.  They no longer become dozens of independent candidates.
        if repeated:
            repeated_text = "\n\n".join(
                f"## {_clean(row.get('title') or row.get('name'), 500)}\n"
                f"{_clean(row.get('description') or row.get('text'), 20_000)}"
                for row in repeated
                if _clean(row.get("description") or row.get("text"), 20_000)
            )
            if repeated_text and repeated_text not in full_text:
                full_text = normalize_content("\n\n".join(filter(None, (full_text, repeated_text))))
        if not full_text:
            return []
        item_title = title or "未命名网页知识"
        knowledge_type, target_library, category = infer_knowledge_type(item_title, full_text)
        official = source_level == "S"
        source_type = str(source_profile.get("source_type") or "GENERAL_WEB")
        if not official and target_library == "GAME_RULE":
            target_library = "GUIDE"
            knowledge_type = "CREATOR_EXPERIENCE"
        tags = evidence_tags(item_title, full_text, category, official=official)
        if source_type == "CREATOR_EXPERIENCE" and "作者经验" not in tags:
            tags = "、".join(filter(None, (tags, "作者经验")))
        document_key = "|".join((url.casefold(), item_title.casefold(), full_text))
        document_id = "WEBDOC-" + content_hash(document_key)[:24].upper()
        sections = _document_sections(item_title, dom, full_text)
        chunks = _document_chunks(document_id, sections)
        image_ids = [str(image["image_id"]) for image in saved_images]
        children: list[dict[str, Any]] = []
        for index, row in enumerate(repeated):
            child_title = _clean(row.get("title") or row.get("name") or f"条目{index + 1}", 500)
            child_text = _clean(row.get("description") or row.get("text") or "", 20_000)
            image_urls = {str(value) for value in row.get("image_urls") or [] if value}
            child_images = [
                str(image["image_id"]) for image in saved_images
                if str(image.get("original_url") or "") in image_urls
                or child_title in str(image.get("context_text") or "")
            ]
            children.append({
                "child_id": f"{document_id}-E{index + 1:04d}",
                "section_id": str(sections[-1].get("section_id") or ""),
                "child_index": index,
                "child_type": "SKILL_ENTRY" if knowledge_type == "SKILL" else "STRUCTURED_ENTRY",
                "title": child_title,
                "content": child_text,
                "structured_payload": dict(row.get("fields") or {}),
                "image_refs": child_images,
            })
        tables = []
        for index, row in enumerate(dom.get("tables") or []):
            values = row.get("rows") if isinstance(row, Mapping) else row
            tables.append({
                "table_id": f"{document_id}-T{index + 1:03d}",
                "section_id": str(sections[-1].get("section_id") or ""),
                "table_index": index, "title": f"表格{index + 1}",
                "rows": list(values or []),
            })
        structured = {
            "knowledge_document": True,
            "document_id": document_id,
            "knowledge_type": knowledge_type,
            "target_library": target_library,
            "source_url": url,
            "original_url": original_url or url,
            "resolved_url": resolved_url or url,
            "canonical_url": canonical_source_url(resolved_url or url),
            "source_name": urlparse(url).hostname or "",
            "source_domain": urlparse(url).hostname or "",
            "source_level": source_level,
            "page_title": title,
            "page_publish_time": str(dom.get("published_at") or ""),
            "captured_at": utc_now(),
            "capture_id": capture_id,
            "capture_method": method,
            "selected_region": dict(selected_region),
            "dom_selector": str(dom_node.get("selector") or dom.get("selector") or ""),
            "original_text": full_text,
            "raw_region_text": str(dom.get("raw_selected_text") or full_text) if method in {"REGION_READ", "REGION_LONG_SCREENSHOT"} else "",
            "selection_diagnostics": dict(dom.get("selection_diagnostics") or {}),
            "region_notice": str(dom.get("region_notice") or ""),
            "image_refs": image_ids,
            "screenshot_refs": [str(item.get("path") or "") for item in screenshots],
            "game_version": str(dom.get("game_version") or ""),
            "content_scope": scope,
            "evidence": ["DOM"] + (["LONG_SCREENSHOT"] if screenshots else []),
            "content_source_adapter": source_profile.get("adapter"),
            "knowledge_source_type": source_type,
            "platform": source_profile.get("platform"),
            "author": source_profile.get("author"),
            "publisher": dom.get("publisher") or "",
            "fact_opinion_layers": classify_fact_and_opinion(full_text, source_type=source_type),
            "reference_only": source_type != "OFFICIAL",
            "sections": sections,
            "chunks": chunks,
            "children": children,
            "tables": tables,
            "review_unit": "WHOLE_DOCUMENT",
        }
        normalized = normalize_content(full_text)
        item = {
            "capture_id": capture_id,
            "item_index": 0,
            "title": item_title,
            "knowledge_type": knowledge_type,
            "category": category,
            "tags": tags,
            "original_text": normalized,
            "structured_summary": make_summary(normalized, 700),
            "structured_payload": structured,
            "content_hash": content_hash(normalized),
            "review_status": "TEMPORARY",
        }
        self.runtime_repository.save_knowledge_document({
            "document_id": document_id,
            "capture_id": capture_id,
            "title": item_title,
            "subtitle": str(dom.get("subtitle") or dom.get("description") or ""),
            "source_platform": str(source_profile.get("platform") or ""),
            "author": str(source_profile.get("author") or ""),
            "publisher_name": str(dom.get("publisher") or ""),
            "source_url": url,
            "published_at": str(dom.get("published_at") or ""),
            "captured_at": structured["captured_at"],
            "source_trust_level": source_level,
            "category": category,
            "tags": tags,
            "full_text": normalized,
            "structured_summary": item["structured_summary"],
            "core_conclusions": _core_conclusions(normalized),
            "section_structure": sections,
            "image_refs": [
                *image_ids,
                *[str(row.get("path") or "") for row in screenshots if row.get("path")],
            ],
            "table_refs": [row["table_id"] for row in tables],
            "content_hash": item["content_hash"],
            "game_version": structured["game_version"],
            "review_status": "PENDING",
            "granularity": "SELECTED_REGION" if method in {"ELEMENT_READ", "REGION_READ", "REGION_LONG_SCREENSHOT"} else "WHOLE_DOCUMENT",
            "split_mode": "WHOLE",
            "chunks": chunks,
            "children": children,
            "tables": tables,
            "image_links": [
                {"image_id": image_id, "section_id": str(sections[-1].get("section_id") or "")}
                for image_id in image_ids
            ],
        })
        return [item]

    @staticmethod
    def _dom_text(dom: Mapping[str, Any]) -> str:
        rows: list[str] = []
        for heading in dom.get("headings") or []:
            if isinstance(heading, Mapping):
                rows.append(f"{'#' * max(1, int(heading.get('level') or 1))} {_clean(heading.get('text'), 1000)}")
            else:
                rows.append(_clean(heading, 1000))
        rows.extend(_clean(row, 5000) for row in (dom.get("paragraphs") or []))
        for listing in dom.get("lists") or []:
            values = listing.get("items") if isinstance(listing, Mapping) else listing
            rows.extend(f"- {_clean(value, 2000)}" for value in (values or []))
        for table in dom.get("tables") or []:
            values = table.get("rows") if isinstance(table, Mapping) else table
            rows.extend(" | ".join(_clean(cell, 1000) for cell in row) for row in (values or []))
        return normalize_content("\n".join(row for row in rows if row))

    def preview(self, capture_id: str) -> dict[str, Any]:
        session = self.runtime_repository.get_web_capture_session(capture_id)
        if session is None:
            raise ValueError("网页采集会话不存在")
        raw_capture_text = "\n\n".join(
            str((item.get("structured_payload") or {}).get("raw_region_text") or item.get("original_text") or "")
            for item in session["items"]
        ).strip()
        organized_text = "\n\n".join(
            str(item.get("structured_summary") or "") for item in session["items"]
        ).strip()
        return {
            "capture_id": capture_id,
            "source_name": session["source_name"],
            "current_url": session["current_url"],
            "source_level": session["source_level"],
            "capture_method": session["capture_method"],
            "knowledge_count": len(session["items"]),
            "text_count": session["text_count"],
            "image_count": len(session["images"]),
            "table_count": session["table_count"],
            "screenshot_exists": any(
                str(row.get("artifact_type") or "").upper() != "DOM"
                for row in session["artifacts"]
            ),
            "items": session["items"],
            "images": session["images"],
            "artifacts": session["artifacts"],
            "raw_capture_text": raw_capture_text,
            "ai_organized_text": organized_text,
            "selection_diagnostics": dict(session.get("metadata", {}).get("selection_diagnostics") or {}),
            "region_notice": str(session.get("metadata", {}).get("region_notice") or ""),
            "status": session["final_status"],
            "safety": "当前仅为临时采集；未提交审核，未写入正式AI知识上下文，未修改账号事实。",
        }

    def submit_for_review(self, capture_id: str) -> dict[str, Any]:
        session = self.runtime_repository.get_web_capture_session(capture_id)
        if session is None:
            raise ValueError("网页采集会话不存在")
        if not session["items"]:
            raise ValueError("采集结果没有可提交的知识条目")
        combined = "\n\n".join(str(item["original_text"]) for item in session["items"])
        source_hash = content_hash(combined)
        web_source_id = self.runtime_repository.save_web_source(
            {
                "requested_url": str(session["metadata"].get("original_url") or session["current_url"]),
                "final_url": str(session["metadata"].get("resolved_url") or session["current_url"]),
                "origin_url": str(session["metadata"].get("original_url") or session["current_url"]),
                "parent_url": "",
                "site_name": session["source_name"],
                "title": session["page_title"],
                "published_at": str(session["metadata"].get("page_publish_time") or ""),
                "fetched_at": session["captured_at"],
                "content_hash": source_hash,
                "content_text": combined,
                "summary": make_summary(combined, 500),
                "http_status": 200,
                "status": "FETCHED",
            }
        )
        existing = self.runtime_repository.list_knowledge_candidates(limit=5000)
        results = []
        for item in session["items"]:
            payload = dict(item["structured_payload"])
            target = str(payload.get("target_library") or "GUIDE")
            kind = "RULE" if target == "GAME_RULE" else ("PUBLIC" if target == "PUBLIC" else "GUIDE")
            supersedes = self._find_previous_version(item, session, existing)
            if supersedes:
                payload["supersedes_candidate_id"] = supersedes
                payload["version_action"] = "SUPERSEDE_AFTER_CONFIRMATION"
            cross_modal_duplicate = None if supersedes else self._find_cross_modal_duplicate(item, existing)
            if cross_modal_duplicate:
                payload["cross_modal_duplicate_of"] = int(
                    cross_modal_duplicate["knowledge_candidate_id"]
                )
            candidate = self.runtime_repository.add_knowledge_candidate(
                {
                    "candidate_kind": kind,
                    "target_library": target,
                    "title": item["title"],
                    "content": item["original_text"],
                    "summary": item["structured_summary"],
                    "structured_payload": payload,
                    "source_type": (
                        "自媒体攻略采集"
                        if str(payload.get("knowledge_source_type")) in {
                            "CREATOR_EXPERIENCE", "COMMUNITY", "GENERAL_WEB"
                        }
                        else "网页智能采集"
                    ),
                    "category": item["category"],
                    "tags": item["tags"],
                    "ai_retrieval_summary": (
                        f"【标题】{item['title']}\n【分类】{item['category']}\n"
                        f"【标签】{item['tags']}\n"
                        f"【来源类型】{payload.get('knowledge_source_type') or 'GENERAL_WEB'}\n"
                        f"【作者】{payload.get('author') or '未署名'}\n"
                        f"【来源】{session['metadata'].get('resolved_url') or session['current_url']}\n"
                        f"【AI检索摘要】{item['structured_summary']}"
                    ),
                    "source_trust_level": session["source_level"],
                    "source_url": str(session["metadata"].get("resolved_url") or session["current_url"]),
                    "source_name": session["source_name"],
                    "published_at": str(session["metadata"].get("page_publish_time") or ""),
                    "fetched_at": session["captured_at"],
                    "content_hash": item["content_hash"],
                    "fingerprint": (
                        cross_modal_duplicate.get("fingerprint")
                        if cross_modal_duplicate else ""
                    ),
                },
                web_source_id=web_source_id,
            )
            candidate_id = int(candidate["knowledge_candidate_id"])
            document_id = str(payload.get("document_id") or "")
            supersedes_document_id = ""
            if supersedes:
                previous = next(
                    (row for row in existing if int(row["knowledge_candidate_id"]) == int(supersedes)),
                    {},
                )
                supersedes_document_id = str(
                    (previous.get("structured_payload") or {}).get("document_id") or ""
                )
            if document_id:
                self.runtime_repository.bind_knowledge_document_candidate(
                    document_id, candidate_id,
                    supersedes_document_id=supersedes_document_id,
                )
            conflict_count = self._detect_conflicts(candidate_id, item, existing)
            status = "DUPLICATE" if candidate["duplicate"] else (
                "PENDING_CONFLICT" if conflict_count else "PENDING"
            )
            saved = dict(item)
            saved.update(
                review_status=status,
                knowledge_candidate_id=candidate_id,
                duplicate_of_candidate_id=candidate_id if candidate["duplicate"] else None,
                supersedes_candidate_id=supersedes,
            )
            self.runtime_repository.save_web_capture_item(saved)
            image_ids = list(payload.get("image_refs") or [])
            if image_ids:
                self.runtime_repository.bind_capture_images_to_candidate(
                    capture_id, candidate_id, image_ids=image_ids
                )
            results.append(
                {
                    "capture_item_id": item["capture_item_id"],
                    "knowledge_candidate_id": candidate_id,
                    "status": status,
                    "duplicate": bool(candidate["duplicate"]),
                    "conflict_count": conflict_count,
                    "supersedes_candidate_id": supersedes,
                }
            )
        self.runtime_repository.upsert_web_capture_session(
            {
                **session,
                "capture_id": capture_id,
                "selected_region": session["selected_region"],
                "dom_node": session["dom_node"],
                "metadata": session["metadata"],
                "final_status": "PENDING_REVIEW",
                "completed_at": utc_now(),
            }
        )
        return {
            "capture_id": capture_id,
            "submitted": sum(not row["duplicate"] for row in results),
            "duplicates": sum(row["duplicate"] for row in results),
            "conflicts": sum(bool(row["conflict_count"]) for row in results),
            "items": results,
            "account_facts_modified": False,
            "status": "PENDING_REVIEW",
            "review_unit": "WHOLE_DOCUMENT",
        }

    def suggest_topic_split(self, capture_id: str) -> dict[str, Any]:
        session = self.runtime_repository.get_web_capture_session(capture_id)
        if session is None or not session.get("items"):
            raise ValueError("网页采集会话不存在或没有内容")
        sections = list(
            ((session["items"][0].get("structured_payload") or {}).get("sections") or [])
        )
        meaningful = [row for row in sections if str(row.get("title") or "").strip()]
        return {
            "capture_id": capture_id,
            "topic_count": len(meaningful),
            "topics": [str(row.get("title") or "") for row in meaningful],
            "recommend_split": len(meaningful) >= 3,
            "default_action": "WHOLE",
            "message": (
                f"检测到{len(meaningful)}个章节主题。默认仍保存整篇；"
                "只有你选择按章节拆分时，才生成多篇主知识文档。"
            ),
        }

    def split_preview_by_sections(self, capture_id: str) -> dict[str, Any]:
        """Optional user-triggered split.  It never runs automatically."""

        session = self.runtime_repository.get_web_capture_session(capture_id)
        if session is None or not session.get("items"):
            raise ValueError("网页采集会话不存在或没有内容")
        original = session["items"][0]
        payload = dict(original.get("structured_payload") or {})
        sections = [dict(row) for row in payload.get("sections") or []]
        if len(sections) < 2:
            raise ValueError("当前内容没有可独立拆分的多个章节")
        self.runtime_repository.replace_temporary_capture_items(capture_id, [])
        split_items = []
        for index, section in enumerate(sections):
            text = normalize_content("\n\n".join(str(row or "") for row in section.get("paragraphs") or []))
            if not text:
                continue
            section_title = _clean(section.get("title") or f"章节{index + 1}", 500)
            section_document_id = "WEBDOC-" + content_hash(
                f"{session['current_url']}|{section_title}|{text}"
            )[:24].upper()
            chunks = _document_chunks(section_document_id, [section])
            section_payload = {
                **payload, "document_id": section_document_id,
                "page_title": section_title, "original_text": text,
                "sections": [section], "chunks": chunks, "children": [],
                "tables": [], "review_unit": "WHOLE_DOCUMENT",
                "split_mode": "BY_SECTION",
            }
            row = {
                "capture_id": capture_id, "item_index": len(split_items),
                "title": section_title, "knowledge_type": original["knowledge_type"],
                "category": original["category"], "tags": original["tags"],
                "original_text": text, "structured_summary": make_summary(text, 700),
                "structured_payload": section_payload, "content_hash": content_hash(text),
                "review_status": "TEMPORARY",
            }
            self.runtime_repository.save_knowledge_document({
                "document_id": section_document_id, "capture_id": capture_id,
                "title": section_title, "source_platform": payload.get("platform") or "",
                "author": payload.get("author") or "", "publisher_name": payload.get("publisher") or "",
                "source_url": session["current_url"],
                "published_at": payload.get("page_publish_time") or "",
                "captured_at": payload.get("captured_at") or utc_now(),
                "source_trust_level": session["source_level"], "category": original["category"],
                "tags": original["tags"], "full_text": text,
                "structured_summary": row["structured_summary"],
                "core_conclusions": _core_conclusions(text), "section_structure": [section],
                "content_hash": row["content_hash"], "review_status": "PENDING",
                "split_mode": "BY_SECTION", "chunks": chunks,
            })
            split_items.append(row)
            self.runtime_repository.save_web_capture_item(row)
        if not split_items:
            raise ValueError("章节中没有可保存的正文")
        return self.preview(capture_id)

    @staticmethod
    def _find_cross_modal_duplicate(
        item: Mapping[str, Any], existing: Sequence[Mapping[str, Any]]
    ) -> Mapping[str, Any] | None:
        """Recognize the same article supplied once as URL and once as screenshots."""

        title = re.sub(r"\W+", "", str(item.get("title") or "")).casefold()
        text = re.sub(r"\s+", "", str(item.get("original_text") or "")).casefold()
        if len(title) < 4 or len(text) < 30:
            return None
        for row in existing:
            other_title = re.sub(r"\W+", "", str(row.get("title") or "")).casefold()
            if not other_title or not (
                title == other_title or title in other_title or other_title in title
            ):
                continue
            other_text = re.sub(r"\s+", "", str(row.get("content") or "")).casefold()
            if len(other_text) < 30:
                continue
            shorter, longer = sorted((text, other_text), key=len)
            containment = shorter in longer and len(shorter) / max(1, len(longer)) >= 0.55
            similarity = SequenceMatcher(None, text[:80_000], other_text[:80_000]).ratio()
            if containment or similarity >= 0.78:
                return row
        return None

    @staticmethod
    def _find_previous_version(
        item: Mapping[str, Any], session: Mapping[str, Any], existing: Sequence[Mapping[str, Any]]
    ) -> int | None:
        normalized_title = re.sub(r"\W+", "", str(item.get("title") or "")).casefold()
        for row in existing:
            if str(row.get("status") or "") != "CONFIRMED":
                continue
            title = re.sub(r"\W+", "", str(row.get("title") or "")).casefold()
            sources = row.get("sources") or []
            same_url = any(str(source.get("source_url") or "") == session["current_url"] for source in sources)
            if same_url and title == normalized_title and str(row.get("content") or "") != item["original_text"]:
                return int(row["knowledge_candidate_id"])
        return None

    def _detect_conflicts(
        self, candidate_id: int, item: Mapping[str, Any], existing: Sequence[Mapping[str, Any]]
    ) -> int:
        title = re.sub(r"\W+", "", str(item.get("title") or "")).casefold()
        claims = dict(re.findall(
            r"([\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9（）()·-]{1,18})\s*(?:为|达到|[:：=])\s*(\d+(?:\.\d+)?)",
            str(item.get("original_text") or ""),
        ))
        conflicts = 0
        for row in existing:
            other_id = int(row["knowledge_candidate_id"])
            if other_id == candidate_id:
                continue
            other_title = re.sub(r"\W+", "", str(row.get("title") or "")).casefold()
            if not title or other_title != title:
                continue
            other_claims = dict(re.findall(
                r"([\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9（）()·-]{1,18})\s*(?:为|达到|[:：=])\s*(\d+(?:\.\d+)?)",
                str(row.get("content") or ""),
            ))
            differences = {
                key: {"incoming": value, "existing": other_claims[key]}
                for key, value in claims.items()
                if key in other_claims and other_claims[key] != value
            }
            if differences:
                self.runtime_repository.add_knowledge_conflict(
                    candidate_id, other_id, conflict_type="WEB_CAPTURE_CLAIM",
                    details={"title": item.get("title"), "differences": differences},
                )
                conflicts += 1
        return conflicts

    def save_template(self, capture_id: str, name: str) -> int:
        session = self.runtime_repository.get_web_capture_session(capture_id)
        if session is None:
            raise ValueError("网页采集会话不存在")
        return self.runtime_repository.save_web_capture_template(
            {
                "name": name,
                "source_domain": session["source_domain"],
                "dom_selector": str(session["dom_node"].get("selector") or ""),
                "field_mapping": {"title": "title", "description": "description", "image": "image_urls"},
                "image_rules": {"download": True, "bind_to_item": True},
                "text_rules": {"scope": session["content_scope"]},
            }
        )


def format_capture_preview(preview: Mapping[str, Any]) -> str:
    lines = [
        "网页采集预览",
        "",
        f"来源网站：{preview.get('source_name') or '未识别'}",
        f"URL：{preview.get('current_url') or '来源链接未提供'}",
        f"来源可信等级：{preview.get('source_level') or 'C'}",
        f"采集方式：{preview.get('capture_method') or ''}",
        f"主知识文档：{preview.get('knowledge_count') or 0}篇（默认整篇审核）",
        f"文字段数：{preview.get('text_count') or 0}",
        f"图片数量：{preview.get('image_count') or 0}",
        f"表格数量：{preview.get('table_count') or 0}",
        f"长截图：{'已生成' if preview.get('screenshot_exists') else '无'}",
        f"区域提示：{preview.get('region_notice') or 'DOM范围已正常定位'}",
        "",
        "原始采集内容：",
        str(preview.get("raw_capture_text") or "未提取到文字")[:8000],
        "",
        "AI整理结果：",
        str(preview.get("ai_organized_text") or "等待进一步整理")[:3000],
        "",
        "主文档：",
    ]
    for item in preview.get("items") or []:
        lines.append(
            f"- {item.get('title') or '未命名'}｜{item.get('knowledge_type') or 'GUIDE'}｜"
            f"内部片段{len((item.get('structured_payload') or {}).get('chunks') or [])}个｜"
            f"子条目{len((item.get('structured_payload') or {}).get('children') or [])}个｜"
            f"{item.get('review_status') or 'TEMPORARY'}"
        )
    lines.extend(["", str(preview.get("safety") or "")])
    return "\n".join(lines)
