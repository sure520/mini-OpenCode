import sys
import os

os.chdir(r"D:\python\code\myself\mini-OpenCode")
sys.path.insert(0, r"D:\python\code\myself\mini-OpenCode")

# 直接执行 scan_tree.py
exec(open(r"D:\python\code\myself\mini-OpenCode\scan_tree.py", encoding="utf-8").read())
