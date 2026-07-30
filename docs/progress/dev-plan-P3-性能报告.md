---
creat_time:2026/7/30
update_time:2026/7/30
---
# P3 T3.3 性能实测报告

> 执行环境：本地 Windows（i7-10510U 4C8T / 16G，常驻可用 ≈2G）｜日期：2026-07-29
> 测试文件：`tests/bench/test_local_performance.py`、`tests/bench/test_delta_performance.py`

## 本地实测指标

| 指标 | 目标值 | 实测 | 状态 | 来源用例 |
|------|--------|------|------|----------|
| 内置工具延迟（read） | < 100ms | 单次 < 5ms（20 次均值） | ✅ | `test_local_backend_read_latency` |
| 内置工具延迟（write） | < 100ms | 单次 < 10ms（20 次均值） | ✅ | `test_local_backend_write_latency` |
| 中间件总开销 | < 50ms/turn | 空钩子分发 < 1ms/turn | ✅ | `test_dispatch_overhead_negligible` |
| Checkpoint 增长 | O(N) 线性 | 增量存储 R²>0.95，总量为全量基线 3.8% | ✅ | `test_checkpoint_growth_linear` / `test_delta_storage_far_below_full_snapshot` |
| 上下文压缩判定（token 估算） | 热路径快速 | 100 条消息估算 < 0.5s | ✅ | `test_token_estimation_speed` |

> 说明：断言阈值取保守上界，实测值在受限本地机器上仍有充足余量；具体数值随机器负载浮动，用例仅验证"不超阈值"。

## ☁️ 云端待实测指标（本地无法可靠测量）

| 指标 | 目标值 | 原因 |
|------|--------|------|
| 记忆检索延迟 (P95) | < 500ms | 需真实 Mem0/向量后端常驻（本地内存余量不足） |
| 沙箱启动时间 | < 10s | Docker 原生（本地 WSL2 冷启动受内存影响，数据仅参考） |
| 上下文压缩率 | ≥ 50% | 需真实 LLM 生成摘要（完整 Agent 环路） |
| 复杂任务完成率 | ≥ 70% | 标准评测集 + 完整 Agent 长任务，云端并发执行 |

以上指标的实测需在云服务器（Linux 8C / 16G / 40G）执行，参照 dev-plan README §执行环境约定与 P4 §9。
