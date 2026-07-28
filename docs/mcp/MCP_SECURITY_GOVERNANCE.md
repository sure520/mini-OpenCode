# MCP工具安全治理机制

## 概述

MCP(Model Context Protocol)工具安全治理机制为mini-OpenCode提供了完整的工具调用安全控制,包括:

1. **权限分类** - 按风险等级对工具进行分类(READ/WRITE/EXECUTE/ADMIN)
2. **高风险操作阻断** - 自动识别并阻断危险操作(如`rm -rf /`)
3. **速率限制** - 防止工具滥用(每分钟调用次数限制)
4. **调用审计** - 完整记录所有工具调用,支持统计分析
5. **人工审批** - 高风险操作需要人工确认

## 架构设计

```
用户请求
  ↓
MCPToolManager
  ↓
SecurityGovernor (安全治理器)
  ├─ 权限验证
  ├─ 速率限制
  ├─ 参数检查
  └─ 风险评级
  ↓
AuditLogger (审计日志)
  ↓
执行工具 / 阻断操作
```

## 快速开始

### 1. 启用安全治理

安全治理默认启用,在`config.yaml`中配置:

```yaml
tools:
  mcp_security:
    enabled: true  # 启用安全治理
    audit_log_dir: ".logs/mcp_audit"  # 审计日志存储位置
```

### 2. 自定义安全策略

在`config.yaml`中添加工具级别的自定义策略:

```yaml
tools:
  mcp_security:
    policies:
      # 限制web_search工具调用频率
      - tool_name: "web_search"
        permission: "read"
        risk_level: "low"
        requires_approval: false
        max_calls_per_minute: 30  # 每分钟最多30次
      
      # 阻断bash工具的高风险参数
      - tool_name: "bash"
        permission: "execute"
        risk_level: "high"
        requires_approval: true
        blocked_args:
          - "rm -rf /"
          - "rm -rf *"
          - "format "
```

## 权限分类体系

### ToolPermission (工具权限)

| 权限级别 | 说明 | 示例工具 |
|---------|------|---------|
| `READ` | 只读操作,无副作用 | read_file, list_directory, grep |
| `WRITE` | 写入操作,可能修改数据 | write_file, edit_file, delete_file |
| `EXECUTE` | 执行操作,可能运行命令 | bash, run_command, execute_script |
| `ADMIN` | 管理操作,高风险系统级 | install_package, configure_system |

### RiskLevel (风险等级)

| 风险等级 | 说明 | 处理方式 |
|---------|------|---------|
| `LOW` | 低风险 | 自动执行 |
| `MEDIUM` | 中风险 | 记录审计日志 |
| `HIGH` | 高风险 | 需要人工审批 |
| `CRITICAL` | 严重风险 | 默认阻断 |

## 默认安全策略

系统为常见工具预置了默认安全策略:

### 读取类工具 (READ, LOW风险)
- read_file
- list_directory
- search_files
- grep
- get_file_info

### 写入类工具 (WRITE, MEDIUM风险)
- write_file
- edit_file
- create_file
- delete_file

### 执行类工具 (EXECUTE, HIGH风险)
- run_command
- execute_script
- bash
- shell

**自动阻断的高风险模式**:
- `rm -rf /` - 删除根目录
- `rm -rf *` - 删除所有文件
- `format ` - 格式化磁盘
- `dd if=` - 直接磁盘写入
- `mkfs.` - 创建文件系统
- `sudo ` - 提权操作

### 管理类工具 (ADMIN, CRITICAL风险)
- install_package
- configure_system
- manage_users

**默认需要人工审批**

## 使用API

### 编程方式使用

```python
from mini_opencode.tools.mcp import (
    get_mcp_manager,
    SecurityGovernor,
    ToolSecurityPolicy,
    ToolPermission,
    RiskLevel,
)

# 获取MCP管理器
manager = get_mcp_manager()

# 检查是否启用安全治理
if manager.security_enabled:
    print("安全治理已启用")

# 安全执行工具调用
allowed, result, block_reason = await manager.safe_execute_tool(
    tool_name="bash",
    args={"command": "ls -la"},
    user_id="user_123",
    session_id="session_456",
)

if not allowed:
    print(f"工具调用被阻断: {block_reason}")
else:
    # 执行工具...
    pass

# 获取安全统计信息
stats = manager.get_security_stats(hours=24)
print(f"总调用次数: {stats['total_calls']}")
print(f"阻断次数: {stats['blocked_calls']}")
print(f"安全违规: {stats['total_violations']}")

# 导出安全策略
policies = manager.export_security_policies()
```

### 自定义策略

```python
from mini_opencode.tools.mcp import ToolSecurityPolicy, ToolPermission, RiskLevel

# 创建自定义策略
policy = ToolSecurityPolicy(
    tool_name="custom_tool",
    permission=ToolPermission.EXECUTE,
    risk_level=RiskLevel.HIGH,
    requires_approval=True,
    blocked_args=["dangerous_pattern"],
    max_calls_per_minute=10,  # 限速
)

# 注册到治理器
governor = manager.governor
governor.register_tool("custom_tool", policy)
```

