# MCP安全治理 - 快速参考

## 一行启用

安全治理默认启用,无需额外配置!

```python
from mini_opencode.tools.mcp import get_mcp_manager

manager = get_mcp_manager()  # 自动启用安全治理
```

## 权限级别速查

| 权限 | 风险 | 自动执行? | 示例 |
|------|------|-----------|------|
| `READ` | LOW | ✅ | read_file, grep |
| `WRITE` | MEDIUM | ✅ | write_file, edit_file |
| `EXECUTE` | HIGH | ❌ 需审批 | bash, run_command |
| `ADMIN` | CRITICAL | ❌ 默认阻断 | install_package |

## 常见操作

### 1. 安全执行工具

```python
allowed, result, reason = await manager.safe_execute_tool(
    tool_name="bash",
    args={"command": "ls -la"},
)

if not allowed:
    print(f"❌ 阻断: {reason}")
```

### 2. 查看统计

```python
stats = manager.get_security_stats(hours=24)
print(f"📊 调用: {stats['total_calls']}, 阻断: {stats['blocked_calls']}")
```

### 3. 查看违规

```python
violations = manager.governor.get_recent_violations(limit=5)
for v in violations:
    print(f"⚠️ {v['tool']}: {v['reason']}")
```

### 4. 自定义策略

```yaml
# config.yaml
tools:
  mcp_security:
    policies:
      - tool_name: "web_search"
        max_calls_per_minute: 30  # 限速
        blocked_args: ["rm -rf"]  # 阻断
```

## 默认阻断模式

🚫 这些操作会被自动阻断:
- `rm -rf /` - 删除根目录
- `rm -rf *` - 删除所有
- `format ` - 格式化
- `sudo ` - 提权
- `dd if=` - 磁盘写入

## 审计日志位置

```
.logs/mcp_audit/
  └─ mcp_audit_2026-04-15.log  # 按日期分文件
```

## 禁用安全治理(不推荐)

```python
from mini_opencode.tools.mcp import MCPToolManager

manager = MCPToolManager(security_enabled=False)  # ⚠️ 仅测试用
```

## 完整文档

详细使用指南: `docs/MCP_SECURITY_GOVERNANCE.md`
