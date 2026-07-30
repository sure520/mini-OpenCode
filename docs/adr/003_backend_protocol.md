# ADR 003：BackendProtocol 文件抽象

- 日期：2026-07-29
- 状态：已采纳（P0 T0.3）

## 上下文

文件工具（read/write/edit/ls/tree）直接操作本地文件系统，沙箱执行器独立实现，
两者无统一抽象，切换执行环境需改工具实现，阻碍多沙箱与 Client-Server 演进。

## 决策

采用分层协议（对齐 deepagents `protocol.py`）：

- `BackendProtocol`：仅文件操作（read/write/list/exists/is_dir/upload），由
  `LocalBackend` 实现。
- `SandboxBackendProtocol(BackendProtocol)`：继承文件操作并追加 `id` /
  `execute` / `aexecute`，由 `SandboxBackend`（Docker）实现。命令执行仅属沙箱层。
- `LocalBackend` 采用同步内核 + 异步协议门面，既满足协议 async 签名，又让同步
  工具（TextEditor、ls/tree）直接复用同步内核，避免无事件循环线程的桥接。

## 备选方案

- **单一扁平协议含 execute**：被否决——`execute` 不属于本地文件后端，会污染
  统一文件契约。

## 后果

- 6 个文件工具经 `LocalBackend` 操作，路径安全校验统一到 `validate_local_path`。
- P2 多沙箱提供商注册表（`create_sandbox_backend`）与 Client-Server 分离均以此为
  前置（`tests/test_backend_protocol.py`、`test_local_backend.py`）。
