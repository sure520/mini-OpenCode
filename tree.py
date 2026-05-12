#!/usr/bin/env python3
"""递归遍历目录，输出完整的项目文件树，包括文件大小和最后修改时间。"""

import os
from pathlib import Path
from datetime import datetime


def format_size(size_bytes: int) -> str:
    """将字节大小转换为人类可读的格式。"""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    else:
        return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"


def format_time(timestamp: float) -> str:
    """将时间戳格式化为可读的日期时间字符串。"""
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")


def build_tree(
    root: Path,
    prefix: str = "",
    is_last: bool = True,
    show_hidden: bool = False,
    max_depth: int = -1,
    current_depth: int = 0,
) -> list[str]:
    """递归构建目录树结构。

    Args:
        root: 当前目录路径
        prefix: 当前行的前缀字符串
        is_last: 当前项是否为父目录中的最后一项
        show_hidden: 是否显示隐藏文件/目录
        max_depth: 最大递归深度，-1 表示无限制
        current_depth: 当前递归深度

    Returns:
        包含树形结构的字符串列表
    """
    lines = []

    # 获取当前目录下的所有条目，排序（目录在前，文件在后）
    try:
        entries = sorted(
            root.iterdir(),
            key=lambda x: (not x.is_dir(), x.name.lower()),
        )
    except PermissionError:
        lines.append(f"{prefix}{'└── ' if is_last else '├── '}[权限拒绝] {root.name}")
        return lines

    # 过滤隐藏文件
    if not show_hidden:
        entries = [e for e in entries if not e.name.startswith(".")]

    # 过滤掉自身（tree.py）
    entries = [e for e in entries if e.name != "tree.py"]

    # 如果达到最大深度，只显示目录名并标记
    if max_depth != -1 and current_depth >= max_depth:
        if entries:
            lines.append(f"{prefix}{'└── ' if is_last else '├── '}{root.name}/ ...")
        return lines

    for i, entry in enumerate(entries):
        is_last_entry = i == len(entries) - 1
        connector = "└── " if is_last_entry else "├── "

        # 构建文件/目录信息
        try:
            stat = entry.stat()
            size = format_size(stat.st_size)
            mtime = format_time(stat.st_mtime)
        except (PermissionError, OSError):
            size = "?"
            mtime = "?"

        if entry.is_dir():
            # 目录
            lines.append(f"{prefix}{connector}{entry.name}/  [{size}]  [{mtime}]")
            # 递归子目录
            sub_prefix = prefix + ("    " if is_last_entry else "│   ")
            sub_lines = build_tree(
                entry,
                sub_prefix,
                is_last_entry,
                show_hidden,
                max_depth,
                current_depth + 1,
            )
            lines.extend(sub_lines)
        else:
            # 文件
            lines.append(f"{prefix}{connector}{entry.name}  [{size}]  [{mtime}]")

    return lines


def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="递归遍历目录，输出完整的项目文件树"
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="要遍历的目录路径（默认：当前目录）",
    )
    parser.add_argument(
        "-a",
        "--all",
        action="store_true",
        help="显示隐藏文件",
    )
    parser.add_argument(
        "-d",
        "--max-depth",
        type=int,
        default=-1,
        help="最大递归深度（默认：无限制）",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=str,
        default=None,
        help="输出到文件（默认输出到控制台）",
    )

    args = parser.parse_args()

    root = Path(args.path).resolve()
    if not root.exists():
        print(f"错误：路径不存在 - {root}")
        return
    if not root.is_dir():
        print(f"错误：路径不是目录 - {root}")
        return

    # 构建树
    try:
        root_stat = root.stat()
        root_size = format_size(
            sum(
                f.stat().st_size
                for f in root.rglob("*")
                if f.is_file() and f.name != "tree.py"
            )
        )
    except (PermissionError, OSError):
        root_size = "?"

    lines = [f"{root}  [{root_size}]"]
    tree_lines = build_tree(
        root,
        show_hidden=args.all,
        max_depth=args.max_depth,
    )
    lines.extend(tree_lines)

    output = "\n".join(lines)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(output)
        print(f"文件树已输出到: {args.output}")
    else:
        print(output)


if __name__ == "__main__":
    main()