## 审计日志

### 日志格式

审计日志以JSON格式存储在`.logs/mcp_audit/`目录下,按日期分文件:

```json
{
  "timestamp": "2026-04-15T10:30:00.123456",
  "tool_name": "bash",
  "args": {
    "command": "ls -la"
  },
  "result": "success",
  "duration_ms": 150,
  "user_id": "default",
  "session_id": "",
  "risk_level": "high",
  "blocked_reason": null
}
```

### 查看统计信息

```python
stats = manager.get_security_stats(hours=24)

# 统计信息包含:
# - total_calls: 总调用次数
# - success_calls: 成功次数
# - failed_calls: 失败次数
# - blocked_calls: 阻断次数
# - avg_duration_ms: 平均耗时
# - calls_by_tool: 按工具分类统计
# - calls_by_risk: 按风险等级统计
# - security_violations: 安全违规列表
```

### 查看最近违规

```python
violations = manager.governor.get_recent_violations(limit=10)
for v in violations:
    print(f"工具: {v['tool']}, 原因: {v['reason']}")
```

## 安全最佳实践

### 1. 最小权限原则

只授予工具必要的最低权限:

```yaml
# 不好的做法 - 给予过高权限
- tool_name: "read_file"
  permission: "execute"  # ❌ 读取工具不需要执行权限

# 好的做法 - 最小权限
- tool_name: "read_file"
  permission: "read"  # ✅ 刚好够用
```

### 2. 阻断高风险操作

为执行类工具配置阻断规则:

```yaml
- tool_name: "bash"
  blocked_args:
    - "rm -rf /"
    - "rm -rf *"
    - "format "
    - "dd if="
    - "sudo "
```

### 3. 启用速率限制

防止工具被滥用:

```yaml
- tool_name: "web_search"
  max_calls_per_minute: 30  # 限制每分钟30次

- tool_name: "web_crawl"
  max_calls_per_minute: 10  # 爬取更消耗资源,限制更严格
```

### 4. 定期审查审计日志

```bash
# 查看今天的审计日志
cat .logs/mcp_audit/mcp_audit_2026-04-15.log | jq '.tool_name' | sort | uniq -c | sort -nr

# 查看被阻断的操作
cat .logs/mcp_audit/*.log | jq 'select(.result == "blocked")' | jq '.tool_name, .blocked_reason'
```

### 5. 配置人工审批流程

对于ADMIN级别工具,启用审批:

```yaml
- tool_name: "install_package"
  permission: "admin"
  risk_level: "critical"
  requires_approval: true  # 需要人工审批
```

## 故障排除

### 问题: 工具调用被意外阻断

**原因**: 参数匹配了阻断规则

**解决方案**:
1. 查看审计日志确认阻断原因
2. 调整`blocked_args`规则
3. 或者为特定场景创建更宽松的策略

```python
# 查看违规记录
violations = manager.governor.get_recent_violations()
for v in violations:
    print(f"工具: {v['tool']}, 原因: {v['reason']}")
```

### 问题: 审计日志文件过大

**解决方案**: 自动清理旧日志

```python
# 清理7天前的日志
cleaned = manager.governor.audit_logger.clear_logs(days_old=7)
print(f"清理了 {cleaned} 个日志文件")
```

### 问题: 性能影响

安全治理会增加约5-10ms的调用延迟,通常可忽略不计。

如果确实需要极致性能,可以临时禁用:

```python
manager = MCPToolManager(security_enabled=False)
```

**警告**: 生产环境不建议禁用安全治理!

## 扩展开发

### 添加新的权限级别

在`security_policy.py`中扩展`ToolPermission`枚举:

```python
class ToolPermission(Enum):
    READ = "read"
    WRITE = "write"
    EXECUTE = "execute"
    ADMIN = "admin"
    CUSTOM = "custom"  # 新增
```

### 自定义风险检测规则

继承`SecurityGovernor`并覆盖`validate_call`方法:

```python
class CustomGovernor(SecurityGovernor):
    def validate_call(self, tool_name, args, **kwargs):
        # 自定义验证逻辑
        if tool_name == "special_tool":
            if args.get("dangerous"):
                return False, "危险操作"
        
        return super().validate_call(tool_name, args, **kwargs)
```

## 总结

MCP工具安全治理机制提供了:

✅ **权限分类** - 四级权限体系(READ/WRITE/EXECUTE/ADMIN)  
✅ **风险评级** - 四级风险等级(LOW/MEDIUM/HIGH/CRITICAL)  
✅ **参数阻断** - 正则表达式匹配高风险参数  
✅ **速率限制** - 防止工具滥用  
✅ **调用审计** - 完整记录+统计分析  
✅ **人工审批** - 高风险操作需要确认  
✅ **灵活配置** - YAML配置+编程式API  

通过这套机制,你的项目达到了Tier 2必备要求中的**MCP工具安全治理**标准! 🎉
