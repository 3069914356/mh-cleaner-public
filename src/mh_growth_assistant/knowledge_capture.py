from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any, Mapping, Sequence
from urllib.parse import urlparse


CAPTURE_CUES = (
    "记下来", "记住这篇", "保存攻略", "采集这篇", "收录这篇",
    "加入知识库", "保存到知识库", "学习这篇", "保存这份资料",
)
ANALYZE_CUES = (
    "帮我看看", "有没有用", "是否有用", "分析这篇", "看看这篇", "临时分析",
    "读一下", "阅读这篇", "总结这篇",
)
URL_PATTERN = re.compile(r"https?://[^\s<>\"'，。；：、！？【】（）]+", re.IGNORECASE)
MARKDOWN_LINK_PATTERN = re.compile(r"\[([^\]]{1,240})\]\((https?://[^\s)]+)\)", re.IGNORECASE)
TRAILING_URL_PUNCTUATION = "`'\"，。；：、！？!?,.;:）)]}》】」』〉…"


def clean_shared_url(value: str) -> str:
    """Remove mobile-share prose and punctuation without changing the URL itself."""

    url = str(value or "").strip().lstrip("(<（【《『「\"'`")
    url = url.rstrip(TRAILING_URL_PUNCTUATION)
    # Some apps put a zero-width character between the URL and share code.
    url = url.replace("\u200b", "").replace("\ufeff", "")
    parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return ""
    return url


def extract_shared_urls(text: str) -> list[str]:
    """Extract clean, unique URLs from browser, Markdown and phone share text."""

    found: list[str] = []
    for _label, raw_url in MARKDOWN_LINK_PATTERN.findall(str(text or "")):
        cleaned = clean_shared_url(raw_url)
        if cleaned and cleaned not in found:
            found.append(cleaned)
    plain_text = MARKDOWN_LINK_PATTERN.sub("", str(text or ""))
    for match in URL_PATTERN.finditer(plain_text):
        cleaned = clean_shared_url(match.group(0))
        if cleaned and cleaned not in found:
            found.append(cleaned)
    return found


def identify_shared_platform(url: str) -> dict[str, str]:
    domain = (urlparse(str(url or "")).hostname or "").casefold()
    if domain == "mp.weixin.qq.com" or domain.endswith(".weixin.qq.com"):
        return {"platform": "WECHAT_ARTICLE", "platform_name": "微信公众号", "trust_level": "C"}
    if domain == "toutiao.com" or domain.endswith(".toutiao.com"):
        return {"platform": "TOUTIAO_ARTICLE", "platform_name": "今日头条", "trust_level": "C"}
    return {"platform": "GENERAL_WEB_ARTICLE", "platform_name": "普通网页", "trust_level": "C"}


def extract_shared_title(text: str, url: str = "") -> str:
    """Prefer explicit Markdown/bracket titles, then a nearby meaningful line."""

    value = str(text or "")
    for label, linked_url in MARKDOWN_LINK_PATTERN.findall(value):
        if not url or clean_shared_url(linked_url) == url:
            title = re.sub(r"\s+", " ", label).strip(" #【】[]")
            if title:
                return title[:240]
    bracketed = re.search(r"【\s*([^【】\r\n]{2,240}?)\s*】", value)
    if bracketed:
        title = re.sub(r"\s+", " ", bracketed.group(1)).strip()
        if title:
            return title[:240]
    for row in value.splitlines():
        candidate = re.sub(r"https?://\S+", "", row, flags=re.IGNORECASE)
        candidate = re.sub(r"\s+", " ", candidate).strip(" #【】[]：:，,。👉")
        if not candidate or any(token in candidate for token in ("点击链接", "复制此条", "打开「", "打开\"")):
            continue
        if 2 <= len(candidate) <= 240:
            return candidate
    return ""


def parse_shared_content(text: str) -> dict[str, Any]:
    """Turn one full mobile share message into a safe article-link preview."""

    urls = extract_shared_urls(text)
    if not urls:
        return {"detected": False, "urls": []}
    url = urls[0]
    profile = identify_shared_platform(url)
    explicit_save = any(cue in str(text or "") for cue in CAPTURE_CUES)
    temporary_analysis = any(cue in str(text or "") for cue in ANALYZE_CUES) and not explicit_save
    return {
        "detected": True,
        "urls": urls,
        "original_url": url,
        "resolved_url": "",
        "title_candidate": extract_shared_title(text, url),
        **profile,
        "intent": "SAVE_PREVIEW" if explicit_save else ("TEMPORARY_ANALYSIS" if temporary_analysis else "ASK"),
    }


