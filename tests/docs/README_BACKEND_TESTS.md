# 后端 API 测试指南

本文档说明如何运行和使用为 mini-OpenCode 后端创建的功能测试。

## 测试文件结构

```
tests/
├── conftest.py                  # 测试 fixtures 和 mocks
├── test_api_status.py          # 状态检查 API 测试 (TC-001 到 TC-002)
├── test_api_sessions.py        # 会话管理 API 测试 (TC-101 到 TC-501)
├── test_api_files.py           # 文件操作 API 测试 (TC-601 到 TC-1105)
├── test_api_memory.py          # 记忆管理 API 测试 (TC-1201 到 TC-1502)
├── test_api_agui.py            # AG-UI 协议端点测试 (TC-1601 到 TC-1603)
└── run_backend_tests.py        # 测试运行脚本
```

## 快速开始

### 1. 安装依赖

确保已安装项目依赖：

```bash
uv sync
```

### 2. 可编辑安装

确保项目已可编辑安装（重要！）：

```bash
uv pip install -e .
```

### 3. 运行所有测试

使用测试运行脚本：

```bash
# 基本运行
python tests/run_backend_tests.py

# 详细输出
python tests/run_backend_tests.py --verbose

# 带覆盖率报告
python tests/run_backend_tests.py --coverage
```

或直接使用 pytest：

```bash
# 运行所有后端测试
pytest tests/test_api_*.py -v

# 运行特定测试文件
pytest tests/test_api_sessions.py -v

# 运行特定测试类
pytest tests/test_api_sessions.py::TestCreateSession -v

# 运行特定测试函数
pytest tests/test_api_sessions.py::TestCreateSession::test_create_session_with_project_root -v
```

### 4. 查看覆盖率报告

如果使用 `--coverage` 选项，会在 `tests/htmlcov/` 目录生成 HTML 报告：

```bash
# 在浏览器中打开覆盖率报告
start tests/htmlcov/index.html  # Windows
open tests/htmlcov/index.html   # macOS
xdg-open tests/htmlcov/index.html  # Linux
```

## 测试覆盖的 API 端点

### 1. 状态检查 API
- `GET /api/status` - 获取后端服务状态

### 2. 会话管理 API
- `POST /api/sessions` - 创建新会话
- `GET /api/sessions` - 列出所有会话
- `GET /api/sessions/{session_id}` - 获取会话详情
- `DELETE /api/sessions/{session_id}` - 删除会话
- `POST /api/sessions/{session_id}/clear` - 清空会话

### 3. 文件操作 API
- `POST /api/files/read` - 读取文件
- `POST /api/files/write` - 写入文件
- `POST /api/files/edit` - 编辑文件
- `GET /api/files/tree` - 获取目录树
- `GET /api/files/ls` - 列出目录内容
- `POST /api/files/grep` - 搜索文件内容

### 4. 记忆管理 API
- `GET /api/memory/stats` - 获取记忆统计
- `POST /api/memory/add` - 添加记忆
- `POST /api/memory/search` - 搜索记忆
- `POST /api/memory/context` - 获取记忆上下文

### 5. AG-UI 协议端点
- `GET /coding-agent` - Agent 信息查询
- `GET /workflow-agent` - Workflow Agent 信息查询
- `POST /coding-agent` - AG-UI 协议端点（支持 SSE 流式响应）

## 测试用例说明

### 状态检查 (2 个用例)
- **TC-001**: 正常获取状态
- **TC-002**: 服务未初始化时的状态

### 会话管理 (7 个用例)
- **TC-101, TC-102**: 创建会话（带/不带项目根路径）
- **TC-201, TC-202**: 列出会话（全部/按项目过滤）
- **TC-301, TC-302**: 获取会话详情（存在/不存在）
- **TC-401, TC-402**: 删除会话（存在/不存在）
- **TC-501**: 清空会话

### 文件操作 (23 个用例)
- **TC-601 到 TC-604**: 读取文件（正常/范围/不存在/目录）
- **TC-701 到 TC-703**: 写入文件（正常/目录/无效路径）
- **TC-801 到 TC-803**: 编辑文件（正常/不存在字符串/不存在文件）
- **TC-901 到 TC-905**: 获取目录树（项目根/指定/不存在/文件/超深度）
- **TC-1001 到 TC-1005**: 列出目录（内容/匹配/忽略/相对路径/不存在）
- **TC-1101 到 TC-1105**: 搜索文件（正常/不区分大小写/类型/限制/无结果）

