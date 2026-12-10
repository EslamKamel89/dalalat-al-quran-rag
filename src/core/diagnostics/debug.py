import os
import sys
from datetime import datetime
from pathlib import Path
from pprint import pformat
from textwrap import indent
from typing import TypeVar

from src.core.config.settings import get_settings

T = TypeVar("T")
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_INDENT = " " * len("00:00:00  DEBUG  ")


def pr(value: T, title: str = "debug") -> T:
    """Write a developer diagnostic and return the original value."""
    if not get_settings().pr_debug:
        return value

    caller = sys._getframe(1)
    filename = Path(caller.f_code.co_filename)
    try:
        path = filename.absolute()
        if path.is_relative_to(_PROJECT_ROOT):
            path = path.relative_to(_PROJECT_ROOT)
        stamp = datetime.now().strftime("%H:%M:%S")
        location = f"{path}:{caller.f_lineno}"
        if sys.stderr.isatty() and "NO_COLOR" not in os.environ:
            stamp = f"\033[2m{stamp}\033[0m"
            title = f"\033[36m{title}\033[0m"
            location = f"\033[2m{location}\033[0m"

        rendered = value if isinstance(value, str) else pformat(value, width=70)
        sys.stderr.write(
            f"{stamp}  DEBUG  {title}\n{_INDENT}{location}\n"
            f"{indent(rendered, _INDENT, lambda line: True)}\n\n"
        )
    except Exception:
        # A diagnostic must not mask an application error or change its result.
        pass

    return value
