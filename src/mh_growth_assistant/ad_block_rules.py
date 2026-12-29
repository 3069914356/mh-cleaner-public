from __future__ import annotations

"""Conservative, updateable ad and popup rules for the native browser."""

import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlparse


DEFAULT_RULES: dict[str, Any] = {
    "version": 1,
    "enabled_by_default": True,
    "whitelisted_domains": ["xyq.163.com"],
    "blocked_domains": [
        "doubleclick.net",
        "googlesyndication.com",
        "googleadservices.com",
    ],
    "blocked_url_keywords": [
        "/popunder/",
        "adservice",
        "adclick",
        "clickad",
        "popupad",
    ],
    "explicit_ad_selectors": [
        "[data-ad]",
        "[data-advertisement]",
        "[class~='advertisement']",
        "[id~='advertisement']",
        "[class*='ad-popup']",
        "[id*='ad-popup']",
        "[class*='popup-ad']",
        "[id*='popup-ad']",
        "[class*='float-ad']",
        "[id*='float-ad']",
        "[class*='floating-ad']",
        "[id*='floating-ad']",
        "[class*='download-app']",
        "[id*='download-app']",
        "iframe[src*='doubleclick']",
        "iframe[src*='googlesyndication']",
        "iframe[src*='adservice']",
    ],
    "ad_text_keywords": [
        "广告",
        "商业推广",
        "推广内容",
        "下载app",
        "立即下载",
        "关注公众号",
        "扫码关注",
        "营销活动",
    ],
    "close_texts": ["关闭", "×", "✕", "不再提示", "稍后", "取消"],
    "important_text_keywords": ["维护公告", "系统公告", "官方公告", "安全提示", "登录"],
}


def _merge_rules(base: dict[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    result = deepcopy(base)
    for key, value in dict(override).items():
        if value is not None:
            result[key] = value
    return result


def load_ad_block_rules(project_root: Path | None = None) -> dict[str, Any]:
    """Load bundled rules and an optional user-maintained project override."""

    rules = deepcopy(DEFAULT_RULES)
    bundled = Path(__file__).resolve().with_name("ad_block_rules.json")
    candidates = [bundled]
    if project_root is not None:
        candidates.append(Path(project_root) / "data" / "config" / "ad_block_rules.json")
    for path in candidates:
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(payload, Mapping):
            rules = _merge_rules(rules, payload)
    return rules


def domain_matches(hostname: str, patterns: list[str]) -> bool:
    host = str(hostname or "").lower().strip(".")
    return any(host == pattern.lower().strip(".") or host.endswith("." + pattern.lower().strip(".")) for pattern in patterns)


def is_whitelisted_url(url: str, rules: Mapping[str, Any]) -> bool:
    return domain_matches(
        urlparse(str(url or "")).hostname or "",
        list(rules.get("whitelisted_domains") or []),
    )


def is_blocked_ad_url(url: str, rules: Mapping[str, Any]) -> bool:
    value = str(url or "").lower()
    parsed = urlparse(value)
    if domain_matches(parsed.hostname or "", list(rules.get("blocked_domains") or [])):
        return True
    return any(str(token).lower() in value for token in rules.get("blocked_url_keywords") or [])
