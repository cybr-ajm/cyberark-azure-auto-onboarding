"""Secure password generation utilities.

Passwords are generated using ``secrets`` (cryptographically secure RNG)
and are guaranteed to satisfy complexity requirements before being returned.
"""
from __future__ import annotations

import secrets
import string


# Character pools
_UPPER = string.ascii_uppercase
_LOWER = string.ascii_lowercase
_DIGITS = string.digits
_SPECIAL = "!@#$%^&*()-_=+[]{}|;:,.<>?"
_ALL = _UPPER + _LOWER + _DIGITS + _SPECIAL


def generate_password(length: int = 24) -> str:
    """Generate a cryptographically secure random password.

    The returned password is guaranteed to contain at least one character
    from each complexity class: uppercase, lowercase, digit, and special.

    Args:
        length: Total password length. Must be >= 20.

    Returns:
        A random password string of the requested length.

    Raises:
        ValueError: If ``length`` is less than 20.
    """
    if length < 20:
        raise ValueError(f"Password length must be >= 20, got {length}")

    while True:
        # Build a candidate with at least one character from each required class
        mandatory = [
            secrets.choice(_UPPER),
            secrets.choice(_LOWER),
            secrets.choice(_DIGITS),
            secrets.choice(_SPECIAL),
        ]
        remainder = [secrets.choice(_ALL) for _ in range(length - len(mandatory))]
        chars = mandatory + remainder

        # Shuffle to avoid predictable positions for the mandatory chars
        secrets.SystemRandom().shuffle(chars)
        password = "".join(chars)

        # Verify all complexity classes are present (belt-and-suspenders)
        if (
            any(c in _UPPER for c in password)
            and any(c in _LOWER for c in password)
            and any(c in _DIGITS for c in password)
            and any(c in _SPECIAL for c in password)
        ):
            return password
