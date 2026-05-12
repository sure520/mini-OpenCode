import subprocess
import sys

result = subprocess.run(
    [sys.executable, "scan_tree.py"],
    capture_output=True,
    text=True,
    cwd=r"D:\python\code\myself\mini-OpenCode",
)
print(result.stdout)
if result.stderr:
    print("STDERR:", result.stderr)
