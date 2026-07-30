# ADR 002：DeltaChannel 状态优化

- 日期：2026-07-29
- 状态：已采纳（P0 T0.2）

## 上下文

`CodingAgentState` 原继承 `MessagesState`，每次 checkpoint 全量序列化消息列表，
长对话下 checkpoint 累计存储呈 O(N²) 增长，拖慢持久化并膨胀磁盘占用。

## 决策

- 升级 langgraph 至 1.2.10（DeltaChannel 为 1.2 引入的新通道原语），langchain 至
  1.3.14（与 deepagents 要求一致）。
- `CodingAgentState` 改继承 langchain `AgentState`，`messages` 使用
  `DeltaChannel(_messages_delta_reducer, snapshot_frequency=50)`。
- reducer 移植 deepagents `_messages_reducer.py`：按 ID 去重、RemoveMessage
  tombstone、REMOVE_ALL_MESSAGES 重置、原始 dict/str 强制转型。

## 备选方案

- **手动增量 checkpoint 逻辑**：被否决——框架层 DeltaChannel 已提供且经官方验证，
  自研会重复造轮子并引入正确性风险。

## 后果

- 每步 checkpoint 仅存 sentinel/增量，每 50 pregel step 一次全量快照。
- 实测 100 轮对话总存储量为全量基线的 **3.8%**，增量曲线线性 R²>0.95。
- 依赖升级为后续所有阶段的基线（`tests/bench/test_delta_performance.py`）。
