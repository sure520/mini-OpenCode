"""Shared LLM factory for component-level evaluation scripts.

All evaluation LLM calls (agent-under-test, judge scoring, data generation) go
through :func:`build_eval_model` so they use a single configured model and the
model spec can be recorded in every result JSON. Defaults to ``deepseek-v4-flash``
per the P4 plan (§9 model selection).

This module reads credentials from the environment (``.env`` is loaded lazily).
It intentionally does not depend on the production model gateway, which is tuned
for the interactive agent rather than headless single-turn evaluation.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from langchain_core.language_models import BaseChatModel

DEFAULT_EVAL_MODEL = "deepseek-v4-flash"
_DEEPSEEK_API_BASE = "https://api.deepseek.com"
_REPO_ROOT = Path(__file__).resolve().parents[2]


def _ensure_env_loaded() -> None:
    """Load ``.env`` from the repo root if credentials are absent."""
    if os.environ.get("DEEPSEEK_API_KEY"):
        return
    try:
        from dotenv import load_dotenv

        env_path = _REPO_ROOT / ".env"
        if env_path.exists():
            load_dotenv(str(env_path))
    except Exception:
        # Best-effort; the caller surfaces a clear error if the key is missing.
        pass


@lru_cache(maxsize=8)
def build_eval_model(
    model: str = DEFAULT_EVAL_MODEL,
    temperature: float = 0.0,
    max_tokens: int = 2048,
) -> BaseChatModel:
    """Build a chat model for evaluation, cached per (model, temp, max_tokens).

    Args:
        model: DeepSeek model spec (default ``deepseek-v4-flash``).
        temperature: Sampling temperature (0 for deterministic scoring).
        max_tokens: Response cap.

    Returns:
        A configured :class:`~langchain_core.language_models.BaseChatModel`.

    Raises:
        RuntimeError: When ``DEEPSEEK_API_KEY`` is not available.
    """
    _ensure_env_loaded()
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        raise RuntimeError(
            "DEEPSEEK_API_KEY is not set; evaluation LLM calls require it "
            "(set it in .env or the environment)."
        )
    from langchain_deepseek import ChatDeepSeek

    return ChatDeepSeek(
        model=model,
        api_key=api_key,
        api_base=_DEEPSEEK_API_BASE,
        temperature=temperature,
        max_tokens=max_tokens,
    )


def eval_model_available(model: str = DEFAULT_EVAL_MODEL) -> bool:
    """Return ``True`` when an evaluation model can be constructed."""
    try:
        build_eval_model(model)
        return True
    except Exception:
        return False
