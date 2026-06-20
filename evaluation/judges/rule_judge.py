"""Rule-based judge — deterministic hard checks for code evaluation.

Supported check types:
- file_exists: 检查指定路径文件是否存在
- syntax_valid: 验证 Python/JSON 语法正确性
- test_pass: 在沙箱中运行测试命令
- contains: 输出中是否包含指定字符串
- not_contains: 输出中是否不含指定字符串
- import_valid: 验证 import 语句可解析
"""

from __future__ import annotations

import ast
import asyncio
import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import structlog

from evaluation.models import RuleCheck
from evaluation.judges.base_judge import RuleCheckResult

logger = structlog.get_logger(__name__)


class RuleJudge:
    """确定性规则硬校验评判器。

    对 Agent 输出执行确定性的规则校验，每个规则返回
    RuleCheckResult(passed, detail)。
    """

    def __init__(
        self,
        project_dir: Path | None = None,
        sandbox_manager: Any | None = None,
    ) -> None:
        """初始化规则评判器。

        Args:
            project_dir: Agent 工作目录（用于 file_exists 等路径校验）
            sandbox_manager: 可选的沙箱管理器（用于 test_pass 类型）
        """
        self._project_dir = project_dir or Path.cwd()
        self._sandbox = sandbox_manager

        # 注册 check_type → handler 映射
        self._handlers: dict[
            str, Callable[[RuleCheck, str], Awaitable[RuleCheckResult]]
        ] = {
            "file_exists": self._check_file_exists,
            "syntax_valid": self._check_syntax_valid,
            "test_pass": self._check_test_pass,
            "contains": self._check_contains,
            "not_contains": self._check_not_contains,
            "import_valid": self._check_import_valid,
        }

    async def check(self, rule: RuleCheck, agent_output: str) -> RuleCheckResult:
        """执行单个规则校验。

        Args:
            rule: 规则定义
            agent_output: Agent 生成的文本输出

        Returns:
            RuleCheckResult 包含 passed 和 detail
        """
        handler = self._handlers.get(rule.check_type)
        if handler is None:
            return RuleCheckResult(
                name=rule.name,
                passed=False,
                detail=f"Unknown check_type: {rule.check_type}",
            )
        try:
            return await handler(rule, agent_output)
        except Exception as e:
            logger.warning(
                "rule_judge.check_error",
                rule=rule.name,
                check_type=rule.check_type,
                error=str(e),
            )
            return RuleCheckResult(name=rule.name, passed=False, detail=str(e))

    async def check_all(
        self, rules: list[RuleCheck], agent_output: str
    ) -> list[RuleCheckResult]:
        """顺序执行全部规则校验。

        Args:
            rules: 规则列表
            agent_output: Agent 输出文本

        Returns:
            与 rules 等长的 RuleCheckResult 列表
        """
        return [await self.check(r, agent_output) for r in rules]

    # ==================== Check Handlers ====================

    async def _check_file_exists(
        self, rule: RuleCheck, agent_output: str
    ) -> RuleCheckResult:
        """检查指定路径文件是否存在。"""
        path = rule.params.get("path", "")
        if not path:
            return RuleCheckResult(
                name=rule.name, passed=False, detail="Missing 'path' param"
            )

        full_path = self._project_dir / path
        exists = full_path.exists()
        return RuleCheckResult(
            name=rule.name,
            passed=exists,
            detail=f"File '{path}' {'exists' if exists else 'does not exist'}",
        )

    async def _check_syntax_valid(
        self, rule: RuleCheck, agent_output: str
    ) -> RuleCheckResult:
        """验证 Python 或 JSON 语法正确性。

        params:
            path: 要检查的文件路径（相对 project_dir）
            language: 语言类型，默认 "python"
        """
        language = rule.params.get("language", "python")
        path = rule.params.get("path", "")

        # 读取文件内容
        if path:
            full_path = self._project_dir / path
            if not full_path.exists():
                return RuleCheckResult(
                    name=rule.name, passed=False,
                    detail=f"File '{path}' does not exist for syntax check",
                )
            content = full_path.read_text(encoding="utf-8")
        else:
            content = agent_output

        if language == "python":
            try:
                ast.parse(content)
                return RuleCheckResult(
                    name=rule.name, passed=True,
                    detail="Python syntax is valid",
                )
            except SyntaxError as e:
                return RuleCheckResult(
                    name=rule.name, passed=False,
                    detail=f"Python syntax error: {e.msg} (line {e.lineno})",
                )

        elif language == "json":
            try:
                json.loads(content)
                return RuleCheckResult(
                    name=rule.name, passed=True,
                    detail="JSON syntax is valid",
                )
            except json.JSONDecodeError as e:
                return RuleCheckResult(
                    name=rule.name, passed=False,
                    detail=f"JSON syntax error: {e.msg} (line {e.lineno})",
                )

        return RuleCheckResult(
            name=rule.name, passed=False,
            detail=f"Unsupported language for syntax check: {language}",
        )

    async def _check_test_pass(
        self, rule: RuleCheck, agent_output: str
    ) -> RuleCheckResult:
        """运行测试命令。

        优先在沙箱中执行；若无沙箱则降级为本地 subprocess 执行。

        params:
            command: 要执行的测试命令（如 "python test_foo.py"）
            timeout: 超时秒数（默认 60）
        """
        command = rule.params.get("command", "")
        if not command:
            return RuleCheckResult(
                name=rule.name, passed=False, detail="Missing 'command' param"
            )

        timeout = rule.params.get("timeout", 60)

        if self._sandbox is not None:
            return await self._run_test_in_sandbox(rule.name, command, timeout)

        # 无沙箱时降级为本地执行
        return await self._run_test_locally(rule.name, command, timeout)

    async def _run_test_in_sandbox(
        self, rule_name: str, command: str, timeout: int
    ) -> RuleCheckResult:
        """在沙箱中运行测试命令。"""
        try:
            result = await self._sandbox.execute(command, timeout=timeout)
            stdout = result.get("stdout", "")
            stderr = result.get("stderr", "")
            exit_code = result.get("exit_code", -1)

            if exit_code == 0:
                return RuleCheckResult(
                    name=rule_name, passed=True,
                    detail=f"Test passed (exit_code=0). stdout: {stdout[:500]}",
                )
            return RuleCheckResult(
                name=rule_name, passed=False,
                detail=(
                    f"Test failed (exit_code={exit_code}). "
                    f"stderr: {stderr[:500]}"
                ),
            )
        except Exception as e:
            return RuleCheckResult(
                name=rule_name, passed=False,
                detail=f"Test execution error: {e}",
            )

    async def _run_test_locally(
        self, rule_name: str, command: str, timeout: int
    ) -> RuleCheckResult:
        """在本地通过 subprocess 运行测试命令（沙箱降级路径）。

        在 project_dir 下执行命令，捕获 stdout/stderr 和退出码。
        """
        try:
            proc = await asyncio.create_subprocess_shell(
                command,
                cwd=str(self._project_dir),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout_bytes, stderr_bytes = await asyncio.wait_for(
                    proc.communicate(), timeout=timeout
                )
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                return RuleCheckResult(
                    name=rule_name, passed=False,
                    detail=f"Test timed out after {timeout}s",
                )

            exit_code = proc.returncode or 0
            stdout = stdout_bytes.decode("utf-8", errors="replace")
            stderr = stderr_bytes.decode("utf-8", errors="replace")

            if exit_code == 0:
                return RuleCheckResult(
                    name=rule_name, passed=True,
                    detail=f"Test passed (exit_code=0). stdout: {stdout[:500]}",
                )
            return RuleCheckResult(
                name=rule_name, passed=False,
                detail=(
                    f"Test failed (exit_code={exit_code}). "
                    f"stderr: {stderr[:500]}"
                ),
            )
        except Exception as e:
            return RuleCheckResult(
                name=rule_name, passed=False,
                detail=f"Local test execution error: {e}",
            )

    async def _check_contains(
        self, rule: RuleCheck, agent_output: str
    ) -> RuleCheckResult:
        """检查输出中是否包含指定字符串。

        params:
            pattern: 要匹配的字符串
            case_sensitive: 是否大小写敏感，默认 False
        """
        pattern = rule.params.get("pattern", "")
        if not pattern:
            return RuleCheckResult(
                name=rule.name, passed=False, detail="Missing 'pattern' param"
            )

        case_sensitive = rule.params.get("case_sensitive", False)
        text = agent_output if case_sensitive else agent_output.lower()
        target = pattern if case_sensitive else pattern.lower()

        found = target in text
        return RuleCheckResult(
            name=rule.name,
            passed=found,
            detail=f"Pattern '{pattern}' {'found' if found else 'not found'} in output",
        )

    async def _check_not_contains(
        self, rule: RuleCheck, agent_output: str
    ) -> RuleCheckResult:
        """检查输出中是否不含指定字符串。

        params:
            pattern: 不应出现的字符串
            case_sensitive: 是否大小写敏感
        """
        pattern = rule.params.get("pattern", "")
        if not pattern:
            return RuleCheckResult(
                name=rule.name, passed=False, detail="Missing 'pattern' param"
            )

        case_sensitive = rule.params.get("case_sensitive", False)
        text = agent_output if case_sensitive else agent_output.lower()
        target = pattern if case_sensitive else pattern.lower()

        absent = target not in text
        return RuleCheckResult(
            name=rule.name,
            passed=absent,
            detail=(
                f"Pattern '{pattern}' is {'absent' if absent else 'present'} in output"
            ),
        )

    async def _check_import_valid(
        self, rule: RuleCheck, agent_output: str
    ) -> RuleCheckResult:
        """验证 import 语句可被 AST 解析。

        params:
            path: 要检查的文件路径
            modules: 期望出现的模块名列表（可选）
        """
        path = rule.params.get("path", "")

        if path:
            full_path = self._project_dir / path
            if not full_path.exists():
                return RuleCheckResult(
                    name=rule.name, passed=False,
                    detail=f"File '{path}' does not exist for import check",
                )
            content = full_path.read_text(encoding="utf-8")
        else:
            content = agent_output

        # 提取 import 语句并尝试解析
        try:
            tree = ast.parse(content)
        except SyntaxError as e:
            return RuleCheckResult(
                name=rule.name, passed=False,
                detail=f"Cannot parse file for import check: {e.msg}",
            )

        imported_modules: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported_modules.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imported_modules.add(node.module.split(".")[0])

        expected = rule.params.get("modules", [])
        if expected:
            missing = [m for m in expected if m not in imported_modules]
            if missing:
                return RuleCheckResult(
                    name=rule.name, passed=False,
                    detail=f"Missing expected imports: {missing}",
                )

        return RuleCheckResult(
            name=rule.name, passed=True,
            detail=f"Import check passed. Found modules: {sorted(imported_modules)}",
        )
