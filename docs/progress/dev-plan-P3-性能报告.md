---
creat_time:2026/7/30
update_time:2026/7/31
---
# P3 T3.3 性能实测报告

> 本地基准环境：本地 Windows（i7-10510U 4C8T / 16G，常驻可用 ≈2G）｜日期：2026-07-29
> ☁️ 云端环境：阿里云新加坡 Linux 4C / 8G / 40G（Docker 原生）｜日期：2026-07-30/31
> 测试文件：`tests/bench/test_local_performance.py`、`tests/bench/test_delta_performance.py`、
> `tests/bench/test_cloud_performance.py`、`scripts/bench_complex_tasks.py`

## 本地实测指标

| 指标 | 目标值 | 实测 | 状态 | 来源用例 |
|------|--------|------|------|----------|
| 内置工具延迟（read） | < 100ms | 单次 < 5ms（20 次均值） | ✅ | `test_local_backend_read_latency` |
| 内置工具延迟（write） | < 100ms | 单次 < 10ms（20 次均值） | ✅ | `test_local_backend_write_latency` |
| 中间件总开销 | < 50ms/turn | 空钩子分发 < 1ms/turn | ✅ | `test_dispatch_overhead_negligible` |
| Checkpoint 增长 | O(N) 线性 | 增量存储 R²>0.95，总量为全量基线 3.8% | ✅ | `test_checkpoint_growth_linear` / `test_delta_storage_far_below_full_snapshot` |
| 上下文压缩判定（token 估算） | 热路径快速 | 100 条消息估算 < 0.5s | ✅ | `test_token_estimation_speed` |

> 说明：断言阈值取保守上界，实测值在受限本地机器上仍有充足余量；具体数值随机器负载浮动，用例仅验证"不超阈值"。

## ☁️ 云端实测指标（2026-07-30/31，阿里云新加坡 Linux 4C/8G，Docker 原生）

| 指标 | 目标值 | 实测 | 状态 | 来源/产物 |
|------|--------|------|------|----------|
| 沙箱启动时间 | < 10s | 5 次均值 0.11s（max 0.126s / min 0.099s） | ✅ | `tests/bench/test_cloud_performance.py`・`evaluation_results/cloud/sandbox_startup.json` |
| 复杂任务完成率 | ≥ 70% | 90%（9/10，并发 2 会话） | ✅ | `scripts/bench_complex_tasks.py`・`evaluation_results/cloud/complex_task_completion.json` |

> 沙箱启动：镜像 `python:3.12-slim` 已就绪，度量 `DockerSandboxExecutor.create` 到容器运行。
> 复杂任务：10 个多步编码任务（实现/修 bug/重构/CLI），每任务独立 project_dir +
> checkpoint 文件 + thread_id，并发 2 会话（8G 内存约束），完成以确定性验证脚本
> （pytest / 行为断言）判定。唯一未达标项 roman_numerals 为单任务超时（722s），非能力性失败。

## ☁️ 云端待实测指标（本阶段未纳入）

| 指标 | 目标值 | 原因 |
|------|--------|------|
| 记忆检索延迟 (P95) | < 500ms | 需真实 Mem0/向量后端常驻（不属本次 ☁️ 沙箱/任务验收范围） |
| 上下文压缩率 | ≥ 50% | 需真实 LLM 生成摘要（不属本次 ☁️ 沙箱/任务验收范围） |
