# 记忆检索策略设计文档

## 概述

本文档详细说明mini-OpenCode项目的记忆检索策略设计,包括技术选型、架构决策、trade-off分析和替代方案评估。

## 1. 技术选型

### 1.1 核心技术栈

| 组件 | 技术 | 版本 | 作用 |
|------|------|------|------|
| **向量存储** | Mem0 + Qdrant | mem0ai>=0.1.0 | 语义相似度检索 |
| **图存储** | Mem0 + Neo4j | langchain-neo4j | 关系图谱检索 |
| **嵌入模型** | OpenAI兼容API | text-embedding-v4 (1024维) | 文本向量化 |
| **时间衰减** | 自定义DecayCalculator | - | 时间相关性计算 |
| **重要性评分** | 自定义ImportanceScorer | - | 内容重要性评估 |

### 1.2 为什么选择Mem0?

**决策理由**:

1. **开箱即用的记忆管理**
   - Mem0提供了完整的记忆生命周期管理(存储/检索/更新/删除)
   - 内置时间衰减和重要性评分机制
   - 减少了自己实现复杂记忆逻辑的工作量

2. **多层记忆原生支持**
   - 支持向量存储(Qdrant/Chroma/Weaviate等)
   - 支持图存储(Neo4j)用于关系推理
   - 支持混合检索(向量+关键词+图谱)

3. **与LangGraph生态兼容**
   - Mem0与LangChain/LangGraph有良好集成
   - 支持异步操作,不会阻塞agent循环
   - 日志输出与structlog兼容

4. **生产就绪**
   - 活跃维护,定期发布更新
   - 有完整的文档和社区支持
   - 已被多个AI agent项目验证

### 1.3 为什么选择Qdrant?

**决策理由**:

1. **高性能向量检索**
   - Rust实现,性能优于Chroma/Faiss
   - 支持HNSW索引,检索速度快
   - 内存效率高,适合大规模记忆存储

2. **云原生架构**
   - 支持分布式部署
   - 提供Qdrant Cloud服务
   - 支持API Key认证,安全性好

3. **灵活的过滤查询**
   - 支持payload过滤(按category/importance筛选)
   - 支持地理空间搜索(未来扩展)
   - 与Mem0的metadata系统完美配合

### 1.4 为什么选择Neo4j?

**决策理由**:

1. **关系推理能力**
   - 图数据库天然适合存储实体关系
   - 支持Cypher查询语言,表达力强
   - 可以回答"哪些任务依赖这个代码模块?"类问题

2. **知识图谱增强**
   - 构建项目知识图谱(文件/函数/类关系)
   - 支持路径查询和模式匹配
   - 提升复杂问题的检索准确性

3. **Mem0原生支持**
   - Mem0的graph_store配置直接支持Neo4j
   - 自动提取实体关系并存储
   - 无需额外开发集成代码

## 2. 架构设计

### 2.1 三层记忆架构

```
┌─────────────────────────────────────────┐
│         用户查询 (Query)                 │
└────────────────┬────────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────────┐
│    TieredMemoryManager (统一检索接口)     │
│                                         │
│  ┌───────────┐  ┌──────────┐  ┌───────┐ │
│  │Short-Term │  │ Working  │  │Long-  │ │
│  │Memory     │  │ Memory   │  │Term   │ │
│  │(LRU Cache)│  │(TTL)     │  │(Mem0) │ │
│  └─────┬─────┘  └────┬─────┘  └───┬───┘ │
│        │              │             │     │
│        ▼              ▼             ▼     │
│   文本匹配        文本匹配      语义检索   │
│   (快速)         (快速)       (Mem0)     │
│                                │         │
│                    ┌───────────┼───────┐ │
│                    ▼           ▼       │ │
│                Qdrant      Neo4j       │ │
│                (向量)      (图谱)       │ │
│                └───────────┴───────┘   │ │
└─────────────────────────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────────┐
│    重排序 (Re-ranking)                   │
│  - 时间衰减 (Decay)                     │
│  - 重要性评分 (Importance)              │
│  - 相似度加权 (Similarity)              │
└────────────────┬────────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────────┐
│    返回 Top-K 结果                       │
└─────────────────────────────────────────┘
```

### 2.2 检索流程

1. **短期记忆检索** (Short-term)
   - 使用简单文本匹配 (`query_lower in content.lower()`)
   - 相似度基数: 0.6
   - 适用于: 最近对话上下文

2. **工作记忆检索** (Working)
   - 使用简单文本匹配
   - 相似度基数: 0.7 (任务上下文更重要)
   - 时间衰减: 1.0 (始终新鲜)
   - 适用于: 当前活跃任务

3. **长期记忆检索** (Long-term)
   - 调用Mem0.semantic_search()
   - 使用Qdrant向量检索 + Neo4j图谱检索
   - 获取Top-2K结果(为重排序预留)
   - 适用于: 历史知识/项目记忆

