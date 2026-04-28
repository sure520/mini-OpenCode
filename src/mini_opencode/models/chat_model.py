"""Chat model initialization with VLM (Vision Language Model) support.

This module provides:
1. init_chat_model() - Initialize model based on config
2. init_vlm_model() - Initialize vision-capable model
3. is_vlm_model() - Check if model supports vision
4. get_model_info() - Get current model capabilities
"""

from langchain_core.language_models import BaseChatModel
from langchain_deepseek import ChatDeepSeek
from langchain_openai.chat_models import ChatOpenAI

from mini_opencode.config import get_config_section

# VLM model name patterns for vision capability detection
VLM_MODEL_PATTERNS: list[str] = [
    # OpenAI
    "gpt-4o",
    "gpt-4-turbo",
    "gpt-4-vision",
    "o1-",
    "o3-",
    "o4-",
    # DeepSeek
    "deepseek-vl",
    # Kimi / Moonshot
    "kimi-vl",
    "moonshot-v1-8k-vision",
    # Doubao
    "doubao-vision",
    "doubao-1.5-vision",
    # Qwen
    "qwen-vl",
    "qwen2-vl",
    "qwen2.5-vl",
    "qvq-",
    "qwen3.5-plus",
    "qwen3.6-plus",
    # Claude
    "claude-3",
    "claude-4",
    # Gemini
    "gemini-",
    # GLM
    "glm-4v",
]


def is_vlm_model(model_name: str) -> bool:
    """Check if a model name indicates vision capability.

    Args:
        model_name: The model name to check.

    Returns:
        True if the model supports vision/multi-modal input.
    """
    model_lower = model_name.lower()
    return any(pattern in model_lower for pattern in VLM_MODEL_PATTERNS)


def get_model_info() -> dict[str, str | bool]:
    """Get current model information and capabilities.

    Returns:
        Dictionary with model name, type, and vision capability.
    """
    settings = get_config_section(["models", "chat_model"])
    if not settings:
        return {
            "model": "unknown",
            "type": "unknown",
            "is_vlm": False,
        }

    model_name = settings.get("model", "unknown")
    model_type = settings.get("type", "unknown")

    return {
        "model": model_name,
        "type": model_type,
        "is_vlm": is_vlm_model(model_name),
    }


def init_chat_model(vlm_enabled: bool = False) -> BaseChatModel:
    """Initialize the chat model client based on the configuration.

    The configuration is read from the `models/chat_model` section in `config.yaml`.
    Supports different model types like 'deepseek', 'doubao', and defaults to OpenAI-compatible.

    When vlm_enabled is True, checks if a separate VLM model is configured
    in `models/vlm_model` and uses it for vision tasks.

    Args:
        vlm_enabled: If True, prefer VLM model when available.

    Returns:
        BaseChatModel: An instance of a LangChain chat model.

    Raises:
        ValueError: If required configuration settings are missing.
    """
    # Try VLM model first if requested
    if vlm_enabled:
        vlm_model = _init_vlm_from_config()
        if vlm_model:
            return vlm_model

    settings = get_config_section(["models", "chat_model"])
    if not settings:
        raise ValueError(
            "The `models/chat_model` section in `config.yaml` is not found. "
            "Please check your configuration file."
        )

    model_name = settings.get("model")
    if not model_name:
        raise ValueError(
            "The `model` name is not specified in the `models/chat_model` section."
        )

    api_key = settings.get("api_key")
    if not api_key:
        raise ValueError(
            "The `api_key` is not specified in the `models/chat_model` section."
        )

    # Prepare settings for the model constructor
    rest_settings = settings.copy()
    model_type = rest_settings.pop("type", None)
    rest_settings.pop("model", None)
    rest_settings.pop("api_key", None)

    if model_type in ["deepseek", "kimi", "doubao"]:
        return ChatDeepSeek(model=model_name, api_key=api_key, **rest_settings)

    # Default to OpenAI for other types or if type is not specified
    return ChatOpenAI(model=model_name, api_key=api_key, **rest_settings)


def _init_vlm_from_config() -> BaseChatModel | None:
    """Try to initialize a VLM model from config.

    Checks `models/vlm_model` section in config.yaml.

    Returns:
        BaseChatModel if VLM config exists, None otherwise.
    """
    vlm_settings = get_config_section(["models", "vlm_model"])
    if not vlm_settings:
        return None

    model_name = vlm_settings.get("model")
    if not model_name:
        return None

    api_key = vlm_settings.get("api_key")
    if not api_key:
        return None

    rest_settings = vlm_settings.copy()
    model_type = rest_settings.pop("type", None)
    rest_settings.pop("model", None)
    rest_settings.pop("api_key", None)

    try:
        if model_type in ["deepseek", "kimi", "doubao"]:
            return ChatDeepSeek(model=model_name, api_key=api_key, **rest_settings)
        return ChatOpenAI(model=model_name, api_key=api_key, **rest_settings)
    except Exception:
        return None


def init_vlm_model() -> BaseChatModel | None:
    """Initialize a dedicated VLM model for multi-modal tasks.

    First checks `models/vlm_model` section, then falls back to
    the main chat_model if it supports vision.

    Returns:
        BaseChatModel if a vision model is available, None otherwise.
    """
    # Try dedicated VLM config
    vlm = _init_vlm_from_config()
    if vlm:
        return vlm

    # Check if main model supports vision
    settings = get_config_section(["models", "chat_model"])
    if not settings:
        return None

    model_name = settings.get("model", "")
    if is_vlm_model(model_name):
        return init_chat_model()

    return None


if __name__ == "__main__":
    chat_model = init_chat_model()
    print(chat_model.invoke("Hello!"))