def classify_knowledge_capture(
    question: str, attachments: Sequence[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    """Deterministically route explicit user knowledge-capture requests."""

    text = str(question or "").strip()
    shared = parse_shared_content(text)
    urls = list(shared.get("urls") or [])
    explicit = any(cue in text for cue in CAPTURE_CUES)
    if urls:
        return {
            "route": "KNOWLEDGE_CAPTURE", "mode": "URL", "urls": urls,
            "shared_content": shared,
            "intent": shared.get("intent") or ("SAVE_PREVIEW" if explicit else "ASK"),
        }
    if not explicit:
        return {"route": "ADVISOR", "urls": urls, "reason": "没有明确保存意图"}
    if attachments:
        return {"route": "KNOWLEDGE_CAPTURE", "mode": "ATTACHMENTS", "urls": []}
    remainder = text
    for cue in CAPTURE_CUES:
        remainder = remainder.replace(cue, "")
    remainder = remainder.strip(" ：:，,。\n")
    if len(remainder) >= 30:
        return {"route": "KNOWLEDGE_CAPTURE", "mode": "PASTED_TEXT", "urls": []}
    return {
        "route": "KNOWLEDGE_CAPTURE",
        "mode": "MISSING_CONTENT",
        "urls": [],
        "reason": "请同时提供网址、截图、文件或完整正文",
    }


def merge_overlapping_text_segments(segments: Sequence[str]) -> str:
    """Merge consecutive OCR/document fragments without duplicating overlaps."""

    groups = []
    for segment in segments:
        lines = [re.sub(r"\s+", " ", row).strip() for row in str(segment or "").splitlines()]
        lines = [row for row in lines if row]
        if lines:
            groups.append(lines)
    if not groups:
        return ""
    merged = list(groups[0])
    for current in groups[1:]:
        overlap = 0
        maximum = min(len(merged), len(current), 40)
        for size in range(maximum, 0, -1):
            if merged[-size:] == current[:size]:
                overlap = size
                break
        merged.extend(current[overlap:])
    return "\n".join(merged)


def build_shared_capture_payload(
    question: str,
    attachments: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    routing = classify_knowledge_capture(question, attachments)
    if routing.get("route") != "KNOWLEDGE_CAPTURE":
        raise ValueError("当前内容不是知识采集请求")
    mode = str(routing.get("mode") or "")
    if mode == "MISSING_CONTENT":
        raise ValueError(str(routing.get("reason") or "缺少可采集内容"))
    if mode == "URL" and not attachments:
        raise ValueError("网址采集应先在内置浏览器打开当前网页")

    segments = [str(item.get("content") or "") for item in attachments]
    if mode == "PASTED_TEXT":
        text = str(question or "")
        for cue in CAPTURE_CUES:
            text = text.replace(cue, "")
        segments.append(text.strip(" ：:，,。\n"))
    combined = merge_overlapping_text_segments(segments)
    if not combined:
        raise ValueError("附件没有可确认的文字，请先核对图片识别结果")

    title = next((row.strip("# ") for row in combined.splitlines() if row.strip()), "用户分享攻略")
    screenshots = [
        {"path": str(item.get("file_path") or ""), "type": "USER_SHARED_SCREENSHOT"}
        for item in attachments
        if str(item.get("attachment_kind") or "").upper() == "IMAGE"
        and Path(str(item.get("file_path") or "")).is_file()
    ]
    urls = routing.get("urls") or []
    current_url = str(urls[0]) if urls else ""
    return {
        "capture_id": uuid.uuid4().hex,
        "source_mode": "WEBVIEW" if current_url else "USER_SHARED_SCREENSHOT",
        "current_url": current_url,
        "page_title": title[:200],
        "source_name": "用户分享链接" if current_url else "用户分享截图/资料",
        "source_level": "C",
        "capture_method": "PAGE_READ",
        "content_scope": "FULL",
        "dom": {
            "headings": [{"level": 1, "text": title[:200]}],
            "paragraphs": combined.splitlines(),
            "images": [],
            "tables": [],
            "author": "",
        },
        "screenshots": screenshots,
        "metadata": {
            "original_user_text": str(question or ""),
            "attachment_hashes": [str(item.get("content_hash") or "") for item in attachments],
        },
    }
