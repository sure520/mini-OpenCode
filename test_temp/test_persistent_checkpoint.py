"""Quick test: InMemorySaver + PersistentDict for disk-persistent checkpoints."""
import os
import tempfile
from collections import defaultdict
from langgraph.checkpoint.memory import PersistentDict

# Test PersistentDict standalone
d = tempfile.mkdtemp()
path = os.path.join(d, "test.pkl")

class FileDict(PersistentDict):
    pass

print("=== Test 1: PersistentDict ===")
fd = FileDict(filename=path)
fd["key"] = "hello"
fd.sync()
print("Saved:", path)
print("Content:", dict(fd))

# Reload
fd2 = FileDict(filename=path)
fd2.load()
print("Reloaded:", dict(fd2))
print("OK!")
os.remove(path)
os.rmdir(d)
