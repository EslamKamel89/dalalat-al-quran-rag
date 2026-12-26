import io
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr


class DebugTests(unittest.TestCase):
    def test_disabled_by_default(self) -> None:
        value = object()
        stderr = io.StringIO()
        stdout = io.StringIO()
        with (
            patch.dict(os.environ, clear=True),
            patch(
                "src.core.diagnostics.debug.get_settings",
                return_value=Settings(_env_file=None),
            ),
            patch("src.core.diagnostics.debug.pformat") as formatter,
            redirect_stderr(stderr),
            redirect_stdout(stdout),
        ):
            self.assertIs(pr(value), value)

        formatter.assert_not_called()
        self.assertEqual(stderr.getvalue(), "")
        self.assertEqual(stdout.getvalue(), "")

    def test_reports_exact_callsite_and_aligns_multiline_value(self) -> None:
        value = "first line\nsecond line"
        stderr = io.StringIO()
        stdout = io.StringIO()
        with (
            patch.dict(os.environ, {"APP_PR_DEBUG": "true"}, clear=True),
            patch(
                "src.core.diagnostics.debug.get_settings",
                return_value=Settings(_env_file=None),
            ),
            redirect_stderr(stderr),
            redirect_stdout(stdout),
        ):
            line = sys._getframe().f_lineno + 1
            result = pr(value, "Runtime.test.success")

        header, location, first, second, *_ = stderr.getvalue().splitlines()
        self.assertIs(result, value)
        self.assertIn("Runtime.test.success", header)
        self.assertEqual(
            location.strip(), f"src/core/tests/diagnostics/test_debug.py:{line}"
        )
        self.assertEqual(first, " " * 17 + "first line")
        self.assertEqual(second, " " * 17 + "second line")
        self.assertNotIn("\x1b[", stderr.getvalue())
        self.assertEqual(stdout.getvalue(), "")

    def test_terminal_color_respects_no_color(self) -> None:
        for environment, colored in (({}, True), ({"NO_COLOR": ""}, False)):
            with self.subTest(colored=colored):
                stderr = io.StringIO()
                with (
                    patch.dict(os.environ, environment, clear=True),
                    patch(
                        "src.core.diagnostics.debug.get_settings",
                        return_value=Settings(_env_file=None, pr_debug=True),
                    ),
                    patch.object(stderr, "isatty", return_value=True),
                    redirect_stderr(stderr),
                ):
                    pr({"status": "success"}, "Runtime.test.success")

                self.assertEqual("\x1b[" in stderr.getvalue(), colored)
                self.assertIn("{'status': 'success'}", stderr.getvalue())
