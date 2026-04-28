<div align="center">

# mini-OpenCode

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![Code Style: Google](https://img.shields.io/badge/code%20style-google-3666d6.svg)](https://google.github.io/styleguide/pyguide.html)

[English](./README.md)

**mini-OpenCode** 是一个轻量级、实验性的 AI 编程智能体，灵感源自 [Deer-Code](https://github.com/MagicCube/deer-code) 和 [OpenCode](https://github.com/anomalyco/opencode)。它展示了大语言模型（LLM）如何在极简的基础设施下进行规划、推理并迭代编写代码。本项目基于 [LangGraph](https://github.com/langchain-ai/langgraph) 构建，旨在为理解和构建智能体编程系统提供一个可扩展的基础。

<br/>
<img src="docs/images/tui_light_theme.png" width="45%" alt="浅色主题"/>
<img src="docs/images/tui_dark_theme.png" width="45%" alt="深色主题"/>
<br/>

</div>

---

## ✨ 特性

- **🤖 智能编程智能体**：利用 LangGraph 实现有状态的多步推理与执行。
- **👥 多智能体架构**：Manager-Worker 协作模式，配备专业智能体（Coder、Debugger、Tester）进行任务分解和并行执行。
- **🔄 DAG 工作流编排**：自动化的“规划-编码-测试-修复”循环，支持条件转换和最多 3 次迭代周期的自愈代码生成。
- **🧠 分层记忆系统**：三层记忆架构（短期/工作/长期），配备时间衰减算法和重要性评分，由 Mem0 驱动。
- **🔒 沙箱安全**：Docker 容器隔离，支持资源限制（CPU/内存/磁盘）和网络隔离的安全命令执行。
- **🔐 MCP 安全治理**：全面的模型上下文协议服务器管理，包含审计日志、权限控制和安全验证。
- **📝 上下文感知任务管理**：内置 TODO 系统，用于跟踪复杂多步任务的进度。
- **🛠️ 完善的工具集**：包含文件操作（`read`, `write`, `edit`）、文件系统导航（`ls`, `tree`, `grep`）、终端命令（`bash`）、网络搜索（`tavily`）以及网页爬取（`firecrawl`）。
- **🔌 可扩展架构**：支持 [Model Context Protocol (MCP)](https://modelcontextprotocol.io/)，可轻松集成外部工具和服务器。
- **🚀 智能体技能系统**：动态加载特定的指令、脚本和资源（Skills），以提升在特定任务（如前端设计）上的表现。
- **🎨 双界面模式**：支持终端应用（TUI）和 Web 应用两种运行模式，共享同一套 LangGraph 智能体后端。
- **🖥️ Web 前端**：基于 [CopilotKit](https://github.com/CopilotKit/CopilotKit) + Next.js 构建的现代 Web 界面，集成 Monaco 编辑器和 xterm.js 终端，支持 AG-UI 协议实时流式交互。
- **⚡️ 斜杠命令**：通过 `/clear`（重置聊天）、`/resume`（恢复会话）和 `/exit`（退出）等命令快速访问功能，支持自动补全建议。
- **🛑 即时任务控制**：实时任务取消功能，带即时 UI 反馈 - 点击“终止”按钮即可立即停止任何运行中的智能体任务。
- **⚙️ 高度可配置**：灵活的 YAML 配置文件，支持自定义模型参数、工具及 API 密钥。
- **🔒 类型安全**：全量类型提示（Python 3.12+），确保代码可靠性及开发体验。
- **⚡ 性能优化**：内置文件缓存（LRU 策略）和智能大文件流式处理。
- **📋 代码模板**：智能模板系统，提供代码生成器用于快速搭建项目（FastAPI CRUD、Python API、React 组件）。
- **🧪 测试框架**：集成 pytest，为核心模块提供全面的单元测试（167+ 测试）。
- **📊 结构化日志**：使用 structlog 实现高级日志记录，便于调试和监控。
- **📈 依赖分析**：内置依赖分析工具，可视化项目依赖关系。
- **⏱️ 性能监控**：性能监控工具，用于跟踪和优化智能体性能。
- **🔍 配置校验**：配置验证和迁移支持，提高系统可靠性。

## 📖 目录

- [特性](#-特性)
- [环境准备](#-环境准备)
- [安装指南](#-安装指南)
- [配置说明](#-配置说明)
- [使用方法](#-使用方法)
- [项目结构](#-项目结构)
- [开发指南](#-开发指南)
- [参与贡献](#-参与贡献)
- [致谢](#-致谢)
- [开源协议](#-开源协议)

## 🚀 环境准备

- **Python 3.12** 或更高版本
- **[uv](https://github.com/astral-sh/uv)** 包管理器（强烈推荐用于依赖管理）
- **Node.js 18+**（Web 前端模式所需）
- LLM API 密钥（如 DeepSeek, Doubao, Kimi）及可选的网络工具密钥（Tavily, Firecrawl）
- **Docker**（可选，用于沙箱执行）

## 📦 安装指南

1.  **克隆仓库**
    ```bash
    git clone https://github.com/your-username/mini-opencode.git
    cd mini-opencode
    ```

2.  **安装依赖**
    ```bash
    uv sync
    # 或者使用 make
    make install
    ```

3.  **安装前端依赖（Web 模式所需）**
    ```bash
    make web-install
    ```

## ⚙️ 配置说明

1.  **环境变量**
    复制示例环境文件并填入你的 API 密钥：
    ```bash
    cp .example.env .env
    ```
    编辑 `.env`：
    ```ini
    DEEPSEEK_API_KEY=your_key_here
    # 可选：
    ARK_API_KEY=your_doubao_key
    KIMI_API_KEY=your_kimi_key
    TAVILY_API_KEY=your_tavily_key
    FIRECRAWL_API_KEY=your_firecrawl_key
    ```

2.  **应用配置**
    复制示例配置文件：
    ```bash
    cp config.example.yaml config.yaml
    ```
    编辑 `config.yaml` 以自定义启用的工具、模型参数、MCP 服务器和记忆设置。

3.  **LangGraph 配置（可选）**
    如果你打算使用 LangGraph Studio 调试智能体，请复制示例 LangGraph 配置文件：
    ```bash
    cp langgraph.example.json langgraph.json
    ```

4.  **Mem0 记忆服务（可选）**
    Mem0 记忆服务默认使用 OpenAI API，需要在 `.env` 中配置 `OPENAI_API_KEY`。
    记忆数据会自动存储在 `.mem0/` 目录中。

## 💻 使用方法

### TUI 模式（终端）
在目标项目目录上直接运行智能体：
```bash
uv run -m mini_opencode /absolute/path/to/target/project
# 或者使用 python
python -m mini_opencode /absolute/path/to/target/project
```

**斜杠命令（TUI 模式）**：
- `/clear` - 清空聊天历史
- `/resume` - 恢复上次会话
- `/exit` - 退出应用

### Web 模式（浏览器）
启动 FastAPI 后端和 Next.js 前端：
```bash
# 终端 1：启动 API 服务器
make api

# 终端 2：启动 Web 前端
make web
```
然后在浏览器中打开 [http://localhost:3000](http://localhost:3000)。

Web 前端提供：
- **CopilotKit 聊天**：AI 对话侧边栏，支持实时流式输出
- **Monaco 编辑器**：VS Code 级别的代码编辑体验，支持文件标签页
- **xterm.js 终端**：通过 WebSocket 实现实时命令执行
- **工作流面板**：多智能体任务的 DAG 可视化进度

### 开发模式 (LangGraph Studio)
启动 LangGraph 开发服务器以可视化并与智能体交互：
```bash
make dev
```
然后在浏览器中打开 [https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024](https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024)。

## 🏗️ 项目结构

```text
mini-opencode/
├── src/mini_opencode/
│   ├── agents/           # 核心智能体逻辑与状态定义
│   │   ├── workers/      # 多智能体工作器（Manager, Coder, Debugger, Tester）
│   │   └── workflow.py   # DAG 工作流编排
│   ├── cli/              # 终端 UI (Textual) 组件
│   ├── config/           # 配置加载与校验
│   ├── models/           # LLM 模型工厂与设置
│   ├── prompts/          # 提示词模板 (Jinja2)
│   ├── server/           # FastAPI 后端（Web 模式）
│   │   ├── api/          # REST & WebSocket 端点
│   │   │   ├── agui.py   # AG-UI 协议（CopilotKit SSE 流式传输）
│   │   │   ├── files.py  # 文件操作 API
│   │   │   ├── memory.py # 记忆管理 API
│   │   │   ├── sessions.py # 会话管理 API
│   │   │   └── terminal.py # WebSocket 终端 I/O
│   │   ├── schemas/      # Pydantic 请求/响应模型
│   │   ├── deps.py       # 依赖注入（智能体、记忆、沙箱）
│   │   └── main.py       # FastAPI 应用入口
│   ├── services/         # 服务层
│   │   └── memory/       # 分层记忆系统（衰减、重要性评分）
│   ├── skills/           # 技能系统实现（加载器、解析器、类型）
│   ├── tools/            # 工具实现
│   │   ├── file/         # 文件 I/O (read, write, edit)，支持缓存和流式处理
│   │   ├── fs/           # 文件系统 (ls, tree, grep)
│   │   ├── terminal/     # Bash 执行
│   │   ├── sandbox/      # Docker 沙箱隔离
│   │   ├── web/          # 搜索与爬取
│   │   ├── mcp/          # MCP 工具集成
│   │   ├── todo/         # 任务管理
│   │   └── template/     # 代码模板生成器（FastAPI CRUD 等）
│   ├── cache/            # 文件和工具缓存，支持 LRU 策略
│   ├── logging_config.py # 结构化日志配置
│   ├── main.py           # CLI 入口
│   └── project.py        # 项目上下文管理器
├── frontend/             # Next.js Web 前端
│   ├── src/
│   │   ├── app/          # Next.js App Router（布局、页面、API 路由）
│   │   ├── components/   # React 组件（Chat, Editor, Terminal, Todo, Workflow）
│   │   ├── hooks/        # CopilotKit hooks（useFiles, useTerminal, useAgent）
│   │   └── lib/          # API 客户端 & WebSocket 工具
│   ├── next.config.ts    # Next.js 配置（API 代理重写）
│   └── package.json      # 前端依赖（CopilotKit, Monaco, xterm.js）
├── skills/               # 智能体技能（指令、脚本及参考资料）
├── tests/                # 单元测试 (pytest)
├── .mem0/                # Mem0 记忆存储（自动创建）
├── AGENTS.md             # 智能体开发指南
├── Makefile              # 构建与运行命令
├── config.example.yaml   # 示例配置模板
├── langgraph.example.json# 示例 LangGraph 配置模板
└── pyproject.toml        # 项目依赖与元数据
```

## 🔧 开发指南

### 添加新工具
1.  在 `src/mini_opencode/tools/` 中创建一个新文件。
2.  使用 `@tool` 装饰器并设置 `parse_docstring=True`。
3.  添加 Google 风格的 docstrings 以进行参数解析。
4.  在 `src/mini_opencode/agents/coding_agent.py` 中注册该工具。

### 代码风格
- **类型提示**：所有函数必须包含类型提示。
- **Docstrings**：要求使用 Google 风格。
- **命名规范**：函数/变量使用 `snake_case`，类名使用 `PascalCase`。

详见 [AGENTS.md](AGENTS.md) 获取详细的开发准则。

### 分层记忆系统

智能体包含精密的**三层记忆架构**：

- **短期记忆**：存储当前会话的最近 N 条消息，会话结束时清空（容量：100 条消息）
- **工作记忆**：维护当前任务上下文，24 小时后或任务完成后过期（容量：10 个任务上下文）
- **长期记忆**：由 Mem0 驱动，永久存储用户偏好、项目知识和历史决策

**高级特性：**
- **时间衰减算法**：指数衰减模型，可配置半衰期（默认：30 天）
- **重要性评分**：结合用户反馈（点赞/点踩、复制、编辑）与自动评估
- **智能检索**：相关性得分 = 0.5 × 相似度 + 0.2 × 衰减因子 + 0.3 × 重要性

### 沙箱执行

使用 **Docker 容器隔离**的安全命令执行：

- **资源限制**：CPU（1 核）、内存（512MB）、磁盘（1GB）、进程数（100）
- **网络隔离**：默认禁用以确保安全
- **双模式**：沙箱不可用时自动回退到直接执行
- **可配置**：通过 `config.yaml` 启用/禁用，自定义镜像和限制

## 🤝 参与贡献

欢迎贡献！请随时提交 Pull Request。

1.  Fork 本项目
2.  创建特性分支 (`git checkout -b feature/AmazingFeature`)
3.  提交更改（遵循 [Semantic Commits](https://www.conventionalcommits.org/) 规范，例如 `git commit -m 'feat: Add some AmazingFeature'`)
4.  推送到分支 (`git push origin feature/AmazingFeature`)
5.  开启一个 Pull Request

## 🙏 致谢

特别感谢以下项目的开发者，为本项目提供了灵感和架构参考：

- **[Deer-Code](https://github.com/MagicCube/deer-code)**
- **[OpenCode](https://github.com/anomalyco/opencode)**

## 📄 开源协议

本项目采用 MIT 协议开源 - 详见 [LICENSE](LICENSE) 文件。

---
*Built with ❤️ using [LangGraph](https://langchain-ai.github.io/langgraph/), [Textual](https://textual.textualize.io/), and [CopilotKit](https://github.com/CopilotKit/CopilotKit).*
