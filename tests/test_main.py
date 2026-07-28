"""Tests for main entry point argument parsing and validation."""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from mini_opencode.main import _build_parser, main, parse_args


# ── parse_args() tests ────────────────────────────────────────────────


class TestParseArgs:
    """Tests for the parse_args() function — argument parsing only."""

    def test_no_arguments_uses_defaults(self) -> None:
        """With no arguments, directory defaults to None."""
        args = parse_args([])
        assert args.directory is None
        assert args.version is False

    def test_directory_argument(self, tmp_path: Path) -> None:
        """A directory positional argument is parsed to a Path."""
        args = parse_args([str(tmp_path)])
        assert args.directory == tmp_path

    def test_dot_directory(self) -> None:
        """'.' as directory argument is parsed correctly."""
        # argparse type=Path converts '.' just fine
        args = parse_args(["."])
        assert args.directory == Path(".")

    def test_version_long_flag(self) -> None:
        """--version sets version=True."""
        args = parse_args(["--version"])
        assert args.version is True

    def test_version_short_flag(self) -> None:
        """-V sets version=True."""
        args = parse_args(["-V"])
        assert args.version is True

    def test_directory_and_version_combined(self) -> None:
        """--version takes precedence even when directory is given."""
        args = parse_args(["/some/path", "--version"])
        assert args.directory == Path("/some/path")
        assert args.version is True

    def test_extra_arguments_cause_error(self) -> None:
        """More than expected arguments cause argparse to raise SystemExit."""
        with pytest.raises(SystemExit):
            parse_args(["dir1", "dir2"])

    def test_help_causes_system_exit(self) -> None:
        """--help causes SystemExit (argparse default behaviour)."""
        with pytest.raises(SystemExit):
            parse_args(["--help"])

    def test_absolute_path_is_resolved_by_main_not_by_parse_args(
        self, tmp_path: Path,
    ) -> None:
        """parse_args returns the raw Path; main() applies .resolve()."""
        args = parse_args([str(tmp_path)])
        # parse_args just converts via Path(), does NOT resolve
        assert args.directory is not None
        assert not args.directory.is_absolute() or args.directory == tmp_path


# ── ArgumentParser help/error output tests ────────────────────────────


class TestParserOutput:
    """Smoke-tests for the ArgumentParser help and error messaging."""

    def test_help_contains_usage(self, capsys: pytest.CaptureFixture) -> None:
        """--help prints usage text containing 'mini_opencode'."""
        with pytest.raises(SystemExit):
            parse_args(["--help"])
        captured = capsys.readouterr()
        assert "mini_opencode" in captured.out.lower()
        assert "usage" in captured.out.lower()

    def test_help_contains_examples(self, capsys: pytest.CaptureFixture) -> None:
        """--help includes example commands."""
        with pytest.raises(SystemExit):
            parse_args(["--help"])
        captured = capsys.readouterr()
        assert "examples" in captured.out.lower() or ".              " in captured.out

    def test_invalid_argument_shows_usage(
        self, capsys: pytest.CaptureFixture,
    ) -> None:
        """Unrecognized flags print usage to stderr."""
        with pytest.raises(SystemExit):
            parse_args(["--unknown-flag"])
        captured = capsys.readouterr()
        assert "usage" in captured.err.lower() or "unrecognized" in captured.err.lower()


# ── main() integration tests ──────────────────────────────────────────


