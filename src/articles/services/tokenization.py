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
