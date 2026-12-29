from __future__ import annotations

import html
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import quote_plus
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from .web_learning import _validate_public_url


class PublicFormulaSearchAdapter:
    """Small, user-triggered public search adapter for review-only candidates."""

    def __init__(
        self,
        fetcher: Callable[[str], bytes] | None = None,
        *,
        result_limit: int = 8,
    ):
        self.fetcher = fetcher or self._fetch
        self.result_limit = max(1, min(int(result_limit), 10))

    @staticmethod
    def _fetch(url: str) -> bytes:
        safe = _validate_public_url(url)
        request = Request(
            safe,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MHAccountAdvisor/1.2",
                "Accept": "application/rss+xml,application/xml,text/xml;q=0.9,*/*;q=0.5",
            },
        )
        with urlopen(request, timeout=18) as response:
            return response.read(2 * 1024 * 1024)

    def search(self, question: str) -> list[dict[str, str]]:
        query = str(question or "").strip()
        if not query:
            return []
        search_url = (
            "https://www.bing.com/search?format=rss&q="
            + quote_plus(f"梦幻西游 {query} 公式 计算")
        )
        root = ElementTree.fromstring(self.fetcher(search_url))
        results: list[dict[str, str]] = []
        seen: set[str] = set()
        for item in root.findall(".//item"):
            title = html.unescape(str(item.findtext("title") or "")).strip()
            url = html.unescape(str(item.findtext("link") or "")).strip()
            excerpt = html.unescape(str(item.findtext("description") or "")).strip()
            if not url or not excerpt or url in seen:
                continue
            try:
                safe_url = _validate_public_url(url)
            except Exception:
                continue
            seen.add(safe_url)
            results.append(
                {"url": safe_url, "title": title or "公开资料公式候选", "excerpt": excerpt}
            )
            if len(results) >= self.result_limit:
                break
        return results
