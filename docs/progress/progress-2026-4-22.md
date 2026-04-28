# 2026年4月22日 项目进度

## 后续待办任务

### 1. 实时文件系统同步 (复杂度: 中等偏高 6-7/10)

**任务描述**：
实现 WebSocket 文件监听，让 File Explorer 能够实时反映文件系统变更，而非手动刷新。

**核心功能**：
- WebSocket 文件监听：后端使用 watchfiles/watchdog 监听文件系统变更，通过 WebSocket 推送给前端
- 防抖优化：AI 连续创建多个文件时，添加防抖避免频繁刷新 (300-500ms)
- 增量更新：只更新变更的文件节点，而非重新加载整个目录

**预计工作量**：6-9 个工作日

**后端改动**：
- [ ] 新建 `src/mini_opencode/server/services/file_watcher.py` - 文件监听服务
- [ ] 新建 `src/mini_opencode/server/api/file_watcher.py` - WebSocket 端点 `/ws/file-watcher`
- [ ] 实现事件过滤 (排除 .git, __pycache__, node_modules 等)
- [ ] 实现防抖逻辑 (异步聚合多个文件变更事件)
- [ ] 修改 `src/mini_opencode/server/main.py` 挂载 WebSocket 路由
- [ ] 文件监听服务生命周期管理 (启动/停止)

**前端改动**：
- [ ] 新建 `frontend/src/lib/fileWatcher.ts` - WebSocket 客户端
- [ ] 重构 `frontend/src/components/layout/FileTree.tsx` - 接入实时推送
- [ ] 实现增量更新逻辑 (处理 created/modified/deleted 事件)
- [ ] 在 EditorContext 中新增文件监听状态管理
- [ ] 提供启用/禁用实时同步的开关
- [ ] 网络断开重连后状态同步

**技术难点**：
- 文件树增量更新的边界情况处理 (嵌套结构影响父节点状态)
- 防抖聚合逻辑 (连续创建多个文件时智能聚合为批量更新)
- 跨平台兼容性 (watchfiles 在 Windows/Linux/macOS 行为差异)
- 竞态条件处理 (WebSocket 推送与用户手动操作冲突)

**建议实施阶段**：
- **Phase 1** (2-3天)：基础 WebSocket 推送 + 全量刷新
- **Phase 2** (3-4天)：增量更新 + 防抖优化
- **测试联调** (1-2天)

**风险评估**：
- 低风险：WebSocket 基础设施 (已有终端实现可参考)
- 中风险：防抖逻辑和事件聚合
- 高风险：文件树增量更新的边界情况处理

**依赖**：
- watchfiles 已在项目依赖中 (uv.lock 中已存在)
- 参考现有终端 WebSocket 实现：`src/mini_opencode/server/api/terminal.py`
- 参考前端 WebSocket 客户端：`frontend/src/lib/ws.ts`

---

## 今日工作总结

*(待补充)*