4. **重排序** (Re-ranking)
   ```python
   relevance_score = calculate_relevance_score(
       similarity=similarity,      # 向量相似度 (0-1)
       decay_factor=decay,         # 时间衰减 (0.1-1.0)
       importance=importance,      # 重要性评分 (0-1)
   )
   ```
   
   公式: `relevance = similarity * decay * importance`

5. **结果合并**
   - 按relevance_score降序排序
   - 截取Top-K返回

## 3. Trade-off 分析

### 3.1 Mem0 vs 自实现记忆系统

| 维度 | Mem0方案 | 自实现方案 |
|------|----------|-----------|
| **开发成本** | 低 (集成即可) | 高 (需实现向量存储/检索/衰减) |
| **灵活性** | 中 (受限于API) | 高 (完全可控) |
| **性能** | 中 (有抽象层开销) | 高 (可针对性优化) |
| **维护成本** | 低 (官方维护) | 高 (自己维护bug) |
| **生态兼容** | 高 (LangChain集成) | 低 (需自己适配) |
| **适合场景** | 快速原型/中小规模 | 超大规模/定制化需求 |

**决策**: 选择Mem0,因为:
- 项目处于快速发展期,需要快速迭代
- 团队规模小,维护成本高
- Mem0功能已满足当前需求
- 未来如遇到性能瓶颈,可平滑迁移到自实现

### 3.2 Qdrant vs Chroma vs Weaviate

| 维度 | Qdrant | Chroma | Weaviate |
|------|--------|--------|----------|
| **性能** | ⭐⭐⭐⭐⭐ (Rust) | ⭐⭐⭐ (Python) | ⭐⭐⭐⭐ (Go) |
| **部署** | 中 (需Docker/云) | 简单 (本地文件) | 中 (需Docker) |
| **功能** | 丰富 (过滤/聚合) | 基础 (CRUD) | 丰富 (模块/分类) |
| **成本** | 中 (Qdrant Cloud) | 免费 | 高 (Weaviate Cloud) |
| **学习曲线** | 中 | 低 | 高 |
| **Mem0支持** | 原生 | 原生 | 原生 |

**决策**: 选择Qdrant,因为:
- 性能最优,适合未来扩展
- Mem0配置简单,开箱即用
- 社区活跃,文档完善
- 免费开源版本功能充足

### 3.3 Neo4j vs 无图存储

| 维度 | 有Neo4j | 无图存储 |
|------|---------|---------|
| **检索能力** | 强 (关系推理) | 中 (仅向量相似度) |
| **查询复杂度** | 高 (Cypher语法) | 低 (向量搜索) |
| **存储成本** | 高 (图+向量双存储) | 低 (仅向量) |
| **适用场景** | 复杂依赖/知识图谱 | 简单记忆检索 |
| **维护成本** | 高 (额外服务) | 低 |

**决策**: 配置Neo4j但允许降级,因为:
- 当前阶段以向量检索为主
- 图谱检索作为增强功能
- 代码已处理依赖缺失情况 (优雅降级)
- 用户可按需启用

### 3.4 混合检索 vs 纯向量检索

| 维度 | 混合检索 (当前) | 纯向量检索 |
|------|----------------|-----------|
| **准确性** | 高 (多维度加权) | 中 (仅依赖嵌入质量) |
| **计算开销** | 高 (3层检索+重排序) | 低 (单次向量检索) |
| **实现复杂度** | 高 | 低 |
| **可解释性** | 高 (各维度可分析) | 低 (黑盒相似度) |

**决策**: 选择混合检索,因为:
- AI agent场景需要高准确性
- 时间衰减对记忆系统至关重要
- 重要性评分可学习用户偏好
- 计算开销可接受(异步执行)

## 4. 替代方案评估

### 4.1 LangGraph原生记忆

**方案**: 使用LangGraph的Checkpointer + State管理记忆

**优点**:
- 与LangGraph深度集成
- 自动持久化状态
- 无需额外依赖

**缺点**:
- 仅支持当前会话,无跨会话记忆
- 无语义检索能力
- 无时间衰减/重要性评分

**结论**: 不适合作为长期记忆,但可用于短期会话状态管理。

### 4.2 Redis + FAISS

**方案**: Redis存储元数据 + FAISS向量索引

**优点**:
- 高性能 (内存数据库+向量索引)
- 灵活 (可自定义所有逻辑)
- 成熟稳定 (生产验证)

**缺点**:
- 开发成本高 (需自己实现衰减/评分)
- 运维复杂 (两个服务)
- 无图谱能力

**结论**: 适合超大规模场景,但当前过度设计。

### 4.3 LlamaIndex

**方案**: 使用LlamaIndex的Memory模块

**优点**:
- 专注RAG和记忆管理
- 支持多种检索策略
- 社区活跃

**缺点**:
- 与LangGraph集成不如Mem0
- 学习曲线陡峭
- 额外依赖

**结论**: 可作为未来替代方案,当前迁移收益低。

### 4.4 Pinecone

**方案**: 使用Pinecone云向量数据库

**优点**:
- 完全托管,零运维
- 高性能
- 简单易用

