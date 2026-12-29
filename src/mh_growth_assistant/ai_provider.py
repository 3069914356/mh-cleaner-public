from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
import json
from typing import Any, Callable
from urllib import error as urlerror
from urllib import parse as urlparse
from urllib import request as urlrequest

from .provider_catalog import (
    ANTHROPIC_NATIVE,
    GEMINI_NATIVE,
    OPENAI_COMPATIBLE,
    provider_definition,
)


COMPATIBILITY_MODE_AUTO = "AUTO"
COMPATIBILITY_MODE_OPENAI = "OPENAI_STANDARD"
COMPATIBILITY_MODE_DEEPSEEK = "DEEPSEEK_COMPATIBLE"
COMPATIBILITY_MODES = frozenset(
    {
        COMPATIBILITY_MODE_AUTO,
        COMPATIBILITY_MODE_OPENAI,
        COMPATIBILITY_MODE_DEEPSEEK,
    }
)
COMPATIBILITY_MODE_LABELS = {
    COMPATIBILITY_MODE_AUTO: "自动兼容",
    COMPATIBILITY_MODE_OPENAI: "OpenAI标准",
    COMPATIBILITY_MODE_DEEPSEEK: "DeepSeek兼容",
}
COMPATIBILITY_MODE_CODES = {
    label: code for code, label in COMPATIBILITY_MODE_LABELS.items()
}


DEEPSEEK_PROFILE_TEMPLATE: dict[str, Any] = {
    "profile_name": "DeepSeek V4 PRO",
    "provider_name": "DeepSeek",
    "api_base_url": "https://api.deepseek.com",
    "model_name": "deepseek-v4-pro",
    "reasoning_effort": "high",
    "thinking_mode": "enabled",
    "compatibility_mode": COMPATIBILITY_MODE_AUTO,
    "temperature": 0.2,
    "max_output_tokens": 4000,
    "timeout_seconds": 90,
    "retry_count": 1,
    "extra_parameters": {},
}


def normalize_compatibility_mode(value: Any) -> str:
    text = str(value or COMPATIBILITY_MODE_AUTO).strip()
    normalized = COMPATIBILITY_MODE_CODES.get(text, text.upper())
    if normalized not in COMPATIBILITY_MODES:
        raise ValueError(f"不支持的接口兼容模式：{text}")
    return normalized


def adapt_messages_for_profile(
    profile: Mapping[str, Any],
    messages: Sequence[Mapping[str, str]],
) -> list[dict[str, Any]]:
    """Return provider-compatible messages without mutating the caller input."""

    mode = normalize_compatibility_mode(profile.get("compatibility_mode"))
    provider_name = str(profile.get("provider_name") or "").strip().casefold()
    deepseek_compatible = mode == COMPATIBILITY_MODE_DEEPSEEK or (
        mode == COMPATIBILITY_MODE_AUTO and "deepseek" in provider_name
    )
    prepared: list[dict[str, Any]] = []
    for source in messages:
        message = dict(source)
        if deepseek_compatible and str(message.get("role") or "").casefold() == "developer":
            message["role"] = "system"
        prepared.append(message)
    return prepared


class ModelCallError(RuntimeError):
    """Safe, user-facing model call error that never includes an API key."""


class ModelContentUnavailableError(ModelCallError):
    """The provider completed without public answer text.

    ``reasoning_content`` is deliberately never retained.  Only its character
    count and the provider finish metadata are exposed so the orchestration
    layer can compact and retry without leaking hidden reasoning.
    """

    def __init__(
        self,
        message: str,
        *,
        finish_reason: str = "",
        usage: Mapping[str, int] | None = None,
        reasoning_chars: int = 0,
        response_model: str = "",
        streamed: bool = False,
    ) -> None:
        super().__init__(message)
        self.finish_reason = str(finish_reason or "")
        self.usage = dict(usage or {})
        self.reasoning_chars = int(reasoning_chars or 0)
        self.response_model = str(response_model or "")
        self.streamed = bool(streamed)


def _safe_error(exc: Exception, api_key: str) -> str:
    detail = str(exc or "").replace(str(api_key or ""), "[API_KEY_REDACTED]")
    detail = " ".join(detail.split())[:500]
    return f"{type(exc).__name__}: {detail}" if detail else type(exc).__name__


def _response_value(response: Any, key: str, default: Any = None) -> Any:
    if isinstance(response, Mapping):
        return response.get(key, default)
    return getattr(response, key, default)


