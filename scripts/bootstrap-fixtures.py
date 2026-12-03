"""Create disposable synthetic identity tokens for Compose without printing them."""

import os
import secrets
from pathlib import Path


def main():
    path = Path(".env")
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        print("Existing lab .env preserved.")
        return
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        for name in ("LAB_CLIENT_A_TOKEN", "LAB_CLIENT_B_TOKEN"):
            file.write(f"{name}={secrets.token_urlsafe(32)}\n")
    print("Generated two synthetic lab credentials in the ignored .env file.")


if __name__ == "__main__":
    main()
