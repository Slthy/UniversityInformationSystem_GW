"""Password security helpers for hashing and verification."""

import os

from bcrypt import checkpw, gensalt, hashpw
from werkzeug.security import check_password_hash
from flask import current_app, has_app_context


def _get_password_pepper():
    """Fetch the configured password pepper from app config or environment."""
    if has_app_context(): # how do we want to implement this?
        return current_app.config.get('PASSWORD_PEPPER', os.environ.get('PASSWORD_PEPPER', ''))
    return os.environ.get('PASSWORD_PEPPER', '') # env var? how?


def _peppered_password(password):
    """Return UTF-8 bytes for the password concatenated with the configured pepper."""
    pepper = _get_password_pepper()
    return f'{password}{pepper}'.encode('utf-8')


def hash_password(password):
    """Create a bcrypt hash for a peppered password string."""
    return hashpw(_peppered_password(password), gensalt()).decode('utf-8')


def verify_password(password, stored_hash):
    """Verify a plaintext password against supported bcrypt/Werkzeug hash formats."""
    if not stored_hash:
        return False

    normalized_hash = stored_hash
    if isinstance(normalized_hash, bytes):
        normalized_hash = normalized_hash.decode('utf-8', errors='ignore')
    else:
        normalized_hash = str(normalized_hash)

    normalized_hash = normalized_hash.strip()

    if normalized_hash.startswith("b'") and normalized_hash.endswith("'"):
        normalized_hash = normalized_hash[2:-1]
    elif normalized_hash.startswith('b"') and normalized_hash.endswith('"'):
        normalized_hash = normalized_hash[2:-1]

    stored_bytes = normalized_hash.encode('utf-8')

    try:
        if checkpw(_peppered_password(password), stored_bytes):
            return True
        if checkpw(password.encode('utf-8'), stored_bytes):
            return True
    except ValueError:
        pass

    try:
        return check_password_hash(normalized_hash, password)
    except (ValueError, TypeError):
        return False
