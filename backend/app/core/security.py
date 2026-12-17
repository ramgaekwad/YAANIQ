"""Password hashing and session token hashing helpers."""

import hashlib
import secrets


def hash_password(password: str, salt: bytes | None = None) -> tuple[bytes, bytes]:
    """Derive a scrypt digest and salt for password storage."""
    if salt is None:
        salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
    return salt, digest


def verify_password(password: str, salt: bytes, expected_digest: bytes) -> bool:
    """Verify a password against a stored salt and scrypt digest in constant time."""
    _, candidate = hash_password(password, salt=salt)
    return secrets.compare_digest(expected_digest, candidate)


def new_session_token() -> str:
    """Generate a high-entropy opaque session token."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Return the SHA-256 hex digest of a session token for database storage."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
