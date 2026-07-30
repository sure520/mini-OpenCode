# ADR 005：记忆系统统一与文件级记忆

- 日期：2026-07-29
- 状态：已采纳（P1 T1.3）

## 上下文

记忆系统双轨并存：`MemoryManager`（新，Provider 模式）与 `TieredMemoryManager`
（旧，分层记忆，依赖 Neo4j/Qdrant/Mem0）。双轨造成 API 混乱与高维护成本，且缺少
零外部依赖的文件级记忆方案。

## 决策

- 以 `MemoryManager` 为统一入口；`TieredMemoryManager` 标记 `DeprecationWarning`，
  `create_coding_agent(tiered_memory=...)` 弃用告警（接受但忽略）。
- 新增 `AgentsMdProvider`：经 BackendProtocol 读写 AGENTS.md，零外部依赖，注入
  `<agent_memory>` 标签，写入前 `scan_memory_content` 安全扫描，多路径搜索
  （项目级 → 用户级）。
- `MemoryManager` 将 `agents_md` 与 `builtin` 同列为「文件级零依赖 Provider」，
  不占用唯一外部 Provider 名额（Mem0/Local 仍受单外部限制）。

## 备选方案

- **立即物理删除 TieredMemoryManager**：被否决——存在依赖它的测试与调用点，
  骤删有回归风险；采用 deprecated 过渡，物理删除留待后续。

## 后果

- 默认注册 AgentsMdProvider（`memory.agents_md.enabled` 开关，默认开启）。
- 零依赖文件记忆开箱可用，与 Mem0/Local 外部 Provider 并存。
- 详见 `tests/test_agents_md_provider.py`。
