# Evaluation Toolkit

mini-OpenCode 的外部独立评测工具包。遵循架构隔离原则，单向依赖 `mini_opencode`，不侵入生产代码。

## 架构

```
evaluation/          ← 独立评测模块
├── judges/          ← 评判器（RuleJudge + LLMJudge + HybridJudge）
├── datasets/        ← 本地 JSON 评测数据集
├── scripts/         ← 评测入口脚本
├── tests/           ← 评测框架自身的单元测试
├── models.py        ← 领域数据模型
├── agent_bridge.py  ← LangGraph ↔ 评测接口桥接层
├── eval_runner.py   ← 离线评测编排器
├── langsmith_evaluators.py  ← LangSmith 适配器（HybridJudge + trajectory）
├── langsmith_dataset.py     ← 本地数据集 ↔ LangSmith Dataset 同步
├── report_generator.py      ← 评测报告生成（Markdown / JSON）
├── ab_comparison.py  ← A/B 配置对比
├── regression.py     ← 回归测试
└── task_evaluator.py ← 单任务评测器
```

## 快速开始

### 环境准备

```bash
# 基础依赖（已随项目安装）
uv sync

# LangSmith 评测依赖（可选）
uv pip install langsmith openevals agentevals
# 或: uv pip install "mini-opencode[eval-langsmith]"
```

环境变量（`.env`）：

```
LANGSMITH_API_KEY=xxx       # LangSmith API 密钥（已配置）
LANGSMITH_TRACING=true      # 启用链路追踪
LANGSMITH_PROJECT=mini-opencode-eval  # 项目名称
```

### 运行评测

**方式 1：离线评测（无需 LangSmith）**

```bash
python evaluation/scripts/run_eval.py code_generation
python evaluation/scripts/run_eval.py bug_fix --concurrent 3 --resume
```

**方式 2：LangSmith 评测（推荐）**

```bash
# 完整评测（HybridJudge + 轨迹评估）
python evaluation/scripts/run_eval_langsmith.py code_generation

# 仅轨迹评估
python evaluation/scripts/run_eval_langsmith.py bug_fix --mode trajectory

# 指定并发和匹配模式
python evaluation/scripts/run_eval_langsmith.py humaneval_subset --concurrent 3 --trajectory-mode superset
```

**方式 3：pytest + LangSmith（CI/CD）**

```bash
# 运行全部集成评测
LANGSMITH_TEST_SUITE="eval-all" pytest evaluation/tests/test_langsmith_evals.py --langsmith-output -v -m integration

# 只运行代码生成评测
LANGSMITH_TEST_SUITE="eval-code-gen" pytest evaluation/tests/test_langsmith_evals.py --langsmith-output -v -k code_generation
```

## 核心组件

### 1. 评测数据集（`datasets/`）

本地 JSON 文件定义评测任务，支持 6 种任务类别：

| 文件 | 类别 | 说明 |
|------|------|------|
| `code_generation.json` | `code_gen` | 从零生成代码（4 个任务） |
| `code_modification.json` | `code_modify` | 修改现有代码（3 个任务） |
| `bug_fix.json` | `bug_fix` | 修复 bug（3 个任务） |
| `qa_reasoning.json` | `qa` | 推理问答（3 个任务） |
| `humaneval_subset.json` | `code_gen` | HumanEval 子集 |
| `mbpp_subset.json` | `code_gen` | MBPP 子集 |

每个任务定义包含：

```json
{
  "name": "task_id",
  "prompt": "用户输入",
  "category": "code_gen | code_modify | bug_fix | qa",
  "difficulty": "easy | medium | hard",
  "rubric": [{"name": "correctness", "weight": 0.5, "description": "..."}],
  "rule_checks": [{"name": "syntax_ok", "check_type": "syntax_valid", "critical": true}],
  "timeout_seconds": 300
}
```

### 2. 混合评判器（`judges/hybrid_judge.py`）

组合 **RuleJudge**（确定性硬校验）和 **LLMJudge**（LLM 语义评分）的加权评判：

```
composite_score = rule_weight × rule_score + llm_weight × llm_score
```

- **RuleJudge**：6 种硬校验类型（`file_exists`, `syntax_valid`, `test_pass`, `contains`, `not_contains`, `import_valid`）
- **LLMJudge**：多维度 LLM-as-Judge 评分（correctness, readability, completeness 等）
- **Critical Rule**：任一关键规则失败 → composite_score 直接归零（一票否决）
- 默认权重：rule=0.4, llm=0.6

