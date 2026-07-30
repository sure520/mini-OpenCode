# mini-OpenCode 威胁模型

> 状态：P3 T3.4 交付 ｜ 日期：2026-07-29

本文档描述 mini-OpenCode 的信任边界、威胁分类与对应缓解机制。

## 信任边界

- CLI 运行在本地用户机器上，以当前用户权限执行。
- 项目文件操作受限于 `project.root_dir`（经 `validate_local_path` 强制）。
- 用户级配置/记忆位于 `~/.mini-opencode/`，仅本地用户可写。
- LangGraph dev server（Client-Server 模式）默认绑定 `127.0.0.1`。
- LLM Provider / Web 工具 / Mem0 等外部服务经网络访问，密钥仅存于 `.env`。

## 威胁分类与缓解

| # | 威胁 | 缓解机制 | 代码位置 |
|---|------|----------|----------|
| 1 | 工具执行安全（危险命令/越权操作） | 工具意图分级 + ToolGuard 权限执行 + HITL 审批 | `agents/intent/tool_intent.py`、`agents/middleware/tool_guard.py` |
| 2 | 文件系统安全（目录遍历/越界读写） | 绝对路径强制 + `..` 遍历拦截 + 项目根目录边界校验 | `backends/local.py::validate_local_path` |
| 3 | 记忆注入/数据外泄 | 记忆写入前注入/exfil 模式扫描 + 不可见 Unicode 检测 | `services/memory/security.py::scan_memory_content` |
| 4 | 提示注入（经记忆/AGENTS.md） | AgentsMdProvider 加载与保存均过安全扫描，失败内容丢弃/拒绝 | `services/memory/agents_md_provider.py` |
| 5 | MCP 工具治理 | 允许/拒绝名单 + 输入输出校验 + 审计日志 | `tools/mcp/`、`.logs/mcp_audit/` |
| 6 | 沙箱执行安全（不可信代码） | Docker 容器隔离 + 资源限制 + 网络隔离 | `tools/sandbox/`、`backends/sandbox.py` |
| 7 | 凭证泄露 | API Key 仅存 `.env`/环境变量，禁止硬编码 | `.env`、`config.py::_expand_env_vars` |

## 安全机制清单

- **路径验证**：`validate_local_path` 统一校验绝对路径、目录遍历、项目根边界。
- **命令权限分级**：ToolGuard 按意图分级执行 `auto_approve_safe` /
  `ask_sensitive` / `deny_dangerous`，敏感操作触发 HITL。
- **必需脚手架保护**：`ToolGuardMiddleware` 禁止经 HarnessProfile 剔除，防止
  Profile 配置绕过权限执行。
- **记忆安全扫描**：所有持久化记忆写入前经 `scan_memory_content`。
- **环境隔离**：进程级环境变量隔离；dev server 绑定 loopback。

## 已知残余风险

- `bash` 工具可执行任意 shell 命令：依赖 ToolGuard + HITL，最终由用户审批把关。
- 记忆安全扫描为关键词/模式匹配，非语义级，可能漏检新型注入变体。
- Client-Server 模式的鉴权依赖 loopback 绑定，暴露到非本地网络需额外鉴权层
  （未实现，见 ADR 006 云端遗留）。
