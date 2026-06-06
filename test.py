from typing import Optional
from collections import deque

class TreeNode:
    def __init__(self, val, left=None, right=None) -> None:
        self.val = val
        self.left = left
        self.right = right

def list_to_tree(arr: Optional[list] = None) -> Optione[TreeNode]:
    if not arr:
        return None
    root = TreeNode(arr[0])
    q = deque([root])
    idx = 1
    while q and idx < len(arr):
        cur = q.popleft()
        if arr[idx]:
            cur.left = TreeNode(arr[idx])
            q.append(cur.left)
        idx += 1
        if idx < len(arr) and arr[idx]:
            cur.right = TreeNode(arr[idx])
            q.append(cur.right)
        idx += 1
    return root
