# 项目根目录统一管理测试指南

## 问题背景

之前存在 API 和 Agent 使用不同目录源的问题：
- API 层：从环境变量 `PROJECT_ROOT` 或 `os.getcwd()` 获取
- Agent 层：通过 `project.py` 模块级别初始化，默认为 `Path.cwd()`

## 统一方案

### 核心改动

1. **project.py** - 集中管理项目根目录
   - 支持从环境变量 `PROJECT_ROOT` 自动初始化
   - 添加 `set_root_dir()` 方法用于动态更改
   - 使用懒加载单例模式

2. **所有 Agent 初始化函数** - 统一使用 project 模块
   - `coding_agent.py`
   - `workflow.py`
   - `subagents_workflow.py`
   - 移除了手动设置 `project.root_dir` 的代码

3. **API 层** - 新增动态设置端点
   - `GET /api/project-root` - 获取当前项目根目录
   - `POST /api/project-root` - 动态设置项目根目录

## 测试步骤

### 1. 环境变量测试

```bash
# 设置环境变量
export PROJECT_ROOT="/path/to/your/project"

# 启动 API 服务
make api

# 测试获取项目根目录
curl http://localhost:8000/api/project-root
# 应该返回: {"project_root": "/path/to/your/project"}
```

### 2. 动态设置测试

```bash
# 设置新的项目根目录
curl -X POST http://localhost:8000/api/project-root \
  -H "Content-Type: application/json" \
  -d '{"path": "/path/to/new/project"}'

# 验证设置成功
curl http://localhost:8000/api/project-root
# 应该返回: {"project_root": "/path/to/new/project"}
```

### 3. Agent 操作目录测试

启动 Agent 后，所有文件操作应该限制在设置的项目根目录内：

```python
# 测试文件读取
from mini_opencode import project
print(f"Current project root: {project.root_dir}")

# 使用 text_editor 工具
# 所有路径验证都会基于 project.root_dir
```

### 4. 前端集成测试

1. 打开前端应用
2. File Explorer 应该显示当前项目根目录的文件树
3. 如果支持动态切换，调用 `setProjectRoot()` API
4. File Explorer 应该自动刷新显示新目录的文件树

## 验证要点

- ✅ API 返回的项目根目录与 Agent 操作目录一致
- ✅ 环境变量 `PROJECT_ROOT` 优先级最高
- ✅ 动态设置后，所有组件同步更新
- ✅ 路径验证在所有工具中生效
- ✅ 文件操作限制在项目根目录内

## 回滚方案

如果遇到问题，可以：

1. 重启 API 服务，重新读取环境变量
2. 清除 Python 模块缓存：`find . -type d -name __pycache__ -exec rm -rf {} +`
3. 检查环境变量：`echo $PROJECT_ROOT`

## 配置文件示例

在 `langgraph.json` 中设置：

```json
{
  "env": {
    "PROJECT_ROOT": "/absolute/path/to/your/project"
  }
}
```

在 `.env` 文件中设置：

```env
PROJECT_ROOT=/absolute/path/to/your/project
```
