from functools import lru_cache

import tiktoken
from tiktoken import Encoding

from src.core.diagnostics.debug import pr


@lru_cache(maxsize=8)
def get_tokenizer(encoding_name: str) -> Encoding:
    """Load the tokenizer used by the configured embedding model."""
    # Job 42 and job 43 can reuse the same encoding_name without sharing
    # either job's model ID, input limit or provider resources.
    encoding = tiktoken.get_encoding(encoding_name)
    pr(
        {
            "status": "loaded",
            "encoding": encoding.name,
        },
        "Tokenization.get_tokenizer",
    )

    return encoding


def count_tokens(text: str, *, encoding: str) -> int:
    """Count ordinary text tokens without interpreting special tokens."""
    return len(get_tokenizer(encoding).encode_ordinary(text))


def build_embedding_input(
    *,
    input_format_version: str,
    article_title: str,
    section: str | None,
    content: str,
) -> str:
    """Construct the deterministic text submitted for embedding."""
    if input_format_version != "v1":
        raise ValueError("Unsupported embedding input format")
    # For article_title="الصيام" and section=None, v1 adds only the title
    # and two newlines before content. Both count toward the input budget.
    prefix = f"عنوان المقال: {article_title}"

    if section:
        prefix += f"\nالقسم: {section}"

    return f"{prefix}\n\n{content}"
