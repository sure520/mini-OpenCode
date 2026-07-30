---
creat_time:2026/7/30
update_time:2026/7/30
---
# API：配置系统

源码：`src/mini_opencode/config/`

## 加载与合并（`loader.py`）
- `load_config_file(path) -> dict` — 按后缀分派 YAML / TOML（不支持格式报错）
- `deep_merge(base, override) -> dict` — 递归合并（override 胜，list 整体替换）
- `ConfigMerger` — `add_layer(config, priority)` + `merge()`（priority 越高越优先）
- `load_env_overrides(environ=None)` — `MINI_OPENCODE_` 前缀，`__` 分隔嵌套键，
  值按 YAML 标量解析（`MINI_OPENCODE_CONFIG` 保留为路径指令）
- `build_layered_config(project_config, *, user_dir, environ, runtime_overrides)` —
  分层：用户级 < 项目级 < 环境变量 < 运行时
- `find_config_file(directory, stem="config")` — yaml > yml > toml
- `user_config_dir() -> Path` — `~/.mini-opencode`

## 主入口（`config.py`）
- `load_config(config_path=None) -> dict` — YAML/TOML + 分层合并（缓存）
- `get_config_section(key)` — 段/值读取（key 为 str 或 list）
- `reset_config_cache()` — 失效缓存

## 校验（`schema.py`）
- `AppConfig`（pydantic）：`agent`（profile/permission_mode/reflection_enabled）、
  `tools`（enabled/mcp_enabled）、`sandbox`（provider）关键段校验，其余段
  `extra="allow"` 透传
- `validate_config(config) -> AppConfig` — 无效配置抛可读 `ValueError`

## 写入（`config_writer.py`）
安全 YAML 写入：`set_active_chat_model`、`set_agent_mode`、`add_model_profile` 等。

## 配置文件示例
- `config.example.yaml`（YAML）、`config.example.toml`（TOML）
