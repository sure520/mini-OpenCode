"""Test fixtures for mini-OpenCode tests."""

# Pre-import pydantic.root_model so it is present in sys.modules before litellm's
# lazily-imported ``types.interactions.generated`` builds ``RootModel[...]``.
# Under coverage instrumentation the import ordering otherwise triggers
# ``KeyError: 'pydantic.root_model'`` (a litellm+pydantic+coverage interaction,
# not a project defect). This makes ``pytest --cov`` runnable across the repo.
import pydantic.root_model  # noqa: F401

import tempfile
from pathlib import Path
from typing import Generator

import pytest


@pytest.fixture
def temp_dir() -> Generator[Path, None, None]:
    """Create a temporary directory within the project directory for file operations testing."""
    from mini_opencode import project

    # Create temp dir inside project root to pass path validation
    project_temp = Path(project.root_dir) / 'test_temp'
    project_temp.mkdir(exist_ok=True)

    # Create a subdirectory for this test
    with tempfile.TemporaryDirectory(dir=project_temp) as tmp:
        yield Path(tmp)


@pytest.fixture
def test_file(temp_dir: Path) -> Path:
    """Create a test file with sample content."""
    file_path = temp_dir / 'test_file.txt'
    file_path.write_text("Line 1\nLine 2\nLine 3\nLine 4\nLine 5\n", encoding='utf-8')
    return file_path


@pytest.fixture
def test_python_file(temp_dir: Path) -> Path:
    """Create a test Python file."""
    file_path = temp_dir / 'test_module.py'
    file_path.write_text(
        "def hello():\n    print('Hello, World!')\n\ndef goodbye():\n    print('Goodbye!')\n",
        encoding='utf-8',
    )
    return file_path


@pytest.fixture(scope='session')
def dev_server():
    """常驻 langgraph dev server（☁️ 云端），供 RemoteGraph/端到端测试共享。

    会话级启动一次，结束时停止；langgraph CLI 不可用或启动失败时跳过。
    """
    import os
    import shutil

    from mini_opencode.server.langgraph_server import LangGraphServer

    if shutil.which('langgraph') is None:
        pytest.skip('langgraph CLI not installed')
    if not Path('langgraph.json').exists():
        pytest.skip('langgraph.json not found in working directory')

    os.environ.setdefault('LANGCHAIN_TRACING_V2', 'false')
    os.environ['LANGSMITH_TRACING'] = 'false'
    server = LangGraphServer(
        host='127.0.0.1',
        port=2029,
        log_path='.logs/langgraph_dev_test.log',
    )
    try:
        server.start(wait=True, timeout=120)
    except RuntimeError as exc:
        pytest.skip(f'langgraph dev server failed to start: {exc}')
    yield server
    server.stop()

