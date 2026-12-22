"""Generate a single-quoted ADMIN_PASSWORD_HASH assignment for .env."""

import warnings
from getpass import GetPassWarning, getpass

from argon2 import PasswordHasher
from argon2.low_level import Type


def main() -> None:
    # Refuse getpass's visible-input fallback when no terminal is available.
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        try:
            password = getpass("Administrator password: ")
            if not password:
                raise SystemExit("Password cannot be empty.")
            if password != getpass("Confirm password: "):
                raise SystemExit("Passwords do not match.")
        except GetPassWarning:
            raise SystemExit("Run this command in an interactive terminal.") from None
        except (EOFError, KeyboardInterrupt):
            raise SystemExit("Cancelled.") from None

    # Single quotes preserve the dollar signs in the Argon2id encoding.
    encoded = PasswordHasher(type=Type.ID).hash(password)
    print(f"ADMIN_PASSWORD_HASH='{encoded}'")


if __name__ == "__main__":
    main()
