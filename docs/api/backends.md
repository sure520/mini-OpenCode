---
creat_time:2026/7/30
update_time:2026/7/30
---
# API：Backend 协议层

源码：`src/mini_opencode/backends/`

## 协议

### `BackendProtocol`（`protocol.py`）
文件操作统一抽象（不含命令执行）。`@runtime_checkable`。

| 方法 | 说明 |
|------|------|
| `read_file(path) -> bytes` | 读取文件 |
| `write_file(path, content) -> None` | 写入文件（创建父目录） |
| `list_dir(path) -> list[DirEntry]` | 列目录 |
| `upload_files(files) -> None` | 批量写入 |
| `exists(path) -> bool` | 存在性检查 |
| `is_dir(path) -> bool` | 是否目录 |

### `SandboxBackendProtocol(BackendProtocol)`
继承文件操作并追加：`id` 属性、`execute(cmd, *, timeout)`（同步）、
`aexecute(cmd, *, timeout)`（异步）。命令执行仅属沙箱层。

### 数据类型
- `DirEntry(name, is_dir, size=0)`
- `CommandResult(stdout, stderr, exit_code)`

## 实现

### `LocalBackend`（`local.py`）
本地文件系统的 `BackendProtocol` 实现。同步内核（`*_sync`）+ 异步协议门面。
路径安全经 `validate_local_path(path, root_dir)`（绝对路径/遍历符/项目根边界）。

### `SandboxBackend`（`sandbox.py`）
Docker 沙箱的 `SandboxBackendProtocol` 实现，文件操作经容器内 shell（base64 编解码）。

## 多沙箱提供商注册表（`sandbox.py`）
- `register_sandbox_provider(name, factory)` — 注册提供商工厂
- `available_sandbox_providers() -> list[str]` — 已注册提供商
- `create_sandbox_backend(provider, executor, sandbox_id)` — 按名构造（未知报错）
- 内置：`docker`；扩展点：Modal / Daytona

## 进程级默认后端
- `get_default_backend() -> LocalBackend`（根为 `project.root_dir`）
- `set_default_backend(backend)` — 测试覆盖
