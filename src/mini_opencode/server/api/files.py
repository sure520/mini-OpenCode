"""File operation API endpoints.

Exposes file read/write/edit/tree/ls/grep operations as REST API,
reusing the existing TextEditor and tool logic from mini_opencode.
"""

import subprocess
from pathlib import Path

import structlog
from fastapi import APIRouter, HTTPException

from mini_opencode import project
from mini_opencode.server.schemas.file import (
    FileEditRequest,
    FileEditResponse,
    FileGrepRequest,
    FileGrepResponse,
    FileLsRequest,
    FileLsResponse,
    FileReadRequest,
    FileReadResponse,
    FileTreeRequest,
    FileTreeResponse,
    FileWriteRequest,
    FileWriteResponse,
)
from mini_opencode.tools.file.text_editor import TextEditor
from mini_opencode.tools.fs.grep import DEFAULT_IGNORE_PATTERNS as GREP_IGNORE
from mini_opencode.tools.fs.ignore import DEFAULT_IGNORE_PATTERNS
from mini_opencode.tools.fs.ls import ls_tool
from mini_opencode.tools.fs.tree import generate_tree, should_ignore

router = APIRouter(prefix="/files", tags=["files"])
logger = structlog.get_logger()

_editor = TextEditor()


@router.post("/read", response_model=FileReadResponse)
async def read_file(request: FileReadRequest):
    """Read a file's content.

    Args:
        request: File read parameters.

    Returns:
        File content with line numbers.
    """
    path = Path(request.path)
    try:
        _editor.validate_path(path)
        content = _editor.read(path, request.read_range)

        # Count total lines
        raw_content = _editor.read_file(path)
        total_lines = len(raw_content.splitlines())

        return FileReadResponse(
            path=str(path),
            content=content,
            total_lines=total_lines,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/write", response_model=FileWriteResponse)
async def write_file(request: FileWriteRequest):
    """Write content to a file.

    Args:
        request: File write parameters.

    Returns:
        Write operation result.
    """
    path = Path(request.path)
    try:
        _editor.validate_path(path)
        if path.is_dir():
            return FileWriteResponse(
                path=str(path),
                success=False,
                message=f"Path {path} is a directory",
            )
        _editor.write_file(path, request.content)
        return FileWriteResponse(
            path=str(path),
            success=True,
            message=f"File written successfully at {path}",
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/edit", response_model=FileEditResponse)
async def edit_file(request: FileEditRequest):
    """Edit a file by replacing a unique string.

    Args:
        request: File edit parameters.

    Returns:
        Edit operation result.
    """
    path = Path(request.path)
    try:
        _editor.validate_path(path)
        replacements = _editor.edit(path, request.old_str, request.new_str)
        return FileEditResponse(
            path=str(path),
            success=True,
            replacements=replacements,
            message=f"Successfully replaced {replacements} occurrence(s)",
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/tree", response_model=FileTreeResponse)
async def get_tree(path: str | None = None, max_depth: int = 3):
    """Get directory tree structure.

    Args:
        path: Directory path (defaults to project root).
        max_depth: Maximum traversal depth (max 3).

    Returns:
        Tree structure with directory and file counts.
    """
    search_path = Path(path).expanduser() if path else Path(project.root_dir)

    if not search_path.exists():
        raise HTTPException(status_code=404, detail=f"Path '{search_path}' not found")
    if not search_path.is_dir():
        raise HTTPException(status_code=400, detail=f"Path '{search_path}' is not a directory")

    if max_depth > 3:
        max_depth = 3

    resolved = search_path.resolve()
    header = f"{resolved}/"
    tree_lines, dir_count, file_count = generate_tree(
        resolved,
        root_dir=resolved,
        max_depth=max_depth,
        ignore_patterns=DEFAULT_IGNORE_PATTERNS,
    )
    tree_text = header + "\n" + "\n".join(tree_lines)

    return FileTreeResponse(
        path=str(resolved),
        tree=tree_text,
        dir_count=dir_count,
        file_count=file_count,
    )


@router.get("/ls", response_model=FileLsResponse)
async def list_directory(path: str, match: str | None = None, ignore: str | None = None):
    """List directory contents.

    Args:
        path: Absolute directory path.
        match: Optional glob pattern to match.
        ignore: Optional glob pattern to ignore.

    Returns:
        List of file and directory names.
    """
    _path = Path(path)
    if not _path.is_absolute():
        raise HTTPException(status_code=400, detail="Path must be absolute")
    if not _path.exists():
        raise HTTPException(status_code=404, detail=f"Path '{path}' not found")
    if not _path.is_dir():
        raise HTTPException(status_code=400, detail=f"Path '{path}' is not a directory")

    try:
        items = sorted(_path.iterdir(), key=lambda x: (x.is_file(), x.name.lower()))
    except PermissionError:
        raise HTTPException(status_code=403, detail=f"Permission denied for '{path}'")

    # Filter by match
    import fnmatch

    match_patterns = [match] if match else None
    if match_patterns:
        items = [i for i in items if any(fnmatch.fnmatch(i.name, p) for p in match_patterns)]

    # Filter by ignore
    all_ignore = DEFAULT_IGNORE_PATTERNS[:]
    if ignore:
        all_ignore.append(ignore)

    result = []
    for item in items:
        if not should_ignore(item, _path, all_ignore):
            name = item.name + ("/" if item.is_dir() else "")
            result.append(name)

    return FileLsResponse(path=path, items=result)


@router.post("/grep", response_model=FileGrepResponse)
async def grep_files(request: FileGrepRequest):
    """Search file contents using ripgrep.

    Args:
        request: Grep search parameters.

    Returns:
        Search results.
    """
    cmd = ["rg"]

    # Output mode
    if request.output_mode == "files_with_matches":
        cmd.append("-l")
    elif request.output_mode == "count":
        cmd.append("-c")

    # Case insensitive
    if request.i:
        cmd.append("-i")

    # File type
    if request.type:
        cmd.extend(["--type", request.type])

    # Glob pattern
    if request.glob:
        cmd.extend(["--glob", request.glob])

    # Default ignore patterns
    for pattern in GREP_IGNORE:
        cmd.extend(["--glob", f"!{pattern}"])

    cmd.append(request.pattern)

    search_path = request.path or str(project.root_dir)
    cmd.append(search_path)

    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True,
            encoding="utf-8", errors="replace", check=False
        )
        if result.returncode == 2:
            raise HTTPException(status_code=500, detail=f"ripgrep error: {result.stderr.strip()}")

        output = result.stdout
        if output:
            lines = output.splitlines()
            output = "\n".join(lines[: request.head_limit])

        return FileGrepResponse(
            pattern=request.pattern,
            path=search_path,
            results=output or "No matches found",
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
