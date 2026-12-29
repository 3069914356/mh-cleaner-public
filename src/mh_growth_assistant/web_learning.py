from __future__ import annotations

import hashlib
import ipaddress
import re
import socket
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any, Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .game_rule_database import GameRuleRepository
from .runtime_database import RuntimeKnowledgeRepository


MAX_WEB_BYTES = 2 * 1024 * 1024
WEB_TIMEOUT_SECONDS = 15


def _web_document_chunks(document_id: str, title: str, text: str) -> list[dict[str, Any]]:
    paragraphs = [row.strip() for row in str(text or "").splitlines() if row.strip()]
    drafts: list[str] = []
    buffer: list[str] = []
    length = 0
    for paragraph in paragraphs:
        if buffer and length + len(paragraph) > 1000 and length >= 300:
            drafts.append("\n\n".join(buffer))
            buffer, length = [], 0
        buffer.append(paragraph)
        length += len(paragraph)
    if buffer:
        drafts.append("\n\n".join(buffer))
    chunks = []
    for index, content in enumerate(drafts or [str(text or "")]):
        chunks.append({
            "chunk_id": f"{document_id}-C{index + 1:04d}",
            "section_id": "section-001", "chunk_index": index,
            "heading": title, "content": content,
            "content_hash": hashlib.sha256(content.encode("utf-8")).hexdigest(),
            "estimated_chars": len(content),
            "previous_chunk_id": f"{document_id}-C{index:04d}" if index else "",
            "next_chunk_id": f"{document_id}-C{index + 2:04d}" if index + 1 < len(drafts) else "",
        })
    return chunks


def _web_core_conclusions(text: str, limit: int = 8) -> list[str]:
    return [row.strip() for row in re.split(r"[\r\n]+|(?<=[。！？])", str(text or "")) if len(row.strip()) >= 12][:limit]


class WebReadError(ValueError):
    pass


def _validate_public_url(url: str) -> str:
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme not in {"http", "https"}:
        raise WebReadError("网页地址只支持HTTP或HTTPS")
    if not parsed.hostname or parsed.username or parsed.password:
        raise WebReadError("网页地址不合法")
    try:
        addresses = {
            item[4][0]
            for item in socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
        }
    except OSError as exc:
        raise WebReadError(f"无法解析网站地址：{exc}") from exc
    for value in addresses:
        address = ipaddress.ip_address(value)
        if (
            address.is_private or address.is_loopback or address.is_link_local
            or address.is_multicast or address.is_reserved or address.is_unspecified
        ):
            raise WebReadError("为保护本机数据，禁止读取局域网、回环或保留地址")
    return parsed.geturl()


