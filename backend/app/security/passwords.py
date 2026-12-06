"""Password hashing (Argon2id) and password policy."""

from __future__ import annotations

import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher()  # Argon2id with library-recommended parameters

_COMMON_PASSWORDS = {
    "password", "password1", "password123", "123456789012", "qwertyuiop", "letmein123",
    "welcome123", "admin123456", "changeme123", "coldchain123", "iloveyou123",
}


def hash_secret(secret: str) -> str:
    return _hasher.hash(secret)


def verify_secret(secret: str, hashed: str) -> bool:
    try:
        return _hasher.verify(hashed, secret)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(hashed: str) -> bool:
    return _hasher.check_needs_rehash(hashed)


# A precomputed hash used to equalise timing when the username does not exist.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def burn_verification_time(secret: str) -> None:
    verify_secret(secret, _DUMMY_HASH)


def validate_password_policy(password: str, *, username: str | None = None, min_length: int = 12) -> list[str]:
    """Return a list of human-readable policy violations (empty list = acceptable)."""
    problems: list[str] = []
    if len(password) < min_length:
        problems.append(f"must be at least {min_length} characters long")
    if len(password) > 128:
        problems.append("must be at most 128 characters long")
    classes = sum(
        [
            any(c.islower() for c in password),
            any(c.isupper() for c in password),
            any(c.isdigit() for c in password),
            any(not c.isalnum() for c in password),
        ]
    )
    if classes < 3:
        problems.append("must contain at least three of: lowercase, uppercase, digit, symbol")
    if username and username.lower() in password.lower():
        problems.append("must not contain the username")
    if password.lower() in _COMMON_PASSWORDS:
        problems.append("is too common")
    return problems


def generate_device_secret() -> str:
    """High-entropy secret for MQTT device authentication (shown once, stored hashed)."""
    return secrets.token_urlsafe(24)
