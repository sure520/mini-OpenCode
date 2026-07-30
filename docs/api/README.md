# API 参考索引

> P3 T3.4 交付。本目录为公共 API 的**人工索引**，指向各模块的权威单一信源
> （模块级 Google-style docstring）。如需自动生成 HTML 站点，可用 mkdocs +
> mkdocstrings 从 docstring 渲染（可选工具化任务，见文末）。

## 模块索引

| 领域 | 文档 | 权威源码 |
|------|------|----------|
| Agent 构建与中间件 | [agents.md](./agents.md) | `src/mini_opencode/agents/` |
| 中间件系统 | [middleware.md](./middleware.md) | `src/mini_opencode/agents/middleware/` |
| Backend 协议 | [backends.md](./backends.md) | `src/mini_opencode/backends/` |
| Profile 系统 | [profiles.md](./profiles.md) | `src/mini_opencode/agents/profile.py`、`models/provider_profile.py`、`profiles/` |
| 配置系统 | [config.md](./config.md) | `src/mini_opencode/config/` |

## 约定

- 所有公共类/函数遵循 `.qoder/rules/AGENT.md` 的注释规范：Google-style docstring，
  仅在行为不显然时提供，类型注解即文档。
- 稳定性：标注为 P0-P3 的模块为工程化主线 API；`TieredMemoryManager`、
  `subagents_workflow.py` 为向后兼容/弃用层。

## 自动生成站点（可选）

```bash
pip install mkdocs mkdocstrings[python]
# mkdocs.yml 中配置 plugins: [mkdocstrings]，页面用 ::: mini_opencode.<module> 指令
mkdocs serve
```
