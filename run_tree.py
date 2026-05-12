import subprocess
import sys
import os

os.chdir(r"D:\python\code\myself\mini-OpenCode")
result = subprocess.run(
    [sys.executable, "tree.py", ".", "-a"],
    capture_output=True,
    text=True,
    shell=True,
)
print("STDOUT:")
print(result.stdout)
print("STDERR:")
print(result.stderr)
print("Return code:", result.returncode)