class TestMain:
    """Tests for the main() function — full validation flow.

    These tests mock ConsoleApp to prevent launching the TUI.
    """

    def test_main_with_nonexistent_path(
        self, capsys: pytest.CaptureFixture,
    ) -> None:
        """main() with a non-existing path exits with code 1."""
        with patch("mini_opencode.main.ConsoleApp") as mock_app, patch(
            "mini_opencode.main.project"
        ):
            with pytest.raises(SystemExit) as exc_info:
                main_argv(["/tmp/nonexistent_xyz123_does_not_exist"])
            assert exc_info.value.code == 1

        mock_app.assert_not_called()
        captured = capsys.readouterr()
        assert "does not exist" in captured.err
        assert "Usage" in captured.err

    def test_main_with_file_not_directory(
        self, tmp_path: Path, capsys: pytest.CaptureFixture,
    ) -> None:
        """main() with a file (not a directory) exits with code 1."""
        file_path = tmp_path / "a_file.txt"
        file_path.write_text("hello")

        with patch("mini_opencode.main.ConsoleApp") as mock_app, patch(
            "mini_opencode.main.project"
        ):
            with pytest.raises(SystemExit) as exc_info:
                main_argv([str(file_path)])
            assert exc_info.value.code == 1

        mock_app.assert_not_called()
        captured = capsys.readouterr()
        assert "not a directory" in captured.err

    def test_main_version_flag(
        self, capsys: pytest.CaptureFixture,
    ) -> None:
        """main() with --version prints version and exits cleanly (code 0)."""
        with patch("mini_opencode.main.ConsoleApp") as mock_app:
            # main() returns normally for --version
            main_argv(["--version"])

        mock_app.assert_not_called()
        captured = capsys.readouterr()
        assert "mini-OpenCode v" in captured.out or "mini-OpenCode" in captured.out

    def test_main_valid_directory_sets_root(
        self, tmp_path: Path,
    ) -> None:
        """main() with a valid directory sets project.root_dir."""
        from mini_opencode import project as proj

        original_root = proj.root_dir

        try:
            with patch("mini_opencode.main.ConsoleApp") as mock_app:
                main_argv([str(tmp_path)])

            mock_app.assert_called_once()
            assert proj.root_dir == tmp_path.resolve()
        finally:
            proj._root_dir = original_root

    def test_main_with_dot_directory(self) -> None:
        """main() with '.' as directory works correctly."""
        from mini_opencode import project as proj

        cwd = Path.cwd()
        original_root = proj.root_dir

        try:
            with patch("mini_opencode.main.ConsoleApp") as mock_app:
                main_argv(["."])

            mock_app.assert_called_once()
            assert proj.root_dir == cwd.resolve()
        finally:
            proj._root_dir = original_root

    def test_main_error_message_mentions_help(
        self, capsys: pytest.CaptureFixture,
    ) -> None:
        """Error output guides user to --help."""
        with patch("mini_opencode.main.ConsoleApp"), patch(
            "mini_opencode.main.project"
        ):
            with pytest.raises(SystemExit):
                main_argv(["/no/such/path"])

        captured = capsys.readouterr()
        assert "--help" in captured.err

    def test_main_exits_with_code_one_on_validation_failure(
        self,
    ) -> None:
        """SystemExit code is 1 for path validation failures."""
        with patch("mini_opencode.main.ConsoleApp"), patch(
            "mini_opencode.main.project"
        ):
            with pytest.raises(SystemExit) as exc_info:
                main_argv(["/no/such/path"])
            assert exc_info.value.code == 1


# ── Helpers ───────────────────────────────────────────────────────────


def main_argv(argv: list[str]) -> None:
    """Call main() with a custom sys.argv list.

    Temporarily replaces sys.argv so that argparse picks up the given
    arguments.  The first element is set to a dummy script name as is
    customary in sys.argv.
    """
    original_argv = sys.argv
    try:
        sys.argv = ["mini_opencode"] + argv
        main()
    finally:
        sys.argv = original_argv


# ── _build_parser sanity tests ────────────────────────────────────────


class TestBuildParser:
    """Sanity-checks on the ArgumentParser object itself."""

    def test_parser_prog_name(self) -> None:
        """The parser uses the module invocation form as prog."""
        parser = _build_parser()
        assert "mini_opencode" in parser.prog

    def test_parser_description_not_empty(self) -> None:
        """Description is set."""
        parser = _build_parser()
        assert parser.description
        assert len(parser.description) > 20
