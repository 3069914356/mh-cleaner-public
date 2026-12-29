"""Backward-compatible imports for the unified AI provider layer."""

from .ai_provider import AIProviderManager, ModelCallError


class OpenAICompatibleClient(AIProviderManager):
    """Compatibility alias; all calls now go through AIProviderManager."""
