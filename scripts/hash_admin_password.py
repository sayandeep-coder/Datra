"""Owner-run helper: python -m scripts.hash_admin_password

Prompts for the admin password (hidden input) and prints a PBKDF2 hash for ADMIN_PASSWORD_HASH, plus a fresh random
SESSION_SECRET. Put both in your local .env yourself; nothing is written to disk here and the password is never printed.
"""
import getpass
import secrets

from backend.auth import hash_password


def main() -> None:
    pw = getpass.getpass("Admin password (min 12 chars): ")
    if len(pw) < 12 or pw != getpass.getpass("Repeat: "):
        raise SystemExit("Passwords differ or are shorter than 12 characters.")
    print("\nAdd these two lines to your local .env:\n")
    print(f"ADMIN_PASSWORD_HASH={hash_password(pw)}")
    print(f"SESSION_SECRET={secrets.token_urlsafe(48)}")


if __name__ == "__main__":
    main()
