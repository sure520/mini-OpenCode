"""获取目录中所有文件的详细信息。"""
from pathlib import Path
from datetime import datetime
import os

def format_size(size_bytes):
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    else:
        return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"

def format_time(timestamp):
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")

def get_file_info(path):
    """获取文件或目录的详细信息。"""
    p = Path(path)
    try:
        stat = p.stat()
        size = stat.st_size
        mtime = stat.st_mtime
        return {
            'size': size,
            'size_str': format_size(size),
            'mtime': mtime,
            'mtime_str': format_time(mtime),
            'is_dir': p.is_dir(),
            'name': p.name,
        }
    except (PermissionError, OSError):
        return {
            'size': 0,
            'size_str': '?',
            'mtime': 0,
            'mtime_str': '?',
            'is_dir': p.is_dir(),
            'name': p.name,
        }

def scan_tree(path, prefix="", is_last=True, show_hidden=False):
    """递归扫描目录树。"""
    lines = []
    root = Path(path)
    
    try:
        entries = sorted(root.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
    except PermissionError:
        return lines
    
    if not show_hidden:
        entries = [e for e in entries if not e.name.startswith(".")]
    entries = [e for e in entries if e.name not in ("__pycache__",)]
    
    for i, entry in enumerate(entries):
        is_last_entry = i == len(entries) - 1
        connector = "└── " if is_last_entry else "├── "
        info = get_file_info(entry)
        
        if entry.is_dir():
            lines.append(f"{prefix}{connector}{entry.name}/  [{info['size_str']}]  [{info['mtime_str']}]")
            sub_prefix = prefix + ("    " if is_last_entry else "│   ")
            sub_lines = scan_tree(entry, sub_prefix, is_last_entry, show_hidden)
            lines.extend(sub_lines)
        else:
            lines.append(f"{prefix}{connector}{entry.name}  [{info['size_str']}]  [{info['mtime_str']}]")
    
    return lines

# 扫描主目录
root = Path(r"D:\python\code\myself\mini-OpenCode")
print(f"项目文件树: {root}")
print("=" * 80)

# 计算总大小
total_size = 0
for f in root.rglob("*"):
    if f.is_file():
        try:
            total_size += f.stat().st_size
        except:
            pass

print(f"总大小: {format_size(total_size)}")
print()

# 生成树
tree_lines = scan_tree(root, show_hidden=True)
print("\n".join(tree_lines))
