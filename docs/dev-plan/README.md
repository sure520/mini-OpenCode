# mini-OpenCode 开发实施计划

## 计划背景

mini-OpenCode 项目已完成与 LangChain 官方 [deepagents](https://github.com/langchain-ai/deepagents) 项目的深度对比分析。deepagents 是当前 Coding Agent 领域的官方参考实现，本计划所有"对齐 deepagents"的设计均以其真实源码为准。

**对比项目位置**：

| 位置 | 说明 |
|------|------|
| 本地源码 | `D:\python\code\deepagents` |
| 核心库（中间件/Backend/Profile/DeltaChannel） | `libs/deepagents/deepagents/` — `graph.py`、`middleware/`、`backends/protocol.py`、`profiles/`、`_messages_reducer.py` |
| 官方 TUI（TOML 配置/Settings/Client-Server） | `libs/code/deepagents_code/` |
| 官方 CLI（威胁模型参考） | `libs/cli/`（含 `THREAT_MODEL.md`） |

从对比中提炼出以下核心设计理念：

- **中间件即一切**：所有功能（文件系统、子智能体、记忆、HITL）均封装为中间件
- **Client-Server 分离**：TUI 客户端与 Agent Server 通过 LangGraph API Server（RemoteGraph）通信
- **BackendProtocol 抽象**：文件操作统一抽象，本地/沙箱/远程无缝切换
- **Profile 系统**：按模型/提供商定制智能体行为
- **DeltaChannel 优化**：checkpoint 增长从 O(N²) 降至 O(N)

本计划基于对比结果和项目当前实际状态，制定四阶段渐进式演进路线，确保每一步都有明确的架构收益。

## 当前项目状态基线

| 模块 | 状态 | 说明 |
|------|------|------|
| 基础架构层 | ✅ 完善 | ruff/mypy、路径安全、命令权限、异常处理、结构化日志 |
| 中间件系统 | ⚠️ 基本可用 | 5 个中间件但接口待统一 |
| 多智能体架构 | ✅ 基本可用 | Supervisor-Worker 模式，5 子 Agent |
| 记忆系统 | ⚠️ 双轨并存 | MemoryManager 与 TieredMemoryManager 需统一 |
| 工具系统 | ✅ 完善 | 14 内置工具 + MCP + 安全治理 |
| 沙箱执行 | ⚠️ 基本可用 | 仅 Docker 单提供商，性能未实测 |
| 模型网关 | ✅ 完善 | LiteLLM Router 能力路由 + 负载均衡 |
| TUI 界面 | ✅ 完善 | Textual Toad 风格 + 流式渲染 |
| 四支柱重构 | ✅ 完成 | 意图安全/上下文管理/智能检索/执行规划 |
| 评估框架 | ⚠️ 基本可用 | 独立模块，多 Judge 体系 |
| Profile 系统 | ⚠️ 基础版 | 有 AgentProfile 但缺少 HarnessProfile/ProviderProfile |
| 配置系统 | ⚠️ 基础版 | YAML 格式，缺少分层配置和 TOML 支持 |

### 关键技术债务

1. `agent_controller.py` ~1097 行，过于庞大，无专门测试
2. 记忆系统 MemoryManager / TieredMemoryManager 双轨并存
3. DAG 工作流已标记废弃但未清理
4. 性能指标未实测
5. 测试覆盖率距 80% 目标有差距

## 四阶段总览

| 阶段 | 名称 | 预计周期 | 核心目标 | 杠杆效应 |
|------|------|----------|----------|----------|
| **P0** | 中间件架构标准化 | 2 周 | 中间件接口标准化 | ★★★★★ |
| **P1** | Profile 系统与配置增强 | 2 周 | 按模型定制 + 配置分层 | ★★★★ |
| **P2** | 架构演进与扩展性 | 3 周 | 中间件钩子扩展/多沙箱/Client-Server | ★★★ |
| **P3** | 工程成熟度与生态建设 | 2 周 | 测试/性能/文档/清理 | ★★★ |

## 阶段间依赖关系

```
P0 中间件架构标准化
├── 为 P1 Profile 系统提供中间件贡献能力（tools/state_schema/system_prompt）
├── DeltaChannel 优化是所有后续性能改进的基础
└── BackendProtocol 是 P2 多沙箱/Client-Server 的前置条件

P1 Profile 系统与配置增强
├── 依赖 P0 中间件标准化（Profile 通过中间件组合定义）
├── 配置系统增强为 P2 中间件钩子扩展提供配置基础
└── 记忆系统清理为 P3 性能实测提供统一接口

P2 架构演进与扩展性
├── 依赖 P0 BackendProtocol（多沙箱提供商）
├── 依赖 P1 Profile 系统（中间件可引用 Profile）
├── Client-Server 分离依赖 P0 中间件栈 + P1 配置
└── 中间件钩子扩展依赖 P0 中间件生命周期钩子

P3 工程成熟度与生态建设
├── agent_controller.py 拆分可在任意阶段后进行
├── 依赖 P0-P2 所有模块稳定后统一实测
└── DAG 清理需在 P0 确认中间件模式完全替代后进行
```

## 总体时间线

```
Week 1-2    ████████░░░░░░░░░░░░░░░░  P0 中间件架构标准化
Week 3-4    ░░░░░░░░████████░░░░░░░░  P1 Profile 系统与配置增强
Week 5-7    ░░░░░░░░░░░░░░░░████████████  P2 架构演进与扩展性
Week 8-9    ░░░░░░░░░░░░░░░░░░░░░░░░████████  P3 工程成熟度与生态建设
```

## 执行环境约定

本地 Windows（i7-10510U 4C8T / 16G，常驻可用 ≈2G）承担全部开发、常规单元测试与 mock 模型测试；标注 **☁️ 云端** 的测试/验证任务需在云服务器执行，典型原因：Docker 原生支持（本地 Docker Desktop/WSL2 运行时占 2~4GB 内存）、大内存常驻进程（langgraph dev server）、长时完整 Agent 环路。P4 的环境分工详见其 §9.1。

当前云端实例：**阿里云新加坡机房 Linux 4C / 8G / 40G**——境外机房直连 Docker Hub / GitHub / Hugging Face，无需代理与镜像加速；deepseek 等国内 LLM API 跨境直连延迟约几十 ms，对评测负载无影响。受 8G 内存约束，完整 Agent 环路类任务（P3 复杂任务完成率、P4.3 端到端消融）并发上限为 2 会话；若后续 P4 阶段需提速，可临时升配 8C/16G。

## 关键里程碑

| 里程碑 | 时间点 | 验收条件 |
|--------|--------|----------|
| **M0: 中间件统一** | P0 结束 | 所有中间件实现统一 `AgentMiddleware` 接口，DeltaChannel 通过性能基准测试 |
| **M1: Profile 驱动** | P1 结束 | 不同模型自动匹配不同工具集/中间件组合，配置分层生效 |
| **M2: 可扩展架构** | P2 结束 | 中间件钩子可扩展，多沙箱可切换 |
| **M3: 生产就绪** | P3 结束 | 测试覆盖率 ≥ 80%，性能指标全部实测，废弃代码清理完毕 |

## 详细计划文档索引

| 文档 | 说明 |
|------|------|
| [P0 中间件架构标准化](./P0_中间件架构标准化.md) | 最高优先级，中间件接口统一 + DeltaChannel + BackendProtocol |
| [P1 Profile 系统与配置增强](./P1_Profile系统与配置增强.md) | HarnessProfile/ProviderProfile + TOML 配置 + 记忆清理 |
| [P2 架构演进与扩展性](./P2_架构演进与扩展性.md) | 中间件钩子扩展 + 多沙箱 + Client-Server |
| [P3 工程成熟度与生态建设](./P3_工程成熟度与生态建设.md) | 测试覆盖率 + 性能实测 + 文档 + DAG 清理 |
| [P4 组件级评测体系升级](./P4_组件级评测体系升级.md) | 意图/安全/上下文/检索四组件三层评测（外部基准 + 对抗集 + 消融验证），独立于 P0-P3 主线，可并行实施 |