### 记忆管理 (8 个用例)
- **TC-1201**: 获取记忆统计
- **TC-1301 到 TC-1303**: 添加记忆（正常/带分类/带元数据）
- **TC-1401, TC-1402**: 搜索记忆（正常/限制数量）
- **TC-1501, TC-1502**: 获取记忆上下文（正常/限制长度）

### AG-UI 协议 (3 个用例)
- **TC-1601**: AG-UI GET 请求
- **TC-1602**: AG-UI POST 请求
- **TC-1603**: AG-UI 流式响应

## Fixtures 说明

`conftest.py` 提供了以下测试 fixtures：

### 基础 Fixtures
- `client`: FastAPI TestClient 实例
- `temp_dir`: 临时目录
- `test_file`: 测试文本文件
- `test_python_file`: 测试 Python 文件

### Mock Fixtures
- `mock_agent`: Mock 编码代理
- `mock_memory_service`: Mock 记忆服务
- `mock_history_manager`: Mock 会话历史管理器
- `mock_tiered_memory`: Mock 分层记忆管理器
- `mock_active_memory`: Mock 活跃记忆
- `mock_sandbox_manager`: Mock 沙箱管理器
- `mock_mcp_tools`: Mock MCP 工具加载器

### 数据 Fixtures
- `sample_session_data`: 示例会话数据

## 故障排除

### 问题 1: ModuleNotFoundError

**症状**: 运行测试时出现 `ModuleNotFoundError: No module named 'mini_opencode'`

**解决方案**:
```bash
# 确保项目已可编辑安装
uv pip install -e .

# 或者设置 PYTHONPATH
export PYTHONPATH=$(pwd)/src:$PYTHONPATH  # Linux/macOS
$env:PYTHONPATH = "$(pwd)/src;$env:PYTHONPATH"  # Windows PowerShell
```

### 问题 2: 测试失败 - Mock 未生效

**症状**: 测试尝试连接真实的外部服务（如 Mem0、Docker）

**解决方案**:
确保使用了正确的 mock fixtures：
```python
def test_example(self, client: TestClient, mock_active_memory):
    # 测试代码
```

### 问题 3: WebSocket 测试失败

**症状**: WebSocket 相关测试失败

**说明**: WebSocket 测试需要特殊处理，当前测试主要覆盖 REST API。WebSocket 测试建议使用专门的 WebSocket 测试客户端。

## 扩展测试

### 添加新测试

1. 创建新的测试文件 `test_api_your_feature.py`
2. 导入必要的 fixtures：
   ```python
   from fastapi.testclient import TestClient
   
   def test_your_feature(client: TestClient, mock_agent):
       # 测试代码
   ```
3. 运行测试验证

### 添加 Integration Tests

对于需要真实外部服务的集成测试：

```python
@pytest.mark.integration
def test_with_real_mem0(client: TestClient):
    """需要真实 Mem0 服务的集成测试"""
    # 测试代码
```

运行集成测试：
```bash
pytest tests/ -m integration -v
```

## 性能测试

当前测试主要覆盖功能验证。对于性能测试，建议使用：

```bash
# 使用 pytest-benchmark
pytest tests/ --benchmark-only

# 或使用 locust 进行负载测试
locust -f load_tests.py
```

## 持续集成

在 CI/CD 中添加测试步骤：

```yaml
# .github/workflows/test.yml
- name: Run Backend Tests
  run: |
    uv pip install -e .
    pytest tests/test_api_*.py --cov=src/mini_opencode/server --cov-report=xml
```

## 测试最佳实践

1. **使用 Mock**: 避免测试依赖外部服务
2. **隔离测试**: 每个测试应该独立运行
3. **清理资源**: 使用 fixtures 自动清理临时文件
4. **明确断言**: 使用描述性的断言消息
5. **覆盖边界情况**: 测试正常路径和错误路径

## 下一步

- [ ] 添加 WebSocket 端点测试
- [ ] 添加更多边界情况测试
- [ ] 添加性能基准测试
- [ ] 添加集成测试（真实外部服务）
- [ ] 提高代码覆盖率到 80%+

## 参考资源

- [FastAPI Testing Documentation](https://fastapi.tiangolo.com/tutorial/testing/)
- [pytest Documentation](https://docs.pytest.org/)
- [TestClient API](https://www.starlette.io/testclient/)
- [Backend Test Plan](../backend_test_plan.md)
