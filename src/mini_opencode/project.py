"""Project root directory management."""

import os
from pathlib import Path
from dotenv import load_dotenv

_ = load_dotenv()


class Project:
    """Represents a target project directory."""

    def __init__(self, path: str | Path | None = None):
        if path is None:
            path = os.getenv('PROJECT_ROOT', Path.cwd())
        self._root_dir: Path = self._validate(path)

    @staticmethod
    def _validate(path: str | Path) -> Path:
        path_obj = Path(path).resolve()
        if not path_obj.exists():
            raise FileNotFoundError(f"Project root directory {path_obj} does not exist")
        if not path_obj.is_dir():
            raise NotADirectoryError(f"Project root directory {path_obj} is not a directory")
        return path_obj

    @property
    def root_dir(self) -> Path:
        return self._root_dir

    @root_dir.setter
    def root_dir(self, path: Path) -> None:
        self._root_dir = self._validate(path)

    def set_root_dir(self, path: str | Path) -> None:
        self.root_dir = Path(path)


_project_instance: Project | None = None


def get_project() -> Project:
    """Get the global project singleton."""
    global _project_instance
    if _project_instance is None:
        _project_instance = Project()
    return _project_instance


project = get_project()
