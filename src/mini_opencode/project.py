"""Project root directory management.

Provides a centralized way to manage the project root directory across
the entire application. Supports initialization from environment variables
and dynamic updates.
"""

import os
from pathlib import Path
from typing import Union
from dotenv import load_dotenv

# Load environment variables from .env file
# This must happen before reading PROJECT_ROOT env var
load_dotenv()


class Project:
    """
    Represents a target project directory.

    Attributes:
        _root_dir (Path): The root directory of the project.
    """

    _root_dir: Path

    def __init__(self, path: Union[str, Path] | None = None):
        """
        Initialize the Project with a root directory.

        Args:
            path: The path to the project root directory.
                  If None, uses PROJECT_ROOT env var or current working directory.
        """
        if path is None:
            # Try environment variable first, then fall back to current directory
            path = os.getenv('PROJECT_ROOT', Path.cwd())
        self.root_dir = path

    @property
    def root_dir(self) -> Path:
        """Path: The project root directory."""
        return self._root_dir

    @root_dir.setter
    def root_dir(self, path: Union[str, Path]):
        """
        Set the project root directory and validate its existence.

        Args:
            path: The path to set as the project root.

        Raises:
            FileNotFoundError: If the path does not exist.
            NotADirectoryError: If the path is not a directory.
        """
        path_obj = Path(path).resolve()
        if not path_obj.exists():
            raise FileNotFoundError(f"Project root directory {path_obj} does not exist")
        if not path_obj.is_dir():
            raise NotADirectoryError(
                f"Project root directory {path_obj} is not a directory"
            )
        self._root_dir = path_obj

    def set_root_dir(self, path: Union[str, Path]) -> None:
        """
        Set the project root directory with validation.

        This is the preferred method for changing the project root directory
        as it includes proper error handling.

        Args:
            path: The path to set as the project root.

        Raises:
            FileNotFoundError: If the path does not exist.
            NotADirectoryError: If the path is not a directory.
        """
        self.root_dir = path


# Global singleton instance
# Initialized lazily on first access to allow environment variable override
_project_instance: Project | None = None


def get_project() -> Project:
    """
    Get the global project singleton.

    Returns:
        The global Project instance.
    """
    global _project_instance
    if _project_instance is None:
        _project_instance = Project()
    return _project_instance


# For backward compatibility: expose project as a module-level variable
# This will be initialized on first import
project = get_project()