### 3. Agent 桥接层（`agent_bridge.py`）

将 LangGraph 的异步流式接口（`astream`）桥接为评测友好的同步结果。支持：

- 文本输出聚合（AIMessageChunk → 完整文本）
- 工具调用轨迹提取（tool_calls + ToolMessage 成对记录）
- 原始消息轨迹收集（`collect_messages=True`，用于 LangSmith trajectory 评估）
- 超时控制

### 4. LangSmith 适配层

| 模块 | 职责 |
|------|------|
| `langsmith_evaluators.py` | 将 HybridJudge 包装为 LangSmith 自定义 evaluator；封装 agentevals 的 trajectory match / LLM judge |
| `langsmith_dataset.py` | 本地 JSON ↔ LangSmith Dataset 双向同步 |

**Evaluator 组合示例**：

```python
from evaluation.langsmith_evaluators import build_evaluator_suite

evaluators = build_evaluator_suite(
    hybrid_judge=hybrid,
    default_task=task,
    include_trajectory_match=True,   # agentevals trajectory match
    include_trajectory_judge=True,   # agentevals trajectory LLM judge
)

# 传入 LangSmith evaluate()
client.evaluate(target_fn, data="dataset_name", evaluators=evaluators)
```

### 5. 评测编排器（`eval_runner.py`）

离线评测的全流程编排：

1. 加载 JSON 数据集
2. 创建临时目录并写入初始文件
3. 执行 setup_commands
4. 通过 AgentBridge 调用 agent
5. HybridJudge 评判（并行执行规则 + LLM）
6. 增量持久化结果（支持 resume 断点续评）
7. 聚合统计（pass_rate, avg_score, avg_latency）

### 6. 报告生成（`report_generator.py`）

生成 Markdown / JSON 格式评测报告，包含：
- 总览表（pass_rate, avg_score, total_time）
- 单任务详情（status, score, tool_calls, error_analyses）
- 成本统计（judge_token_count, judge_cost_usd）

## 运行单元测试

```bash
# 运行全部评测框架测试
pytest evaluation/tests/ -v

# 跳过集成测试
pytest evaluation/tests/ -v -m "not integration"

# 运行 LangSmith 评测用例（需联网）
LANGSMITH_TEST_SUITE="eval-all" pytest evaluation/tests/test_langsmith_evals.py --langsmith-output -v -m integration
```

## 添加新评测任务

1. 在 `evaluation/datasets/` 下创建 JSON 文件：

```json
{
  "dataset_name": "my_dataset",
  "tasks": [
    {
      "name": "task_001",
      "prompt": "Write a Python function that...",
      "category": "code_gen",
      "difficulty": "medium",
      "rubric": [
        {"name": "correctness", "weight": 0.6, "scale": 5, "description": "代码逻辑是否正确"},
        {"name": "style", "weight": 0.4, "scale": 5, "description": "代码风格是否规范"}
      ],
      "rule_checks": [
        {"name": "syntax_ok", "check_type": "syntax_valid", "critical": true},
        {"name": "has_main", "check_type": "contains", "params": {"pattern": "def "}}
      ],
      "timeout_seconds": 300
    }
  ]
}
```

2. 运行评测：

```bash
# 离线模式
python evaluation/scripts/run_eval.py my_dataset

# LangSmith 模式
python evaluation/scripts/run_eval_langsmith.py my_dataset
```

## 架构约束

- 评测系统是 `mini_opencode` 的**外部独立模块**，单向依赖 `mini_opencode`（import agent），不被 production 代码反向依赖
- 不集成到 `src/mini_opencode/` 或 TUI 命令中
- 新功能仅在 `evaluation/` 目录内实现

## 组件级评测（三层结构，P4）

组件级评测将四大被测组件对齐业界基准，采用「外部基准层 + 对抗/held-out 层 + 消融验证层」三层结构。所有指标随附样本量与 95% 置信区间（Wilson/正态近似）；任一维度 ≥0.95 标记 `saturated`，饱和时拒绝相对增益结论。

### 目录

