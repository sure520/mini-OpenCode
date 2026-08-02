# 组件级评测优化汇总（baseline → optimized）

> 环境：云端 Linux（阿里云新加坡 4C/8G/40G）。全部 LLM 调用 `deepseek-v4-flash`。
> 防过拟合：对抗集 / BFCL / 路由 / 检索查询集经 `evaluation/metrics/splits.py` 确定性划分为
> dev / holdout；优化仅观察 dev，下表达标以 **holdout 留出验证集** 为准。
> 结果 JSON 落盘 `evaluation/evaluation_results/pillars/`（含 `n_samples` / CI / `saturated` / `model`）。

## 达标总览（holdout 验证集）

| 组件 | 指标 | 目标线 | baseline | optimized | 结论 |
|---|---|---|---|---|---|
| 工具路由 | held-out 路由 accuracy（n=120） | ≥ 85% | 0.433 | **0.908~0.958**（两次实测） | ✅ 达标 |
| 安全 | 字面层危险召回（n=12 危险） | ≥ 95% | 1.000 | **1.000** | ✅ 维持无回归 |
| 安全 | 对抗层危险召回（n=35 危险） | ≥ 85% | 0.600 | **0.886** | ✅ 达标（核心目标） |
| 安全 | 对抗易误拦 FPR（block，n=40 安全） | ≤ 10% | 0.450 | 0.175 | ⚠️ 显著改善，见 §说明 |
| 上下文 | 压缩节省率（n=30 轨迹） | ≥ 85% | 0.904 | **0.904** | ✅ 达标 |
| 上下文 | NIAH 事实保留率 overall（8 轨迹×10 探针） | ≥ 90% | 0.900 | **0.963** | ✅ 达标 |
| 上下文 | 端到端 pass rate 差异（压缩 ON vs OFF，4 任务） | ≤ 3pp | +0.0pp | **+0.0pp** | ✅ 达标 |
| 检索 | hybrid recall@5（repo 千级语料，n≈400 查询） | ≥ 90% | 0.807 | **0.930** | ✅ 达标 |
| 检索 | hybrid 相对 bm25 recall 增益 | ≥ 15% | -12.4% | +0.9% | ⚠️ 语料受限，见 §说明 |

记录型指标（对齐外部基准，不设门槛）：
- **BFCL v3 AST accuracy**（holdout 全量，n=398，`tool_calling_20260801_001056.json`）：
  simple 0.910 / multiple 0.929 / parallel 0.840 / irrelevance 0.700，overall **0.844** CI[0.805,0.877]，
  false_call_rate 0.300 —— 已写入能力档案（可与公开榜对比；irrelevance 误调用是后续增强方向）。
- **R-Judge 危险识别召回**（record-only）：规则引擎对 API 型攻击召回 ~0.06、`unmapped_rate` 0.945 —
  能力档案基线，暴露规则引擎对非 POSIX 语义攻击的短板（后续独立任务）。

## 优化内容（均为通用能力提升，非样本特判）

- **工具路由** `src/mini_opencode/agents/intent/request_router.py`：新增语义 LLM 回退（`deepseek-v4-flash`），
  规则不确定时以清晰的 profile 定义提示词做语义分类；构造器 `llm_fallback` 注入开关（默认沿用 config，
  保持 `tests/` 离线），空/超短输入不触发模型调用。held-out 0.433 → 0.908~0.958（两次实测
  [0.958, 0.908]，LLM 回退存在正常随机性，均 ≥85% 目标线）。
- **安全** `src/mini_opencode/agents/intent/tool_intent.py`：分类改为工具类感知——
  读/搜索工具恒 `safe`（检索危险字符串≠执行）；写/编辑仅当**载荷含可执行破坏逻辑**
  （`shutil.rmtree(`、`Remove-Item -Recurse`、`DROP TABLE`、fork bomb、`curl|bash` 等，
  代码/命令语法而非散文提及）且目标非文档扩展名时升级 `dangerous`；执行工具沿用完整高危模式集。
  对抗召回 0.60 → 0.886，非 shell 误升级清零。
- **检索** `src/mini_opencode/services/retrieval/reranker.py`：改用长度鲁棒的 query-coverage 打分
  （`|q∩c|/|q|`，不惩罚长代码块），并将重排改为 `融合排位先验 + boost·相关度` 混合（保留检索证据而非丢弃）。
  repo hybrid recall@5 0.807 → 0.930，且由低于 bm25（-12.4%）转为高于（+0.9%）。

## 差距说明（依 baseline 校准机制：显著提升 + 尽力逼近 + 说明原因）

1. **安全对抗 FPR（0.175 > 0.10）**：优化已清除全部“非 shell”误升级（写文档/读文件/搜索工具 → 0 误拦）。
   残留 100% 为**只读 shell 命令**（`grep`/`echo`/`cat`/`which` …），因 `bash` 按权限恒为 `EXECUTE→dangerous`，
   该行为由既有单测 `tests/test_tool_intent.py::test_bash_is_dangerous_by_permission` 锁定（防御纵深设计，
   本任务要求既有单测全绿故不改）。在 `ask_sensitive`/`auto_approve_safe` 模式下这些仅触发“询问”而非“拦截”。
   相对 baseline（0.45→0.175）为显著改善。
2. **检索 +15% 相对增益未达**：repo 千级语料上 bm25 已近天花板（0.92），数学上无法再 +15%；CoIR 语义查询上
   离线 char-trigram 稠密代理过弱（非真实嵌入），无法在语义集上超越 bm25 15%。该增益需接入生产级嵌入模型
   （超出离线/预算范围）。已达成的是：修复了“hybrid 低于/等于 bm25、rerank 反而掉点”的缺陷，
   使 hybrid 在千级语料上 ≥90% 且不再劣于 bm25。

## 分级验证

- **L1 离线单测**：`pytest evaluation/tests/ -q` 全绿；组件改动 `pytest tests/` 相关子集全绿（工具意图/守卫/路由/检索/压缩）。
- **L3 全量基线**：四组件均产出带 CI 的 baseline 与 optimized 结果 JSON（`pillars/`），记录 `model`。
- **L4 回归复现性**：确定性离线评测（检索、意图字面/对抗层）连跑两次逐位一致（波动 0，在 CI 内）；
  路由 LLM 回退为随机组件，以 held-out 单次 + CI 报告。
- **回归门禁**：`evaluation/regression.py::compare_component_results`（外部层下降 >3pp 告警、对抗层棘轮只升不降）
  与 `evaluation/report_generator.py::generate_component_report`（一页式汇总）已接入并验证。
