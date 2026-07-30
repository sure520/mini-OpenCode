"""Config-section validation schemas (pydantic).

按段验证核心配置，无效配置在启动早期以清晰错误暴露。仅覆盖行为攸关的
关键段（agent/tools/sandbox），其余段保持自由字典以兼容既有配置。
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

PermissionMode = Literal["auto_approve_safe", "ask_sensitive", "deny_dangerous"]


class AgentConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    profile: str = "coding"
    permission_mode: PermissionMode = "ask_sensitive"
    reflection_enabled: bool = True


class ToolsConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    enabled: list[str] | None = None
    mcp_enabled: bool = True


class SandboxSectionConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    provider: Literal["docker", "modal", "daytona"] = "docker"


class AppConfig(BaseModel):
    """Validated view over the merged application config.

    非关键段（models/memory/mcp 等）以自由字典透传，保持向后兼容。
    """

    model_config = ConfigDict(extra="allow")

    agent: AgentConfig = Field(default_factory=AgentConfig)
    tools: ToolsConfig = Field(default_factory=ToolsConfig)
    sandbox: SandboxSectionConfig = Field(default_factory=SandboxSectionConfig)


def validate_config(config: dict[str, Any]) -> AppConfig:
    """Validate the merged config dict.

    Raises:
        ValueError: With a readable message when validation fails.
    """
    try:
        return AppConfig.model_validate(config)
    except ValidationError as e:
        errors = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}"
            for err in e.errors()
        )
        raise ValueError(f"Invalid configuration: {errors}") from e
