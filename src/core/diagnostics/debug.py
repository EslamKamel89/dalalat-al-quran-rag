import os
import re
import sys
from datetime import datetime
from pathlib import Path
from pprint import pformat
from textwrap import indent
from typing import TypeVar

from bidi import get_display

from src.core.config.settings import get_settings

T = TypeVar("T")
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_INDENT = " " * len("00:00:00  DEBUG  ")
_ARABIC = r"[\u0600-\u06ff\u0750-\u077f\u0870-\u08ff\ufb50-\ufdff\ufe70-\ufeff]"
_ARABIC_RUN = re.compile(rf"{_ARABIC}+(?:[ \t]+{_ARABIC}+)*")


def pr(value: T, title: str = "debug") -> T:
    """Write a developer diagnostic and return the original value."""
    settings = get_settings()
    if not settings.pr_debug:
        return value

    caller = sys._getframe(1)
    filename = Path(caller.f_code.co_filename)
    try:
        path = filename.absolute()
        if path.is_relative_to(_PROJECT_ROOT):
            path = path.relative_to(_PROJECT_ROOT)
        stamp = datetime.now().strftime("%H:%M:%S")
        location = f"{path}:{caller.f_lineno}"
        rendered = value if isinstance(value, str) else pformat(value, width=70)
        if sys.stderr.isatty() and settings.pr_bidi:
            # VS Code shapes each word already. "مفهوم الصبر" needs only word reordering.
            def visual_order(match: re.Match[str]) -> str:
                words = match.group().split()
                if len(words) < 2:
                    return match.group()
                # Apply bidi to the phrase, then restore logical order within each word.
                visual = get_display(match.group(), base_dir="R")
                return re.sub(r"\S+", lambda word: get_display(word.group(), base_dir="R"), visual)  # type: ignore

            title = _ARABIC_RUN.sub(visual_order, title)
            rendered = _ARABIC_RUN.sub(visual_order, rendered)
        if sys.stderr.isatty() and "NO_COLOR" not in os.environ:
            stamp = f"\033[2m{stamp}\033[0m"
            title = f"\033[36m{title}\033[0m"
            location = f"\033[2m{location}\033[0m"

        sys.stderr.write(
            f"{stamp}  DEBUG  {title}\n{_INDENT}{location}\n"
            f"{indent(rendered, _INDENT, lambda line: True)}\n\n"
        )
    except Exception:
        # A diagnostic must not mask an application error or change its result.
        pass

    return value
