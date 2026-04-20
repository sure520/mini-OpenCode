# mini-OpenCode API 文档

## 目录

- [API 概览](#api-概览)
- [基础信息](#基础信息)
  - [服务地址](#服务地址)
  - [CORS 配置](#cors-配置)
  - [认证方式](#认证方式)
  - [版本信息](#版本信息)
- [API 端点详细文档](#api-端点详细文档)
  - [系统状态](#系统状态)
  - [文件操作 API](#文件操作-api)
    - [读取文件](#读取文件)
    - [写入文件](#写入文件)
    - [编辑文件](#编辑文件)
    - [获取目录树](#获取目录树)
    - [列出目录内容](#列出目录内容)
    - [搜索文件内容](#搜索文件内容)
  - [会话管理 API](#会话管理-api)
    - [列出所有会话](#列出所有会话)
    - [创建新会话](#创建新会话)
    - [获取会话详情](#获取会话详情)
    - [删除会话](#删除会话)
    - [清空会话](#清空会话)
  - [记忆管理 API](#记忆管理-api)
    - [获取记忆统计](#获取记忆统计)
    - [添加记忆](#添加记忆)
    - [搜索记忆](#搜索记忆)
    - [获取记忆上下文](#获取记忆上下文)
  - [AG-UI Agent API](#ag-ui-agent-api)
    - [编码 Agent 信息](#编码-agent-信息)
    - [编码 Agent 端点](#编码-agent-端点)
    - [工作流 Agent 信息](#工作流-agent-信息)
    - [工作流 Agent 端点](#工作流-agent-端点)
  - [终端 WebSocket API](#终端-websocket-api)
    - [终端 WebSocket 连接](#终端-websocket-连接)
- [错误响应格式](#错误响应格式)
- [常见问题](#常见问题)
- [API 使用示例](#api-使用示例)

---

## API 概览

mini-OpenCode 提供了一套完整的 RESTful API，支持以下核心功能模块：

| 模块 | 基础路径 | 描述 |
|------|---------|------|
| 系统状态 | `/api/status` | 服务健康检查和状态查询 |
| 文件操作 | `/api/files` | 文件读取、写入、编辑、搜索等 |
| 会话管理 | `/api/sessions` | 对话会话的 CRUD 操作 |
| 记忆管理 | `/api/memory` | 分层记忆系统的管理接口 |
| AG-UI Agent | `/coding-agent`, `/workflow-agent` | AI Agent 的 AG-UI 协议端点 |
| 终端 WebSocket | `/ws/terminal` | 实时终端 I/O 的 WebSocket 连接 |

---

## 基础信息

### 服务地址

- **默认地址**: `http://localhost:8000`
- **环境变量**:
  - `HOST`: 绑定地址（默认 `0.0.0.0`）
  - `PORT`: 端口号（默认 `8000`）

### CORS 配置

API 默认配置了 CORS 中间件，允许以下来源：

- `http://localhost:3000` (前端开发服务器)
- `http://127.0.0.1:3000`
- 可通过环境变量 `FRONTEND_URL` 自定义

### 认证方式

当前版本**不需要认证**。所有 API 端点都是公开的，适用于本地开发环境。

### 版本信息

- **API 版本**: `0.1.0`
- **OpenAPI 文档**: 启动服务后访问 `http://localhost:8000/docs` 查看交互式文档

---

## API 端点详细文档

### 系统状态

#### GET `/api/status`

获取后端服务的状态信息。

**请求参数**: 无

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功 |

**响应体示例**:

```json
{
  "status": "ok",
  "agent_ready": true,
  "version": "0.1.0"
}
```

**字段说明**:

| 字段 | 类型 | 描述 |
|------|------|------|
| status | string | 服务状态（固定为 "ok"） |
| agent_ready | boolean | AI Agent 是否就绪 |
| version | string | API 版本号 |

---

### 文件操作 API

#### 读取文件

**POST `/api/files/read`**

读取指定文件的内容，支持按行范围读取。

**请求头**:

| 头字段 | 值 | 必需 |
|--------|-----|------|
| Content-Type | application/json | 是 |

**请求体**:

```json
{
  "path": "/absolute/path/to/file.py",
  "read_range": [1, 50]
}
```

| 字段 | 类型 | 必需 | 默认值 | 描述 |
|------|------|------|--------|------|
| path | string | 是 | - | 文件的绝对路径 |
| read_range | [int, int] | 否 | null | 行范围 [start, end]，1-based，-1 表示到文件末尾 |

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功 |
| 400 | 请求参数错误（路径无效等） |
| 500 | 服务器内部错误 |

**成功响应体示例**:

```json
{
  "path": "/home/user/project/main.py",
  "content": "1→def main():\n2→    print('Hello, World!')\n3→\n",
  "total_lines": 3
}
```

| 字段 | 类型 | 描述 |
|------|------|------|
| path | string | 读取的文件路径 |
| content | string | 文件内容（带行号） |
| total_lines | int | 文件总行数 |

**错误响应示例**:

```json
{
  "detail": "Path must be absolute"
}
```

---

#### 写入文件

**POST `/api/files/write`**

写入内容到指定文件。如果文件不存在则创建。

**请求头**:

| 头字段 | 值 | 必需 |
|--------|-----|------|
| Content-Type | application/json | 是 |

**请求体**:

```json
{
  "path": "/absolute/path/to/file.txt",
  "content": "Hello, World!"
}
```

| 字段 | 类型 | 必需 | 默认值 | 描述 |
|------|------|------|--------|------|
| path | string | 是 | - | 文件的绝对路径 |
| content | string | 否 | "" | 要写入的内容 |

**注意**: 如果路径是目录，会返回成功但 success=false 的消息。

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功 |
| 400 | 请求参数错误 |
| 500 | 服务器内部错误 |

**成功响应体示例**:

```json
{
  "path": "/home/user/project/test.txt",
  "success": true,
  "message": "File written successfully at /home/user/project/test.txt"
}
```

| 字段 | 类型 | 描述 |
|------|------|------|
| path | string | 写入的文件路径 |
| success | boolean | 是否成功 |
| message | string | 状态消息 |

---

#### 编辑文件

**POST `/api/files/edit`**

通过替换唯一字符串来编辑文件。

**请求头**:

| 头字段 | 值 | 必需 |
|--------|-----|------|
| Content-Type | application/json | 是 |

**请求体**:

```json
{
  "path": "/absolute/path/to/file.py",
  "old_str": "print('old')",
  "new_str": "print('new')"
}
```

| 字段 | 类型 | 必需 | 默认值 | 描述 |
|------|------|------|--------|------|
| path | string | 是 | - | 文件的绝对路径 |
| old_str | string | 是 | - | 要查找的字符串（必须唯一） |
| new_str | string | 否 | "" | 替换字符串 |

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功 |
| 400 | 请求参数错误（字符串不唯一等） |
| 500 | 服务器内部错误 |

**成功响应体示例**:

```json
{
  "path": "/home/user/project/main.py",
  "success": true,
  "replacements": 1,
  "message": "Successfully replaced 1 occurrence(s)"
}
```

| 字段 | 类型 | 描述 |
|------|------|------|
| path | string | 编辑的文件路径 |
| success | boolean | 是否成功 |
| replacements | int | 替换次数 |
| message | string | 状态消息 |

---

#### 获取目录树

**GET `/api/files/tree`**

获取目录的树形结构。

**查询参数**:

| 参数 | 类型 | 必需 | 默认值 | 描述 |
|------|------|------|--------|------|
| path | string | 否 | 项目根目录 | 目录路径 |
| max_depth | int | 否 | 3 | 最大深度（最大为 3，超过会自动限制为 3） |

**请求示例**:

```
GET /api/files/tree?path=/home/user/project&max_depth=2
```

**注意**: max_depth 参数如果超过 3，会被自动限制为 3。

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功 |
| 400 | 路径不是目录 |
| 404 | 路径不存在 |

**成功响应体示例**:

```json
{
  "path": "/home/user/project",
  "tree": "/home/user/project/\n├── src/\n│   └── main.py\n├── tests/\n└── README.md",
  "dir_count": 2,
  "file_count": 2
}
```

| 字段 | 类型 | 描述 |
|------|------|------|
| path | string | 根目录路径 |
| tree | string | 树形结构文本 |
| dir_count | int | 目录数量 |
| file_count | int | 文件数量 |

---

#### 列出目录内容

**GET `/api/files/ls`**

列出指定目录的内容。

**查询参数**:

| 参数 | 类型 | 必需 | 默认值 | 描述 |
|------|------|------|--------|------|
| path | string | 是 | - | 绝对目录路径（必须是绝对路径） |
| match | string | 否 | null | glob 匹配模式 |
| ignore | string | 否 | null | glob 忽略模式 |

**请求示例**:

```
GET /api/files/ls?path=/home/user/project&match=*.py
```

**注意**: 
- path 必须是绝对路径，否则返回 400 错误
- 目录名会在末尾添加 `/` 后缀
- 会自动应用默认的忽略模式（如 `.git`, `__pycache__` 等）

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功 |
| 400 | 路径无效或不是目录 |
| 403 | 权限不足 |
| 404 | 路径不存在 |

**成功响应体示例**:

```json
{
  "path": "/home/user/project",
  "items": [
    "src/",
    "tests/",
    "main.py",
    "README.md"
  ]
}
```

| 字段 | 类型 | 描述 |
|------|------|------|
| path | string | 目录路径 |
| items | [string] | 文件/目录名列表（目录名带 `/` 后缀） |

---

#### 搜索文件内容

**POST `/api/files/grep`**

使用 ripgrep 搜索文件内容。

**请求头**:

| 头字段 | 值 | 必需 |
|--------|-----|------|
| Content-Type | application/json | 是 |

**请求体**:

```json
{
  "pattern": "def main",
  "path": "/home/user/project",
  "glob": "*.py",
  "output_mode": "files_with_matches",
  "i": true,
  "type": "python",
  "head_limit": 50
}
```

| 字段 | 类型 | 必需 | 默认值 | 描述 |
|------|------|------|--------|------|
| pattern | string | 是 | - | 正则表达式搜索模式 |
| path | string | 否 | 项目根目录 | 搜索路径 |
| glob | string | 否 | null | 文件 glob 过滤器 |
| output_mode | string | 否 | "files_with_matches" | 输出模式: content/files_with_matches/count |
| i | boolean | 否 | false | 是否忽略大小写 |
| type | string | 否 | null | 文件类型过滤器 |
| head_limit | int | 否 | 100 | 最大输出行数 |

**注意**: 
- 依赖 ripgrep (`rg`) 工具，未安装会返回 500 错误
- 默认会忽略常见模式（如 `.git`, `node_modules`, `__pycache__` 等）
- returncode=2 表示 ripgrep 执行错误

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功 |
| 500 | ripgrep 错误或服务器内部错误 |

**成功响应体示例**:

```json
{
  "pattern": "def main",
  "path": "/home/user/project",
  "results": "src/main.py\ntests/test_main.py"
}
```

| 字段 | 类型 | 描述 |
|------|------|------|
| pattern | string | 搜索模式 |
| path | string | 搜索路径 |
| results | string | 搜索结果文本 |

---

### 会话管理 API

#### 列出所有会话

**GET `/api/sessions`**

列出所有保存的对话会话。

**查询参数**:

| 参数 | 类型 | 必需 | 默认值 | 描述 |
|------|------|------|--------|------|
| project_root | string | 否 | null | 按项目根路径过滤 |

**请求示例**:

```
GET /api/sessions?project_root=/home/user/project
```

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功 |

**成功响应体示例**:

```json
{
  "sessions": [
    {
      "id": "session_abc123",
      "timestamp": "2024-01-15T10:30:00",
      "preview": "How to create a REST API?",
      "message_count": 0
    }
  ],
  "total": 1
}
```

| 字段 | 类型 | 描述 |
|------|------|------|
| sessions | [SessionInfo] | 会话信息列表 |
| total | int | 总会话数 |

**SessionInfo 结构**:

| 字段 | 类型 | 描述 |
|------|------|------|
| id | string | 会话 ID |
| timestamp | string | ISO 格式时间戳 |
| preview | string | 第一条用户消息的预览 |
| message_count | int | 会话中的消息数量 |

---

#### 创建新会话

**POST `/api/sessions`**

创建一个新的对话会话，重置当前 Agent。

**请求头**:

| 头字段 | 值 | 必需 |
|--------|-----|------|
| Content-Type | application/json | 是 |

**请求体**:

```json
{
  "project_root": "/home/user/project"
}
```

| 字段 | 类型 | 必需 | 默认值 | 描述 |
|------|------|------|--------|------|
| project_root | string | 否 | null | 会话的项目根路径 |

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功 |

**成功响应体示例**:

```json
{
  "id": "session_xyz789",
  "timestamp": "2024-01-15T11:00:00",
  "project_root": "/home/user/project",
  "messages": []
}
```

| 字段 | 类型 | 描述 |
|------|------|------|
| id | string | 新会话 ID |
| timestamp | string | 创建时间戳 |
| project_root | string | 项目根路径 |
| messages | [dict] | 消息列表（新会话为空） |

---

#### 获取会话详情

**GET `/api/sessions/{session_id}`**

获取特定会话的详细信息，包括所有消息。

**路径参数**:

| 参数 | 类型 | 必需 | 描述 |
|------|------|------|------|
| session_id | string | 是 | 会话 ID |

**请求示例**:

```
GET /api/sessions/session_abc123
```

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功 |
| 404 | 会话不存在 |

**成功响应体示例**:

```json
{
  "id": "session_abc123",
  "timestamp": "2024-01-15T10:30:00",
  "project_root": "/home/user/project",
  "messages": [
    {
      "type": "human",
      "data": {
        "content": "How to create a REST API?",
        "additional_kwargs": {}
      }
    },
    {
      "type": "ai",
      "data": {
        "content": "Here's how to create a REST API...",
        "additional_kwargs": {}
      }
    }
  ]
}
```

| 字段 | 类型 | 描述 |
|------|------|------|
| id | string | 会话 ID |
| timestamp | string | 创建时间戳 |
| project_root | string | 项目根路径 |
| messages | [dict] | 消息字典列表 |

**错误响应示例**:

```json
{
  "detail": "Session session_abc123 not found"
}
```

---

#### 删除会话

**DELETE `/api/sessions/{session_id}`**

删除指定的会话。

**路径参数**:

| 参数 | 类型 | 必需 | 描述 |
|------|------|------|------|
| session_id | string | 是 | 会话 ID |

**请求示例**:

```
DELETE /api/sessions/session_abc123
```

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功 |
| 404 | 会话不存在 |

**成功响应体示例**:

```json
{
  "message": "Session session_abc123 deleted"
}
```

---

#### 清空会话

**POST `/api/sessions/{session_id}/clear`**

清空会话并重置 Agent。

**路径参数**:

| 参数 | 类型 | 必需 | 描述 |
|------|------|------|------|
| session_id | string | 是 | 要清空的会话 ID |

**请求示例**:

```
POST /api/sessions/session_abc123/clear
```

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功 |

**成功响应体示例**:

```json
{
  "session_id": "session_abc123",
  "new_session_id": "session_new456"
}
```

| 字段 | 类型 | 描述 |
|------|------|------|
| session_id | string | 原会话 ID |
| new_session_id | string | 重置后的新会话 ID |

---

### 记忆管理 API

#### 获取记忆统计

**GET `/api/memory/stats`**

获取记忆系统的当前统计信息。

**请求参数**: 无

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功 |

**成功响应体示例**:

```json
{
  "short_term_count": 15,
  "short_term_capacity": 100,
  "working_count": 3,
  "working_capacity": 10,
  "long_term_enabled": true,
  "user_id": "default"
}
```

| 字段 | 类型 | 描述 |
|------|------|------|
| short_term_count | int | 短期记忆数量 |
| short_term_capacity | int | 短期记忆容量（默认 100） |
| working_count | int | 工作记忆数量 |
| working_capacity | int | 工作记忆容量（默认 10） |
| long_term_enabled | boolean | 长期记忆是否启用 |
| user_id | string | 用户 ID |

---

#### 添加记忆

**POST `/api/memory/add`**

添加一条记忆条目到分层存储系统。

**请求头**:

| 头字段 | 值 | 必需 |
|--------|-----|------|
| Content-Type | application/json | 是 |

**请求体**:

```json
{
  "content": "用户偏好使用 Python 3.12",
  "category": "preference",
  "metadata": {
    "source": "user_input"
  }
}
```

| 字段 | 类型 | 必需 | 默认值 | 描述 |
|------|------|------|--------|------|
| content | string | 是 | - | 要存储的内容 |
| category | string | 否 | null | 分类: conversation/task/error/preference/architecture |
| metadata | dict | 否 | {} | 元数据字典 |

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功 |

**成功响应体示例**:

```json
{
  "success": true,
  "memory_id": "mem_xyz789",
  "message": "Memory added to tiered storage"
}
```

| 字段 | 类型 | 描述 |
|------|------|------|
| success | boolean | 是否成功 |
| memory_id | string | 创建的记忆 ID |
| message | string | 状态消息 |

**失败响应示例**:

```json
{
  "success": false,
  "memory_id": "",
  "message": "Memory service is not available"
}
```

---

#### 搜索记忆

**POST `/api/memory/search`**

搜索相关记忆。

**请求头**:

| 头字段 | 值 | 必需 |
|--------|-----|------|
| Content-Type | application/json | 是 |

**请求体**:

```json
{
  "query": "Python version preference",
  "limit": 5
}
```

| 字段 | 类型 | 必需 | 默认值 | 描述 |
|------|------|------|--------|------|
| query | string | 是 | - | 搜索查询 |
| limit | int | 否 | 5 | 最大结果数（1-50） |

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功 |

**成功响应体示例**:

```json
{
  "results": [
    {
      "content": "用户偏好使用 Python 3.12",
      "category": "preference",
      "relevance_score": 0.95,
      "created_at": "2024-01-15T10:30:00"
    }
  ],
  "total": 1
}
```

| 字段 | 类型 | 描述 |
|------|------|------|
| results | [MemorySearchResult] | 搜索结果列表 |
| total | int | 结果总数 |

**MemorySearchResult 结构**:

| 字段 | 类型 | 描述 |
|------|------|------|
| content | string | 记忆内容（最多 500 字符） |
| category | string | 记忆分类 |
| relevance_score | float | 相关性评分 |
| created_at | string | 创建时间 |

---

#### 获取记忆上下文

**POST `/api/memory/context`**

获取格式化的记忆上下文，用于注入到 prompt 中。

**请求头**:

| 头字段 | 值 | 必需 |
|--------|-----|------|
| Content-Type | application/json | 是 |

**请求体**:

```json
{
  "query": "How to use the file API?",
  "max_length": 2000
}
```

| 字段 | 类型 | 必需 | 默认值 | 描述 |
|------|------|------|--------|------|
| query | string | 是 | - | 查询内容 |
| max_length | int | 否 | 2000 | 最大上下文长度 |

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功 |

**成功响应体示例**:

```json
{
  "context": "# Relevant Memory Context\n\n## Preferences\n- User prefers Python 3.12\n\n## Architecture\n- Project uses FastAPI for backend\n"
}
```

| 字段 | 类型 | 描述 |
|------|------|------|
| context | string | 格式化的记忆上下文字符串 |

---

### AG-UI Agent API

AG-UI 协议端点用于 CopilotKit 前端与 AI Agent 的集成。这些端点使用 Server-Sent Events (SSE) 进行流式响应。

#### 编码 Agent 信息

**GET `/coding-agent`**

Agent 发现/健康检查端点。

**请求参数**: 无

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功 |

**响应体示例**:

```json
{
  "name": "coding_agent",
  "description": "Mini-OpenCode coding agent with LangGraph",
  "capabilities": ["agentic_chat"]
}
```

---

#### 编码 Agent 端点

**POST `/coding-agent`**

AG-UI 协议端点，接收用户消息并流式返回 AI Agent 的响应。

**请求头**:

| 头字段 | 值 | 必需 |
|--------|-----|------|
| Content-Type | application/json | 是 |
| Accept | text/event-stream | 推荐 |

**请求体** (RunAgentInput):

```json
{
  "thread_id": "thread_abc123",
  "run_id": "run_xyz789",
  "messages": [
    {
      "role": "user",
      "content": "Create a FastAPI endpoint for user authentication"
    }
  ]
}
```

| 字段 | 类型 | 必需 | 描述 |
|------|------|------|------|
| thread_id | string | 是 | 会话线程 ID |
| run_id | string | 是 | 运行 ID |
| messages | [Message] | 是 | 消息历史 |

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功（SSE 流） |

**SSE 事件流示例**:

```
event: message
data: {"type":"RUN_STARTED","threadId":"thread_abc123","runId":"run_xyz789"}

event: message
data: {"type":"STATE_SNAPSHOT","threadId":"thread_abc123","runId":"run_xyz789","messageId":"msg_123","snapshot":{"status":"processing","currentStep":"thinking"}}

event: message
data: {"type":"TEXT_MESSAGE_START","messageId":"msg_123","role":"assistant"}

event: message
data: {"type":"TEXT_MESSAGE_CONTENT","messageId":"msg_123","delta":"Here's how to create..."}

event: message
data: {"type":"TEXT_MESSAGE_END","messageId":"msg_123"}

event: message
data: {"type":"STATE_SNAPSHOT","threadId":"thread_abc123","runId":"run_xyz789","messageId":"msg_123","snapshot":{"status":"completed","currentStep":"done"}}

event: message
data: {"type":"RUN_FINISHED","threadId":"thread_abc123","runId":"run_xyz789"}
```

**支持的 AG-UI 事件类型**:

| 事件类型 | 描述 |
|---------|------|
| RUN_STARTED | 运行开始 |
| RUN_FINISHED | 运行完成 |
| RUN_ERROR | 运行错误 |
| TEXT_MESSAGE_START | 文本消息开始 |
| TEXT_MESSAGE_CONTENT | 文本消息内容（增量） |
| TEXT_MESSAGE_END | 文本消息结束 |
| TOOL_CALL_START | 工具调用开始 |
| TOOL_CALL_ARGS | 工具调用参数 |
| TOOL_CALL_END | 工具调用结束 |
| STATE_SNAPSHOT | 状态快照 |
| STATE_DELTA | 状态变更 |

---

#### 工作流 Agent 信息

**GET `/workflow-agent`**

工作流 Agent 发现/健康检查端点。

**请求参数**: 无

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功 |

**响应体示例**:

```json
{
  "name": "workflow_agent",
  "description": "Mini-OpenCode multi-agent workflow (Plan-Code-Test-Fix)",
  "capabilities": ["agentic_chat"]
}
```

---

#### 工作流 Agent 端点

**POST `/workflow-agent`**

工作流 Agent 端点，执行 Plan-Code-Test-Fix 多 Agent 工作流。

**请求头**:

| 头字段 | 值 | 必需 |
|--------|-----|------|
| Content-Type | application/json | 是 |
| Accept | text/event-stream | 推荐 |

**请求体**: 与编码 Agent 端点相同（RunAgentInput）

**响应**:

| 状态码 | 描述 |
|--------|------|
| 200 | 成功（SSE 流） |

**SSE 事件特点**:

工作流 Agent 除了标准的 AG-UI 事件外，还会发送子任务进度更新：

```
event: message
data: {"type":"STATE_DELTA","messageId":"msg_123","delta":[{"op":"add","path":"/subtasks/-","value":{"id":"task_1","status":"planning","description":"..."}}]}
```

---

### 终端 WebSocket API

#### 终端 WebSocket 连接

**WebSocket `/ws/terminal`**

提供实时终端 I/O 的 WebSocket 连接，允许前端 xterm.js 终端在后端执行命令。

**连接**:

```javascript
const ws = new WebSocket('ws://localhost:8000/ws/terminal');
```

**客户端消息协议**:

**1. 执行命令**:

```json
{
  "type": "execute",
  "command": "ls -la",
  "timeout": 60
}
```

| 字段 | 类型 | 必需 | 默认值 | 描述 |
|------|------|------|--------|------|
| type | string | 是 | - | 消息类型（"execute"） |
| command | string | 是 | - | 要执行的 shell 命令 |
| timeout | int | 否 | 60 | 超时时间（秒） |

**2. 终止进程**:

```json
{
  "type": "kill"
}
```

**3. 心跳检测**:

```json
{
  "type": "ping"
}
```

**服务器消息协议**:

**1. 命令输出**:

```json
{
  "type": "output",
  "stdout": "total 0\ndrwxr-xr-x  2 user  staff  64 Jan 15 10:00 .\ndrwxr-xr-x  5 user  staff  160 Jan 15 10:00 ..\n",
  "stderr": "",
  "returncode": 0
}
```

| 字段 | 类型 | 描述 |
|------|------|------|
| type | string | 消息类型（"output"） |
| stdout | string | 标准输出 |
| stderr | string | 标准错误 |
| returncode | int | 返回码（0 表示成功） |

**2. 错误消息**:

```json
{
  "type": "error",
  "message": "Empty command"
}
```

**3. 心跳响应**:

```json
{
  "type": "pong"
}
```

**WebSocket 生命周期**:

1. 客户端建立 WebSocket 连接
2. 服务器创建新的终端会话（生成唯一 session_id）
3. 客户端发送 `execute` 消息执行命令
4. 服务器执行命令并返回 `output` 消息
5. 客户端可发送 `kill` 消息终止正在运行的进程
6. 客户端发送 `ping` 消息进行心跳检测
7. 客户端断开连接时，服务器清理会话

---

## 错误响应格式

所有 API 端点在发生错误时返回统一的错误响应格式：

```json
{
  "detail": "错误描述信息"
}
```

**常见 HTTP 状态码**:

| 状态码 | 描述 | 常见原因 |
|--------|------|----------|
| 400 | 请求错误 | 参数无效、路径不是绝对路径、路径不是目录等 |
| 403 | 禁止访问 | 权限不足 |
| 404 | 未找到 | 文件/会话/路径不存在 |
| 500 | 服务器内部错误 | 系统异常、ripgrep 错误等 |

---

## 常见问题

### 1. 路径必须是绝对路径

文件操作 API（read, write, edit, ls）要求所有路径必须是绝对路径。相对路径会返回 400 错误。

**解决方案**: 使用 `os.path.abspath()` 或 `Path.resolve()` 转换路径。

**代码位置**: `src/mini_opencode/server/api/files.py` L52, L82, L113, L179

### 2. AG-UI 端点同时支持 GET 和 POST

AG-UI 端点（`/coding-agent`, `/workflow-agent`）必须同时支持 GET 和 POST 方法：
- **GET**: 用于服务发现和.health check
- **POST**: 用于实际的 Agent 运行

**代码位置**: `src/mini_opencode/server/api/agui.py` L46, L63, L73, L343

### 3. WebSocket 连接和工作目录

确保后端服务正在运行，并且 WebSocket 端点路径正确（`/ws/terminal`）。

**工作目录**: WebSocket 连接时会使用 `PROJECT_ROOT` 环境变量指定的目录，如果未设置则使用当前工作目录。

**代码位置**: `src/mini_opencode/server/api/terminal.py` L122

### 4. 记忆服务不可用和两种模式

如果记忆统计显示 `long_term_enabled: false`，检查 `config.yaml` 中的记忆配置和 `.env` 文件中的 API 密钥。

**注意**: 记忆系统支持两种模式：
- **TieredMemoryManager**: 分层记忆管理（短期、工作、长期）
- **Flat MemoryService**: 平面记忆管理

API 会自动检测并适配这两种模式。

**代码位置**: `src/mini_opencode/server/api/memory.py` L38-54, L76-109

### 5. ripgrep 未安装

`/api/files/grep` 端点依赖 ripgrep (`rg`)。如果未安装，会返回 500 错误（returncode=2）。

**安装方法**:
- macOS: `brew install ripgrep`
- Ubuntu: `apt-get install ripgrep`
- Windows: `choco install ripgrep` 或从 [GitHub Releases](https://github.com/BurntSushi/ripgrep/releases) 下载

**代码位置**: `src/mini_opencode/server/api/files.py` L222-256

### 8. AG-UI SSE 流式响应

AG-UI 端点使用 Server-Sent Events (SSE) 进行流式响应，响应头包含：
- `Cache-Control: no-cache`
- `Connection: keep-alive`
- `X-Accel-Buffering: no`

**代码位置**: `src/mini_opencode/server/api/agui.py` L335-339, L494-498

---

## API 使用示例

### Python 示例

```python
import requests

BASE_URL = "http://localhost:8000/api"

# 1. 检查服务状态
response = requests.get(f"{BASE_URL}/status")
print(response.json())

# 2. 读取文件
response = requests.post(
    f"{BASE_URL}/files/read",
    json={"path": "/home/user/project/main.py", "read_range": [1, 10]}
)
print(response.json())

# 3. 写入文件
response = requests.post(
    f"{BASE_URL}/files/write",
    json={"path": "/home/user/project/test.txt", "content": "Hello, World!"}
)
print(response.json())

# 4. 列出会话
response = requests.get(f"{BASE_URL}/sessions")
print(response.json())

# 5. 添加记忆
response = requests.post(
    f"{BASE_URL}/memory/add",
    json={
        "content": "项目使用 FastAPI 框架",
        "category": "architecture",
        "metadata": {"framework": "fastapi"}
    }
)
print(response.json())

# 6. 搜索记忆
response = requests.post(
    f"{BASE_URL}/memory/search",
    json={"query": "框架选择", "limit": 5}
)
print(response.json())
```

### JavaScript 示例

```javascript
const BASE_URL = "http://localhost:8000/api";

// 1. 检查服务状态
fetch(`${BASE_URL}/status`)
  .then(res => res.json())
  .then(data => console.log(data));

// 2. 读取文件
fetch(`${BASE_URL}/files/read`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    path: "/home/user/project/main.py",
    read_range: [1, 10]
  })
})
  .then(res => res.json())
  .then(data => console.log(data));

// 3. WebSocket 终端连接
const ws = new WebSocket("ws://localhost:8000/ws/terminal");

ws.onopen = () => {
  console.log("Connected to terminal");
  ws.send(JSON.stringify({
    type: "execute",
    command: "ls -la",
    timeout: 60
  }));
};

ws.onmessage = (event) => {
  const data = JSON.parse(event.data);
  if (data.type === "output") {
    console.log("stdout:", data.stdout);
    console.log("stderr:", data.stderr);
  }
};
```

### cURL 示例

```bash
# 检查服务状态
curl -X GET http://localhost:8000/api/status

# 读取文件
curl -X POST http://localhost:8000/api/files/read \
  -H "Content-Type: application/json" \
  -d '{"path": "/home/user/project/main.py", "read_range": [1, 10]}'

# 写入文件
curl -X POST http://localhost:8000/api/files/write \
  -H "Content-Type: application/json" \
  -d '{"path": "/home/user/project/test.txt", "content": "Hello, World!"}'

# 列出会话
curl -X GET http://localhost:8000/api/sessions

# 搜索文件内容
curl -X POST http://localhost:8000/api/files/grep \
  -H "Content-Type: application/json" \
  -d '{"pattern": "def main", "path": "/home/user/project", "glob": "*.py"}'
```

---

## 附录

### OpenAPI 文档

启动服务后，可以通过以下地址访问自动生成的 OpenAPI 文档：

- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc

### 相关文档

- [项目 README](../../README.md)
- [MCP 安全治理](./MCP_SECURITY_GOVERNANCE.md)
- [架构文档](./architecture/)

### 更新日志

| 版本 | 日期 | 更新内容 |
|------|------|----------|
| 0.1.0 | 2024-01-15 | 初始版本，包含文件操作、会话管理、记忆管理、AG-UI Agent、终端 WebSocket API |