class _SafeRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_public_url(urljoin(req.full_url, newurl))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _ArticleParser(HTMLParser):
    BLOCKED = {"script", "style", "noscript", "svg", "canvas", "iframe"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden_depth = 0
        self.in_title = False
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs):
        tag = tag.lower()
        if tag in self.BLOCKED:
            self.hidden_depth += 1
        if tag == "title":
            self.in_title = True
        if tag == "meta":
            values = {str(key).lower(): str(value or "") for key, value in attrs}
            key = (values.get("name") or values.get("property") or values.get("itemprop") or "").lower()
            if key and values.get("content"):
                self.meta[key] = values["content"].strip()
        if tag in {"p", "div", "article", "section", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self.text_parts.append("\n")

    def handle_endtag(self, tag: str):
        tag = tag.lower()
        if tag in self.BLOCKED and self.hidden_depth:
            self.hidden_depth -= 1
        if tag == "title":
            self.in_title = False
        if tag in {"p", "div", "article", "section", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self.text_parts.append("\n")

    def handle_data(self, data: str):
        if self.hidden_depth:
            return
        value = re.sub(r"\s+", " ", data).strip()
        if not value:
            return
        if self.in_title:
            self.title_parts.append(value)
        self.text_parts.append(value + " ")

    def result(self) -> dict[str, str]:
        title = " ".join(self.title_parts).strip()
        text = "\n".join(
            line.strip() for line in re.sub(r"[ \t]+", " ", "".join(self.text_parts)).splitlines()
            if line.strip()
        )
        published = next(
            (
                self.meta[key] for key in (
                    "article:published_time", "datepublished", "pubdate", "publishdate", "date"
                ) if self.meta.get(key)
            ),
            "",
        )
        return {"title": title, "content_text": text, "published_at": published}


def _decode_body(raw: bytes, content_type: str) -> str:
    charset_match = re.search(r"charset\s*=\s*['\"]?([\w.-]+)", content_type, re.I)
    candidates = [charset_match.group(1)] if charset_match else []
    candidates.extend(["utf-8", "gb18030"])
    for encoding in candidates:
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def fetch_public_webpage(url: str) -> dict[str, Any]:
    safe_url = _validate_public_url(url)
    request = Request(
        safe_url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MHGrowthAssistant/0.8.5",
            "Accept": "text/html,text/plain;q=0.9,*/*;q=0.1",
        },
    )
    opener = build_opener(_SafeRedirectHandler())
    try:
        with opener.open(request, timeout=WEB_TIMEOUT_SECONDS) as response:
            final_url = _validate_public_url(response.geturl())
            content_type = str(response.headers.get("Content-Type") or "")
            if not any(token in content_type.lower() for token in ("text/html", "text/plain", "application/xhtml")):
                raise WebReadError(f"网页内容类型不支持：{content_type or '未标明'}")
            raw = response.read(MAX_WEB_BYTES + 1)
            if len(raw) > MAX_WEB_BYTES:
                raise WebReadError("网页正文超过2MB安全上限")
            html = _decode_body(raw, content_type)
            parser = _ArticleParser()
            parser.feed(html)
            parsed = parser.result()
            if len(parsed["content_text"]) < 40:
                raise WebReadError("网页没有提取到足够正文")
            site_name = urlparse(final_url).hostname or ""
            summary = parsed["content_text"][:500]
            return {
                "requested_url": safe_url,
                "final_url": final_url,
                "site_name": site_name,
                "title": parsed["title"] or site_name,
                "published_at": parsed["published_at"],
                "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "content_hash": hashlib.sha256(parsed["content_text"].encode("utf-8")).hexdigest(),
                "content_text": parsed["content_text"],
                "summary": summary,
                "http_status": int(getattr(response, "status", 200)),
                "status": "FETCHED",
                "error_text": "",
            }
    except (HTTPError, URLError, OSError) as exc:
        raise WebReadError(f"网页读取失败：{exc}") from exc


class WebKnowledgeLearningService:
    def __init__(
        self,
        runtime_repository: RuntimeKnowledgeRepository,
        game_rule_repository: GameRuleRepository,
        *,
        fetcher: Callable[[str], Mapping[str, Any]] = fetch_public_webpage,
    ):
        self.runtime_repository = runtime_repository
        self.game_rule_repository = game_rule_repository
        self.fetcher = fetcher

    def read_url(
        self,
        url: str,
        *,
        target_library: str = "GUIDE",
        source_trust_level: str = "C",
        category: str = "",
        origin_url: str = "",
        parent_url: str = "",
    ) -> dict[str, Any]:
        page = dict(self.fetcher(str(url).strip()))
        return self._store_page(
            page,
            url=url,
            target_library=target_library,
            source_trust_level=source_trust_level,
            category=category,
            origin_url=origin_url,
            parent_url=parent_url,
        )

    def read_rendered_page(
        self,
        url: str,
        *,
        title: str,
        content_text: str,
        target_library: str = "GUIDE",
        source_trust_level: str = "C",
        category: str = "",
        origin_url: str = "",
        parent_url: str = "",
    ) -> dict[str, Any]:
        """Create a review candidate from the page currently rendered by WebView2.

        Using the rendered DOM is important for script-generated article pages and
        guarantees that AI reading follows the exact child URL visible in the
        address bar.  The remote page is never given a Python or database API.
        """

        safe_url = _validate_public_url(str(url).strip())
        clean_text = "\n".join(
            row.strip()
            for row in re.sub(r"[ \t]+", " ", str(content_text or "")).splitlines()
            if row.strip()
        )
        if len(clean_text) < 40:
            raise WebReadError("当前网页没有提取到足够正文")
        encoded = clean_text.encode("utf-8")
        if len(encoded) > MAX_WEB_BYTES:
            clean_text = encoded[:MAX_WEB_BYTES].decode("utf-8", errors="ignore")
        page = {
            "requested_url": safe_url,
            "final_url": safe_url,
            "site_name": urlparse(safe_url).hostname or "",
            "title": str(title or "").strip() or (urlparse(safe_url).hostname or "未命名网页"),
            "published_at": "",
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "content_hash": hashlib.sha256(clean_text.encode("utf-8")).hexdigest(),
            "content_text": clean_text,
            "summary": clean_text[:500],
            "http_status": 200,
            "status": "FETCHED",
            "error_text": "",
        }
        return self._store_page(
            page,
            url=safe_url,
            target_library=target_library,
            source_trust_level=source_trust_level,
            category=category,
            origin_url=origin_url,
            parent_url=parent_url,
        )

    def _store_page(
        self,
        page: Mapping[str, Any],
        *,
        url: str,
        target_library: str,
        source_trust_level: str,
        category: str,
        origin_url: str,
        parent_url: str,
    ) -> dict[str, Any]:
        target = str(target_library or "GUIDE").upper()
        if target not in {"GAME_RULE", "GUIDE", "PUBLIC"}:
            raise WebReadError("网页知识只能进入游戏规则库、攻略库或公共知识库候选区")
        page = dict(page)
        page["origin_url"] = str(origin_url or page.get("requested_url") or url)
        page["parent_url"] = str(parent_url or "")
        web_source_id = self.runtime_repository.save_web_source(page)
        kind = "RULE" if target == "GAME_RULE" else ("GUIDE" if target == "GUIDE" else "PUBLIC")
        candidate = self.runtime_repository.add_knowledge_candidate(
            {
                "candidate_kind": kind,
                "target_library": target,
                "title": page.get("title") or "未命名网页资料",
                "content": page.get("content_text") or "",
                "summary": page.get("summary") or "",
                "source_type": "网页读取",
                "source_url": page.get("final_url") or page.get("requested_url") or url,
                "source_name": page.get("site_name") or "",
                "published_at": page.get("published_at") or "",
                "fetched_at": page.get("fetched_at") or "",
                "content_hash": page.get("content_hash") or "",
                "category": str(category or ""),
                "source_trust_level": str(source_trust_level or "C").upper(),
            },
            web_source_id=web_source_id,
        )
        candidate_id = int(candidate["knowledge_candidate_id"])
        # Plain AI reading follows the same document-level review contract as
        # WebView capture.  It has no image/DOM structure, but still keeps one
        # complete parent document and locally generated retrieval chunks.
        document_material = (
            f"{page.get('final_url') or page.get('requested_url') or url}|"
            f"{page.get('title') or ''}|{page.get('content_text') or ''}"
        )
        document_id = "WEBDOC-" + hashlib.sha256(
            document_material.encode("utf-8")
        ).hexdigest()[:24].upper()
        section = {
            "section_id": "section-001", "title": page.get("title") or "网页正文",
            "level": 1, "paragraphs": [row for row in str(page.get("content_text") or "").splitlines() if row.strip()],
        }
        chunks = _web_document_chunks(
            document_id, str(page.get("title") or "网页正文"),
            str(page.get("content_text") or ""),
        )
        self.runtime_repository.save_knowledge_document({
            "document_id": document_id,
            "knowledge_candidate_id": candidate_id,
            "title": page.get("title") or "未命名网页资料",
            "source_platform": page.get("site_name") or "WEB",
            "source_url": page.get("final_url") or page.get("requested_url") or url,
            "published_at": page.get("published_at") or "",
            "captured_at": page.get("fetched_at") or "",
            "source_trust_level": str(source_trust_level or "C").upper(),
            "category": str(category or ""),
            "full_text": page.get("content_text") or "",
            "structured_summary": page.get("summary") or "",
            "core_conclusions": _web_core_conclusions(page.get("content_text") or ""),
            "section_structure": [section],
            "content_hash": page.get("content_hash") or "",
            "review_status": "PENDING",
            "chunks": chunks,
        })
        return {
            "web_source_id": web_source_id,
            **candidate,
            "title": page.get("title") or "",
            "site_name": page.get("site_name") or "",
            "published_at": page.get("published_at") or "",
            "fetched_at": page.get("fetched_at") or "",
            "status": "PENDING",
            "source_trust_level": str(source_trust_level or "C").upper(),
            "category": str(category or ""),
            "origin_url": page["origin_url"],
            "subpage_url": page.get("final_url") or page.get("requested_url") or url,
            "parent_url": page["parent_url"],
            "core_content": self._core_content(page.get("content_text") or ""),
            "impact_analysis": self._impact_analysis(page.get("content_text") or ""),
            "safety": "仅生成候选知识；未审核前不进入正式知识上下文，不允许修改账号事实",
            "document_id": document_id,
            "review_unit": "WHOLE_DOCUMENT",
        }

    @staticmethod
    def _core_content(content: str, limit: int = 8) -> list[str]:
        rows = [
            re.sub(r"\s+", " ", row).strip()
            for row in re.split(r"[\r\n。！？]+", str(content or ""))
        ]
        meaningful = [row for row in rows if len(row) >= 12]
        return meaningful[:limit]

    @staticmethod
    def _impact_analysis(content: str) -> list[str]:
        text = str(content or "")
        impacts: list[str] = []
        for label, tokens in (
            ("可能影响门派与技能规则", ("门派调整", "技能调整", "经脉调整")),
            ("可能影响装备或角色适配规则", ("装备限制", "武器", "角色", "性别")),
            ("可能影响召唤兽规则", ("召唤兽", "宝宝", "资质", "成长")),
            ("可能影响公式或数值", ("公式", "伤害", "防御", "数值调整")),
            ("可能影响活动与玩法", ("活动", "副本", "玩法", "维护")),
        ):
            if any(token in text for token in tokens):
                impacts.append(label)
        return impacts or ["当前只完成正文提取；影响范围需人工审核后确认"]

    def review(
        self,
        candidate_id: int,
        *,
        approve: bool,
        note: str = "",
        structured_payload: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        result = self.runtime_repository.review_knowledge_candidate(
            int(candidate_id), decision="CONFIRM" if approve else "REJECT", note=note
        )
        applied_rule = None
        payload = dict(structured_payload or result.get("structured_payload") or {})
        if approve and result.get("target_library") == "GAME_RULE" and payload:
            applied_rule = self.game_rule_repository.apply_confirmed_candidate(
                payload, source=f"knowledge_candidate_id:{candidate_id}"
            )
        return {
            "knowledge_candidate_id": int(candidate_id),
            "status": result["status"],
            "applied_rule": applied_rule,
            "account_facts_modified": False,
        }