class AIProvider(ABC):
    @abstractmethod
    def chat(
        self,
        profile: Mapping[str, Any],
        api_key: str,
        messages: Sequence[Mapping[str, str]],
        *,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
        on_delta: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        raise NotImplementedError

    def test_connection(self, profile: Mapping[str, Any], api_key: str) -> dict[str, Any]:
        # DeepSeek's fast models may still consume a small reasoning prelude
        # before emitting ``content``.  Sixteen tokens can therefore produce a
        # technically successful response with no visible text.  Keep the
        # prompt tiny but reserve enough output for a deterministic short reply.
        connection_tokens = 128
        result = self.chat(
            profile,
            api_key,
            (
                {"role": "developer", "content": "只回复：连接成功"},
                {"role": "user", "content": "连接测试"},
            ),
            max_output_tokens=connection_tokens,
            temperature=0,
        )
        return {
            "ok": True,
            "response_model": result["response_model"],
            "finish_reason": result["finish_reason"],
            "usage": result["usage"],
        }


class OpenAICompatibleProvider(AIProvider):
    """OpenAI SDK-backed provider for Chat Completions compatible endpoints."""

    def __init__(self, openai_factory: Callable[..., Any] | None = None):
        self.openai_factory = openai_factory

    def _client(self, profile: Mapping[str, Any], api_key: str) -> Any:
        factory = self.openai_factory
        if factory is None:
            try:
                from openai import OpenAI
            except ImportError as exc:  # pragma: no cover - installation failure path
                raise ModelCallError("缺少OpenAI SDK，请重新安装程序依赖") from exc
            factory = OpenAI
        return factory(
            api_key=api_key,
            base_url=str(profile["api_base_url"]).rstrip("/"),
            timeout=float(profile.get("timeout_seconds", 90)),
            max_retries=int(profile.get("retry_count", 1)),
        )

    def _request_parameters(
        self,
        profile: Mapping[str, Any],
        messages: Sequence[Mapping[str, str]],
        *,
        max_output_tokens: int | None,
        temperature: float | None,
    ) -> dict[str, Any]:
        parameters: dict[str, Any] = {
            "model": str(profile["model_name"]),
            "messages": adapt_messages_for_profile(profile, messages),
            "max_tokens": int(max_output_tokens or profile.get("max_output_tokens", 4000)),
            "stream": False,
            "temperature": (
                float(profile.get("temperature", 0.2))
                if temperature is None
                else float(temperature)
            ),
        }
        protected = {"model", "messages", "stream", "api_key", "authorization"}
        for key, value in dict(profile.get("extra_parameters") or {}).items():
            if key not in protected:
                parameters[key] = value
        return parameters

    def chat(
        self,
        profile: Mapping[str, Any],
        api_key: str,
        messages: Sequence[Mapping[str, str]],
        *,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
        on_delta: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        if not str(api_key or "").strip():
            raise ModelCallError("API Key为空")
        try:
            client = self._client(profile, api_key)
            parameters = self._request_parameters(
                profile,
                messages,
                max_output_tokens=max_output_tokens,
                temperature=temperature,
            )
            if on_delta is not None:
                parameters["stream"] = True
                stream = client.chat.completions.create(**parameters)
                parts: list[str] = []
                pending_delta: list[str] = []
                finish_reason = ""
                response_model = str(profile["model_name"])
                usage: dict[str, int] = {}
                reasoning_chars = 0
                for chunk in stream:
                    response_model = str(
                        _response_value(chunk, "model", response_model) or response_model
                    )
                    choices = _response_value(chunk, "choices", []) or []
                    if choices:
                        first = choices[0]
                        delta = _response_value(first, "delta", {}) or {}
                        piece = _response_value(delta, "content", "") or ""
                        reasoning_piece = _response_value(
                            delta, "reasoning_content", ""
                        ) or ""
                        if isinstance(reasoning_piece, str):
                            reasoning_chars += len(reasoning_piece)
                        if isinstance(piece, str) and piece:
                            parts.append(piece)
                            pending_delta.append(piece)
                            joined = "".join(pending_delta)
                            if len(joined) >= 40 or "\n" in joined:
                                on_delta(joined)
                                pending_delta.clear()
                        finish_reason = str(
                            _response_value(first, "finish_reason", finish_reason)
                            or finish_reason
                        )
                    usage_value = _response_value(chunk, "usage", {}) or {}
                    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                        value = _response_value(usage_value, key)
                        if isinstance(value, (int, float)):
                            usage[key] = int(value)
                if pending_delta:
                    on_delta("".join(pending_delta))
                content = "".join(parts).strip()
                if not content:
                    raise ModelContentUnavailableError(
                        "模型流式响应没有可用文字",
                        finish_reason=finish_reason,
                        usage=usage,
                        reasoning_chars=reasoning_chars,
                        response_model=response_model,
                        streamed=True,
                    )
                return {
                    "content": content,
                    "response_model": response_model,
                    "finish_reason": finish_reason,
                    "usage": usage,
                    "streamed": True,
                    "reasoning_chars": reasoning_chars,
                }
            response = client.chat.completions.create(**parameters)
            choices = _response_value(response, "choices", []) or []
            if not choices:
                raise ModelCallError("模型响应没有choices内容")
            first = choices[0]
            message = _response_value(first, "message", {}) or {}
            content = _response_value(message, "content", "")
            usage_value = _response_value(response, "usage", {}) or {}
            usage: dict[str, int] = {}
            for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                value = _response_value(usage_value, key)
                if isinstance(value, (int, float)):
                    usage[key] = int(value)
            finish_reason = str(_response_value(first, "finish_reason", "") or "")
            response_model = str(
                _response_value(response, "model", profile["model_name"])
                or profile["model_name"]
            )
            reasoning_value = _response_value(message, "reasoning_content", "") or ""
            reasoning_chars = len(reasoning_value) if isinstance(reasoning_value, str) else 0
            if not isinstance(content, str) or not content.strip():
                raise ModelContentUnavailableError(
                    "模型响应没有可用文字",
                    finish_reason=finish_reason,
                    usage=usage,
                    reasoning_chars=reasoning_chars,
                    response_model=response_model,
                    streamed=False,
                )
            return {
                "content": content.strip(),
                "response_model": response_model,
                "finish_reason": finish_reason,
                "usage": usage,
                "reasoning_chars": reasoning_chars,
            }
        except ModelCallError:
            raise
        except Exception as exc:
            raise ModelCallError(_safe_error(exc, api_key)) from exc

    def list_models(
        self,
        profile: Mapping[str, Any],
        api_key: str,
    ) -> list[dict[str, Any]]:
        """Read the provider's advertised models through the SDK.

        Only public model metadata is returned.  The API key stays in the
        encrypted profile store and is never included in results or errors.
        """

        if not str(api_key or "").strip():
            raise ModelCallError("API Key为空")
        try:
            response = self._client(profile, api_key).models.list()
            rows = _response_value(response, "data", response) or []
            results: list[dict[str, Any]] = []
            for row in rows:
                model_id = str(_response_value(row, "id", "") or "").strip()
                if not model_id:
                    continue
                results.append(
                    {
                        "model_id": model_id,
                        "model_name": model_id,
                        "owned_by": str(_response_value(row, "owned_by", "") or ""),
                        "provider_created_at": _response_value(row, "created"),
                    }
                )
            if not results:
                raise ModelCallError("模型接口没有返回可用模型")
            return results
        except ModelCallError:
            raise
        except Exception as exc:
            raise ModelCallError(_safe_error(exc, api_key)) from exc


class DeepSeekProvider(OpenAICompatibleProvider):
    """DeepSeek official OpenAI SDK request shape with thinking support."""

    def _request_parameters(
        self,
        profile: Mapping[str, Any],
        messages: Sequence[Mapping[str, str]],
        *,
        max_output_tokens: int | None,
        temperature: float | None,
    ) -> dict[str, Any]:
        parameters = super()._request_parameters(
            profile,
            messages,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
        reasoning_effort = str(profile.get("reasoning_effort") or "").strip()
        if reasoning_effort:
            parameters["reasoning_effort"] = reasoning_effort
        thinking_enabled = (
            str(profile.get("thinking_mode") or "disabled").lower() == "enabled"
        )
        if thinking_enabled:
            # DeepSeek documents temperature as ignored in thinking mode. Do not
            # send a misleading parameter; keep the saved value for other models.
            parameters.pop("temperature", None)
            extra_body = dict(parameters.get("extra_body") or {})
            thinking = dict(extra_body.get("thinking") or {})
            thinking["type"] = "enabled"
            extra_body["thinking"] = thinking
            parameters["extra_body"] = extra_body
        else:
            # Saved DeepSeek profiles may still contain an old
            # extra_parameters.extra_body.thinking entry.  A compact retry
            # explicitly disables hidden reasoning, so the saved extra body
            # must not silently turn it back on.  DeepSeek-compatible V4
            # gateways may default reasoning models back to thinking mode
            # when the field is omitted, therefore send an explicit disabled
            # value for DeepSeek profiles.
            extra_body = dict(parameters.get("extra_body") or {})
            extra_body["thinking"] = {"type": "disabled"}
            parameters["extra_body"] = extra_body
            parameters.pop("reasoning_effort", None)
        return parameters


class _JsonRestProvider(AIProvider):
    """Small stdlib REST base used for non-OpenAI compatible providers."""

    def _request_json(
        self,
        url: str,
        *,
        api_key: str,
        method: str = "GET",
        headers: Mapping[str, str] | None = None,
        payload: Mapping[str, Any] | None = None,
        timeout: float = 90,
    ) -> dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        request = urlrequest.Request(
            url,
            data=body,
            method=method,
            headers={"Content-Type": "application/json", **dict(headers or {})},
        )
        try:
            with urlrequest.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw or "{}")
            if not isinstance(parsed, dict):
                raise ModelCallError("模型接口返回格式不是JSON对象")
            return parsed
        except urlerror.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise ModelCallError(_safe_error(RuntimeError(f"HTTP {exc.code}: {detail}"), api_key)) from exc
        except ModelCallError:
            raise
        except Exception as exc:
            raise ModelCallError(_safe_error(exc, api_key)) from exc


def _native_message_parts(
    messages: Sequence[Mapping[str, str]],
) -> tuple[str, list[dict[str, str]]]:
    system_parts: list[str] = []
    rows: list[dict[str, str]] = []
    for source in messages:
        role = str(source.get("role") or "user").casefold()
        content = str(source.get("content") or "")
        if role in {"system", "developer"}:
            if content:
                system_parts.append(content)
            continue
        if role not in {"user", "assistant"}:
            role = "user"
        rows.append({"role": role, "content": content})
    return "\n\n".join(system_parts), rows


class AnthropicProvider(_JsonRestProvider):
    def _headers(self, api_key: str) -> dict[str, str]:
        return {"x-api-key": api_key, "anthropic-version": "2023-06-01"}

    def list_models(self, profile: Mapping[str, Any], api_key: str) -> list[dict[str, Any]]:
        payload = self._request_json(
            str(profile["api_base_url"]).rstrip("/") + "/v1/models",
            api_key=api_key,
            headers=self._headers(api_key),
            timeout=float(profile.get("timeout_seconds", 90)),
        )
        results = []
        for row in payload.get("data") or []:
            model_id = str(row.get("id") or "").strip()
            if model_id:
                results.append({
                    "model_id": model_id,
                    "model_name": str(row.get("display_name") or model_id),
                    "owned_by": "Anthropic",
                    "provider_created_at": row.get("created_at"),
                })
        if not results:
            raise ModelCallError("Anthropic接口没有返回可用模型")
        return results

    def chat(
        self, profile: Mapping[str, Any], api_key: str,
        messages: Sequence[Mapping[str, str]], *,
        max_output_tokens: int | None = None, temperature: float | None = None,
        on_delta: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        system, rows = _native_message_parts(messages)
        payload: dict[str, Any] = {
            "model": str(profile["model_name"]),
            "messages": rows,
            "max_tokens": int(max_output_tokens or profile.get("max_output_tokens", 4000)),
            "temperature": float(profile.get("temperature", 0.2) if temperature is None else temperature),
        }
        if system:
            payload["system"] = system
        response = self._request_json(
            str(profile["api_base_url"]).rstrip("/") + "/v1/messages",
            api_key=api_key, method="POST", headers=self._headers(api_key), payload=payload,
            timeout=float(profile.get("timeout_seconds", 90)),
        )
        content = "".join(
            str(item.get("text") or "") for item in response.get("content") or []
            if str(item.get("type") or "") == "text"
        ).strip()
        if not content:
            raise ModelContentUnavailableError(
                "Anthropic响应没有可用文字",
                finish_reason=str(response.get("stop_reason") or ""),
                response_model=str(response.get("model") or profile["model_name"]),
            )
        if on_delta is not None:
            on_delta(content)
        raw_usage = response.get("usage") or {}
        input_tokens = int(raw_usage.get("input_tokens") or 0)
        output_tokens = int(raw_usage.get("output_tokens") or 0)
        return {
            "content": content,
            "response_model": str(response.get("model") or profile["model_name"]),
            "response_provider": "Claude / Anthropic",
            "finish_reason": str(response.get("stop_reason") or ""),
            "usage": {
                "prompt_tokens": input_tokens,
                "completion_tokens": output_tokens,
                "total_tokens": input_tokens + output_tokens,
            },
            "streamed": False,
        }


class GeminiProvider(_JsonRestProvider):
    @staticmethod
    def _key_url(url: str, api_key: str) -> str:
        separator = "&" if "?" in url else "?"
        return url + separator + urlparse.urlencode({"key": api_key})

    def list_models(self, profile: Mapping[str, Any], api_key: str) -> list[dict[str, Any]]:
        url = self._key_url(str(profile["api_base_url"]).rstrip("/") + "/models", api_key)
        payload = self._request_json(
            url, api_key=api_key, timeout=float(profile.get("timeout_seconds", 90))
        )
        results = []
        for row in payload.get("models") or []:
            raw_id = str(row.get("name") or "").strip()
            model_id = raw_id.removeprefix("models/")
            methods = set(row.get("supportedGenerationMethods") or [])
            if model_id and (not methods or "generateContent" in methods):
                results.append({
                    "model_id": model_id,
                    "model_name": str(row.get("displayName") or model_id),
                    "owned_by": "Google",
                    "provider_created_at": None,
                    "context_length": row.get("inputTokenLimit"),
                })
        if not results:
            raise ModelCallError("Gemini接口没有返回可用生成模型")
        return results

    def chat(
        self, profile: Mapping[str, Any], api_key: str,
        messages: Sequence[Mapping[str, str]], *,
        max_output_tokens: int | None = None, temperature: float | None = None,
        on_delta: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        system, rows = _native_message_parts(messages)
        contents = [
            {
                "role": "model" if row["role"] == "assistant" else "user",
                "parts": [{"text": row["content"]}],
            }
            for row in rows
        ]
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": float(profile.get("temperature", 0.2) if temperature is None else temperature),
                "maxOutputTokens": int(max_output_tokens or profile.get("max_output_tokens", 4000)),
            },
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        model_id = str(profile["model_name"]).removeprefix("models/")
        url = self._key_url(
            str(profile["api_base_url"]).rstrip("/")
            + f"/models/{urlparse.quote(model_id, safe='-_.')}:generateContent",
            api_key,
        )
        response = self._request_json(
            url, api_key=api_key, method="POST", payload=payload,
            timeout=float(profile.get("timeout_seconds", 90)),
        )
        candidates = response.get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        content = "".join(str(item.get("text") or "") for item in parts).strip()
        if not content:
            raise ModelContentUnavailableError(
                "Gemini响应没有可用文字",
                finish_reason=str((candidates[0] if candidates else {}).get("finishReason") or ""),
                response_model=model_id,
            )
        if on_delta is not None:
            on_delta(content)
        raw_usage = response.get("usageMetadata") or {}
        prompt = int(raw_usage.get("promptTokenCount") or 0)
        completion = int(raw_usage.get("candidatesTokenCount") or 0)
        return {
            "content": content,
            "response_model": model_id,
            "response_provider": "Gemini / Google",
            "finish_reason": str((candidates[0] if candidates else {}).get("finishReason") or ""),
            "usage": {
                "prompt_tokens": prompt,
                "completion_tokens": completion,
                "total_tokens": int(raw_usage.get("totalTokenCount") or prompt + completion),
            },
            "streamed": False,
        }


class AIProviderManager:
    """Single entry point for all configured-model calls."""

    def __init__(self, openai_factory: Callable[..., Any] | None = None):
        self.openai_factory = openai_factory

    def provider_for(self, profile: Mapping[str, Any]) -> AIProvider:
        provider_kind = str(profile.get("provider_kind") or "").strip().upper()
        if not provider_kind:
            provider_kind = provider_definition(
                str(profile.get("provider_name") or "custom")
            ).provider_kind
        if provider_kind == ANTHROPIC_NATIVE:
            return AnthropicProvider()
        if provider_kind == GEMINI_NATIVE:
            return GeminiProvider()
        provider_name = str(profile.get("provider_name") or "").strip().lower()
        if provider_name == "deepseek" or "deepseek" in provider_name:
            return DeepSeekProvider(self.openai_factory)
        return OpenAICompatibleProvider(self.openai_factory)

    def chat(
        self,
        profile: Mapping[str, Any],
        api_key: str,
        messages: Sequence[Mapping[str, str]],
        *,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
        on_delta: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        result = self.provider_for(profile).chat(
            profile,
            api_key,
            messages,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
            on_delta=on_delta,
        )
        result.setdefault("response_provider", str(profile.get("provider_name") or "AI"))
        return result

    def test_connection(self, profile: Mapping[str, Any], api_key: str) -> dict[str, Any]:
        return self.provider_for(profile).test_connection(profile, api_key)

    def list_models(
        self,
        profile: Mapping[str, Any],
        api_key: str,
    ) -> list[dict[str, Any]]:
        provider = self.provider_for(profile)
        list_method = getattr(provider, "list_models", None)
        if list_method is None:
            raise ModelCallError("当前供应商暂不支持读取模型列表")
        return list_method(profile, api_key)
