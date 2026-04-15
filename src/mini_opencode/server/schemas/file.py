"""Pydantic schemas for file operation API endpoints."""

from typing import Any

from pydantic import BaseModel, Field


class FileReadRequest(BaseModel):
    """Request schema for reading a file.

    Attributes:
        path: Absolute path to the file.
        read_range: Optional [start, end] line range (1-indexed, -1 for EOF).
    """

    path: str = Field(..., description="Absolute path to the file")
    read_range: list[int] | None = Field(
        default=None,
        description="Line range [start, end], 1-indexed, -1 for EOF",
    )


class FileReadResponse(BaseModel):
    """Response schema for reading a file.

    Attributes:
        path: The file path that was read.
        content: The file content with line numbers.
        total_lines: Total number of lines in the file.
    """

    path: str
    content: str
    total_lines: int = 0


class FileWriteRequest(BaseModel):
    """Request schema for writing a file.

    Attributes:
        path: Absolute path to the file.
        content: The content to write.
    """

    path: str = Field(..., description="Absolute path to the file")
    content: str = Field(default="", description="Content to write")


class FileWriteResponse(BaseModel):
    """Response schema for writing a file.

    Attributes:
        path: The file path that was written.
        success: Whether the write was successful.
        message: Status message.
    """

    path: str
    success: bool
    message: str


class FileEditRequest(BaseModel):
    """Request schema for editing a file.

    Attributes:
        path: Absolute path to the file.
        old_str: The string to find and replace.
        new_str: The replacement string.
    """

    path: str = Field(..., description="Absolute path to the file")
    old_str: str = Field(..., description="String to find (must be unique)")
    new_str: str = Field(default="", description="Replacement string")


class FileEditResponse(BaseModel):
    """Response schema for editing a file.

    Attributes:
        path: The file path that was edited.
        success: Whether the edit was successful.
        replacements: Number of replacements made.
        message: Status message.
    """

    path: str
    success: bool
    replacements: int = 0
    message: str


class FileTreeRequest(BaseModel):
    """Request schema for directory tree.

    Attributes:
        path: Directory path.
        max_depth: Maximum traversal depth (max 3).
    """

    path: str | None = Field(default=None, description="Directory path")
    max_depth: int = Field(default=3, le=3, description="Max depth (max 3)")


class FileTreeResponse(BaseModel):
    """Response schema for directory tree.

    Attributes:
        path: The root path.
        tree: The tree structure as text.
        dir_count: Number of directories.
        file_count: Number of files.
    """

    path: str
    tree: str
    dir_count: int = 0
    file_count: int = 0


class FileLsRequest(BaseModel):
    """Request schema for listing directory contents.

    Attributes:
        path: Absolute directory path.
        match: Glob patterns to match.
        ignore: Glob patterns to ignore.
    """

    path: str = Field(..., description="Absolute directory path")
    match: list[str] | None = Field(default=None, description="Glob patterns to match")
    ignore: list[str] | None = Field(default=None, description="Glob patterns to ignore")


class FileLsResponse(BaseModel):
    """Response schema for listing directory contents.

    Attributes:
        path: The directory path.
        items: List of file/directory names.
    """

    path: str
    items: list[str]


class FileGrepRequest(BaseModel):
    """Request schema for searching file contents.

    Attributes:
        pattern: Regex pattern to search for.
        path: Directory or file path to search in.
        glob: Glob pattern to filter files.
        output_mode: Output mode (content/files_with_matches/count).
        i: Case insensitive search.
        type: File type to search.
        head_limit: Maximum output lines.
    """

    pattern: str = Field(..., description="Regex pattern")
    path: str | None = Field(default=None, description="Search path")
    glob: str | None = Field(default=None, description="File glob filter")
    output_mode: str = Field(
        default="files_with_matches",
        description="Output mode: content/files_with_matches/count",
    )
    i: bool = Field(default=False, description="Case insensitive")
    type: str | None = Field(default=None, description="File type filter")
    head_limit: int = Field(default=100, description="Max output lines")


class FileGrepResponse(BaseModel):
    """Response schema for file content search.

    Attributes:
        pattern: The search pattern used.
        path: The search path.
        results: Search results as text.
    """

    pattern: str
    path: str
    results: str
