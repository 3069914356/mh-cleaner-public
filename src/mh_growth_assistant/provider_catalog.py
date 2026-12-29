from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


OPENAI_COMPATIBLE = "OPENAI_COMPATIBLE"
ANTHROPIC_NATIVE = "ANTHROPIC_NATIVE"
GEMINI_NATIVE = "GEMINI_NATIVE"


@dataclass(frozen=True)
class ProviderDefinition:
    key: str
    display_name: str
    api_base_url: str
    provider_kind: str
    auth_scheme: str
    description: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


PROVIDER_DEFINITIONS: tuple[ProviderDefinition, ...] = (
    ProviderDefinition(
        "deepseek", "DeepSeek", "https://api.deepseek.com",
        OPENAI_COMPATIBLE, "BEARER", "DeepSeek官方OpenAI兼容接口",
    ),
    ProviderDefinition(
        "openai", "OpenAI", "https://api.openai.com/v1",
        OPENAI_COMPATIBLE, "BEARER", "OpenAI官方接口",
    ),
    ProviderDefinition(
        "anthropic", "Claude / Anthropic", "https://api.anthropic.com",
        ANTHROPIC_NATIVE, "X_API_KEY", "Anthropic Messages原生接口",
    ),
    ProviderDefinition(
        "gemini", "Gemini / Google", "https://generativelanguage.googleapis.com/v1beta",
        GEMINI_NATIVE, "QUERY_API_KEY", "Google Gemini原生接口",
    ),
    ProviderDefinition(
        "qwen", "通义千问", "https://dashscope.aliyuncs.com/compatible-mode/v1",
        OPENAI_COMPATIBLE, "BEARER", "阿里云百炼OpenAI兼容接口",
    ),
    ProviderDefinition(
        "zhipu", "智谱AI", "https://open.bigmodel.cn/api/paas/v4",
        OPENAI_COMPATIBLE, "BEARER", "智谱OpenAI兼容接口",
    ),
    ProviderDefinition(
        "kimi", "Kimi / Moonshot", "https://api.moonshot.cn/v1",
        OPENAI_COMPATIBLE, "BEARER", "Moonshot OpenAI兼容接口",
    ),
    ProviderDefinition(
        "doubao", "豆包 / 火山方舟", "https://ark.cn-beijing.volces.com/api/v3",
        OPENAI_COMPATIBLE, "BEARER", "火山方舟OpenAI兼容接口",
    ),
    ProviderDefinition(
        "custom", "自定义API", "",
        OPENAI_COMPATIBLE, "BEARER", "用户提供的OpenAI兼容接口",
    ),
)


_BY_KEY = {item.key: item for item in PROVIDER_DEFINITIONS}
_BY_DISPLAY = {item.display_name: item for item in PROVIDER_DEFINITIONS}


def list_provider_definitions() -> list[dict[str, Any]]:
    return [item.as_dict() for item in PROVIDER_DEFINITIONS]


def provider_definition(value: str) -> ProviderDefinition:
    text = str(value or "").strip()
    if text in _BY_KEY:
        return _BY_KEY[text]
    if text in _BY_DISPLAY:
        return _BY_DISPLAY[text]
    lowered = text.casefold()
    aliases = {
        "claude": "anthropic", "anthropic": "anthropic",
        "google": "gemini", "gemini": "gemini",
        "qwen": "qwen", "通义千问": "qwen",
        "智谱": "zhipu", "zhipu": "zhipu",
        "kimi": "kimi", "moonshot": "kimi",
        "豆包": "doubao", "doubao": "doubao", "火山方舟": "doubao",
        "openai": "openai", "deepseek": "deepseek",
    }
    for token, key in aliases.items():
        if token in lowered:
            return _BY_KEY[key]
    return _BY_KEY["custom"]


def normalize_provider_fields(payload: dict[str, Any]) -> dict[str, Any]:
    definition = provider_definition(
        str(payload.get("provider_key") or payload.get("provider_name") or "custom")
    )
    result = dict(payload)
    result.setdefault("provider_key", definition.key)
    result.setdefault("provider_name", definition.display_name)
    result.setdefault("provider_kind", definition.provider_kind)
    result.setdefault("auth_scheme", definition.auth_scheme)
    if not str(result.get("api_base_url") or "").strip():
        result["api_base_url"] = definition.api_base_url
    return result