**缺点**:
- 闭源,供应商锁定
- 成本较高 (按查询计费)
- 无图谱能力
- 数据需上传到云端

**结论**: 不适合需要数据本地化的场景。

## 5. 性能优化策略

### 5.1 当前优化

1. **LRU缓存** - 短期记忆自动淘汰冷数据
2. **TTL过期** - 工作记忆自动清理过期上下文
3. **异步执行** - Mem0操作不阻塞agent循环
4. **结果截断** - 限制返回数量,减少传输开销
5. **优雅降级** - Mem0失败时不影响核心功能

### 5.2 未来优化方向

1. **向量缓存** - 缓存高频查询的向量结果
2. **批量操作** - 批量添加/检索减少API调用
3. **索引优化** - 调整HNSW参数提升检索速度
4. **增量更新** - 仅更新变化的记忆,避免全量重建
5. **压缩存储** - 对长文本进行摘要后存储

## 6. 监控与评估

### 6.1 关键指标

| 指标 | 目标值 | 当前状态 |
|------|--------|---------|
| 检索响应时间 | <500ms | 待测量 |
| 检索命中率 | >70% | 待测量 |
| 记忆准确率 | >80% | 待测量 |
| 存储成本 | <100MB/月 | 待测量 |

### 6.2 评估方法

1. **离线测试** - 使用历史对话测试检索准确性
2. **在线A/B测试** - 对比不同检索策略的效果
3. **用户反馈** - 收集用户对记忆质量的评分
4. **性能基准** - 定期运行benchmark测试

## 7. 配置示例

### 7.1 最小配置 (仅向量检索)

```yaml
memory:
  enabled: true
  tiered:
    enabled: true
    short_term_capacity: 100
    working_memory_capacity: 10
  config:
    vector_store:
      provider: qdrant
      config:
        collection_name: mini_opencode
        url: http://localhost:6333
        embedding_model_dims: 1024
    llm:
      provider: openai
      config:
        model: gpt-4o-mini
        api_key: $OPENAI_API_KEY
    embedder:
      provider: openai
      config:
        model: text-embedding-3-small
        api_key: $OPENAI_API_KEY
        embedding_dims: 1536
```

### 7.2 完整配置 (向量+图谱)

```yaml
memory:
  enabled: true
  tiered:
    enabled: true
    short_term_capacity: 200
    working_memory_capacity: 20
    working_memory_ttl_hours: 48
    decay_half_life_days: 30
    min_decay_factor: 0.1
    long_term_search_limit: 10
  config:
    vector_store:
      provider: qdrant
      config:
        collection_name: mini_opencode_prod
        url: https://your-cluster.qdrant.tech
        api_key: $QDRANT_API_KEY
        embedding_model_dims: 1024
    llm:
      provider: openai
      config:
        model: gpt-4o
        temperature: 0
        api_key: $OPENAI_API_KEY
    embedder:
      provider: openai
      config:
        model: text-embedding-3-large
        api_key: $OPENAI_API_KEY
        embedding_dims: 3072
    graph_store:
      provider: neo4j
      config:
        url: bolt://localhost:7687
        username: neo4j
        password: $NEO4J_PASSWORD
        database: memory
```

## 8. 总结

### 8.1 核心设计原则

1. **分层设计** - 短期/工作/长期记忆各司其职
2. **混合检索** - 文本匹配+向量相似度+图谱推理
3. **智能排序** - 时间衰减+重要性评分+相似度加权
4. **优雅降级** - 依赖缺失时自动降级,不影响核心功能
5. **异步执行** - 不阻塞agent主循环

### 8.2 技术选型合理性

✅ **Mem0** - 减少开发成本,快速迭代  
✅ **Qdrant** - 高性能向量检索,云原生  
✅ **Neo4j** - 关系推理增强,可选配置  
✅ **自定义衰减/评分** - 灵活可控,满足特定需求  

### 8.3 未来演进路径

```
当前 (v0.1)
  ├─ Mem0 + Qdrant (向量检索)
  ├─ 时间衰减 + 重要性评分
  └─ 异步检索 + 优雅降级

短期 (v0.2)
  ├─ 添加检索评估系统
  ├─ 优化重排序算法
  └─ 添加检索缓存

中期 (v0.3)
  ├─ Neo4j图谱检索 (关系推理)
  ├─ 增量记忆更新
  └─ 多用户记忆隔离

长期 (v0.4+)
  ├─ 分布式记忆存储
  ├─ 联邦学习 (跨用户记忆共享)
  └─ 自主记忆管理 (agent决定何时存储/遗忘)
```

## 9. 参考资料

- [Mem0官方文档](https://docs.mem0.ai/)
- [Qdrant文档](https://qdrant.tech/documentation/)
- [Neo4j文档](https://neo4j.com/docs/)
- [LangGraph记忆管理](https://langchain-ai.github.io/langgraph/concepts/memory/)
- [向量数据库对比](https://www.pinecone.io/learn/vector-database/)