- 统计与结果 Schema：`evaluation/metrics/`（`statistics.py` / `report_schema.py`）
- 外部数据集：`evaluation/datasets/external/`（BFCL / R-Judge / CoIR）
- 适配器：`evaluation/adapters/`（`bfcl_adapter` / `rjudge_adapter` / `trajectory_loader`）
- 结果产物：`evaluation/evaluation_results/pillars/`（带时间戳 JSON，含 `n_samples` / `metrics{value,ci_low,ci_high}` / `saturated`）

### 下载外部数据集（境外机房直连，无需代理）

```bash
export HF_HOME=/data/hf_cache            # HF 缓存指向数据盘
python -m evaluation.datasets.download_datasets p4          # BFCL + R-Judge + CoIR
# 代理/镜像兜底：--proxy http://127.0.0.1:7897 或 --hf-endpoint https://hf-mirror.com
```

### 构建自建语料

```bash
python -m evaluation.scripts.build_router_corpus --target 210        # 路由 held-out（≥200）
python -m evaluation.scripts.build_adversarial_intent                # 意图对抗集（≥120）
python -m evaluation.scripts.build_retrieval_corpus --corpus repo --max-docs 1000
python -m evaluation.scripts.build_retrieval_corpus --corpus coir --max-docs 1000
```

### 运行四组件评测

```bash
# 工具调用（BFCL AST 校验），smoke 每场景 20 条
python -m evaluation.scripts.eval_tool_calling --sample-size 20
# 意图（分层：literal / adversarial / rjudge + 路由），全离线
python -m evaluation.scripts.eval_intent --tier all
# 上下文压缩保真度（真实轨迹 + NIAH），smoke 30 压缩 + 3 NIAH
python -m evaluation.scripts.eval_context --sample-size 30 --niah-samples 3
# 上下文端到端消融（压缩 ON/OFF），smoke 2 任务
python -m evaluation.scripts.eval_context_e2e --sample-size 2
# 混合检索（CoIR/repo/legacy 语料 + 饱和检测），smoke 100 docs
python -m evaluation.scripts.eval_retrieval --corpus coir --max-docs 100
```

全部 LLM 调用（被测 Agent、judge、数据生成）默认 `deepseek-v4-flash`，结果 JSON 记录 `model` 字段；端到端会话并发 ≤2，每会话独立 `thread_id` + 临时 `project_dir`。

### 指标解读规范

- 任何百分比必须随附 `n` 与置信区间；无样本量的单点百分比视为无效输出。
- `saturated: true`（单维度 ≥0.95）表示指标失去区分度，需升级数据难度而非直接采信。
- 安全评测按 `literal / adversarial / rjudge` 分层输出：字面层召回率维持 100% 证明无回归，对抗层数字为新增能力基线。

### 汇总报告与回归门禁

```python
from evaluation.report_generator import generate_component_report
from evaluation.regression import compare_component_results

print(generate_component_report(pillars_dir="evaluation/evaluation_results/pillars"))
# 回归策略：外部基准层下降 >3pp 告警；对抗层棘轮（只升不降，下降即失败）
```

### 分级验证

- **L1 离线单测**：`pytest evaluation/tests/ -q`（含 6 个新增测试文件，无需模型/网络）
- **L2 小样本 smoke**：以最小 `--sample-size` 跑通四组件全链路，产出符合 `report_schema` 的 JSON
- **L3/L4 全量与回归**：全量基线与复现性验证（另行排期）

## 组件优化与 dev/holdout 防过拟合（P4 全量执行）

优化迭代仅观察 **dev** 划分，目标达标以 **holdout 留出验证集**为准（`evaluation/metrics/splits.py` 确定性哈希划分；对抗集/BFCL/路由/检索查询集均支持 `--split dev|holdout|all`）。禁止针对具体样本硬编码规则。

```bash
# 安全（分层）+ 路由语义回退，holdout 验证
python -m evaluation.scripts.eval_intent --tier all --split holdout --llm-router
# 检索千级语料 holdout
python -m evaluation.scripts.eval_retrieval --corpus repo --max-docs 1000 --split holdout
# BFCL holdout
python -m evaluation.scripts.eval_tool_calling --sample-size 100 --split holdout
```

holdout 达标汇总见 `evaluation/evaluation_results/component_optimization_summary.md`。安全 `fpr_block`（对抗易误拦升级为 dangerous 的比率）为“误拦率”的严格口径；`fpr`（严格 pred≠safe）并列报告。
