"""Chat model initialization with VLM (Vision Language Model) support.

This module provides:
1. init_chat_model() - Initialize model based on config
2. init_chat_model_with_gateway() - Initialize model via gateway with capability routing
3. init_vlm_model() - Initialize vision-capable model
4. is_vlm_model() - Check if model supports vision
5. get_model_info() - Get current model capabilities
"""

from langchain_core.language_models import BaseChatModel
from langchain_deepseek import ChatDeepSeek
from langchain_openai.chat_models import ChatOpenAI

from mini_opencode.config import get_config_section
from mini_opencode.models.provider_profile import apply_provider_profile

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

    # ProviderProfile: 层叠注册的构造参数（config 显式值优先）
    spec = f"{model_type or 'openai'}:{model_name}"
    # 自定义 OpenAI 兼容网关（DashScope/kimi 等）普遍不支持 /responses 端点：
    # 除非用户在 config 中显式声明 use_responses_api，否则在存在自定义
    # api_base/base_url 时丢弃 profile 注入的该标志，避免行为漂移。
    custom_endpoint = bool(rest_settings.get("api_base") or rest_settings.get("base_url"))
    explicit_responses_api = "use_responses_api" in rest_settings
    rest_settings = apply_provider_profile(spec, rest_settings)
    if custom_endpoint and not explicit_responses_api:
        rest_settings.pop("use_responses_api", None)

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


def init_chat_model_with_gateway(
    agent_mode: str = "coding",
    has_images: bool = False,
) -> BaseChatModel:
    """Initialize chat model via model gateway with capability-aware routing.

    The gateway uses LiteLLM Router for intelligent routing, load balancing,
    and failover. It automatically selects models based on required capabilities.

    Args:
        agent_mode: Agent mode (coding, debugger, tester, manager).
        has_images: Whether the request contains images.

    Returns:
        BaseChatModel: An instance of a LangChain chat model.

    Raises:
        ValueError: If gateway is not configured or no capable model found.
    """
    from mini_opencode.services.model_gateway import get_model_gateway

    gateway_config = get_config_section(["models", "gateway"]) or {}
    if not gateway_config.get("enabled", False):
        raise ValueError(
            "Model gateway is not enabled. Set `models.gateway.enabled: true` in config.yaml "
            "or use init_chat_model() for legacy mode."
        )

    gateway = get_model_gateway()
    return gateway.get_model_for_request(
        agent_mode=agent_mode,
        has_images=has_images,
    )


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


def is_gateway_enabled() -> bool:
    """Check if model gateway is enabled in configuration.

    Returns:
        True if gateway is enabled, False otherwise.
    """
    gateway_config = get_config_section(["models", "gateway"]) or {}
    return bool(gateway_config.get("enabled", False))


def get_model_for_request(
    agent_mode: str = "coding",
    has_images: bool = False,
    vlm_enabled: bool = False,
) -> BaseChatModel:
    """Get appropriate model based on request content and configuration.

    This is a convenience function that automatically selects between
    gateway mode and legacy mode based on configuration.

    Args:
        agent_mode: Agent mode (coding, debugger, tester, manager).
        has_images: Whether the request contains images.
        vlm_enabled: Legacy VLM mode flag (used when gateway is disabled).

    Returns:
        BaseChatModel: An instance of a LangChain chat model.
    """
    if is_gateway_enabled():
        return init_chat_model_with_gateway(
            agent_mode=agent_mode,
            has_images=has_images,
        )
    else:
        return init_chat_model(vlm_enabled=vlm_enabled or has_images)


if __name__ == "__main__":
    chat_model = init_chat_model()
    print(chat_model.invoke("Hello!"))
