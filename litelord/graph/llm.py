"""
LLM factory with structured output support.

Wraps LangChain's chat models so every agent gets:
  - Structured Pydantic output (never raw strings for patch data)
  - Automatic provider selection from settings
  - Token usage forwarded for budget tracking
"""
from __future__ import annotations

import logging
from typing import Any, Optional, Type

from pydantic import BaseModel

from litelord.config import get_settings

logger = logging.getLogger(__name__)


def get_structured_llm(
    output_schema: Optional[Type[BaseModel]],
    temperature: float = 0.2,
    model: Optional[str] = None,
) -> Any:
    """Return a LangChain chat model, optionally bound to a Pydantic output schema.

    Args:
        output_schema: If provided, the model is bound with `.with_structured_output()`.
                       Pass None for nodes that return plain text (e.g. TestWriter).
        temperature: Lower = more deterministic. 0.2 is a good default for code tasks.
        model: Override the default model from settings.

    Returns:
        A LangChain Runnable.
    """
    settings = get_settings()
    model_name = model or settings.default_llm_model
    provider = settings.default_llm_provider.lower()

    if provider == "openai":
        from langchain_openai import ChatOpenAI
        llm = ChatOpenAI(
            model=model_name,
            temperature=temperature,
            api_key=settings.openai_api_key,  # type: ignore[arg-type]
        )
    elif provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        llm = ChatAnthropic(
            model=model_name,
            temperature=temperature,
            api_key=settings.anthropic_api_key,  # type: ignore[arg-type]
        )
    else:
        raise ValueError(f"Unknown LLM provider: {provider!r}. Use 'openai' or 'anthropic'.")

    if output_schema is not None:
        return llm.with_structured_output(output_schema)

    return llm
