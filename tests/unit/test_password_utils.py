"""Unit tests for password_utils.generate_password."""
from __future__ import annotations

import string

import pytest

from function_app.shared.password_utils import generate_password


class TestGeneratePassword:
    def test_default_length(self) -> None:
        pwd = generate_password()
        assert len(pwd) == 24

    def test_custom_length(self) -> None:
        pwd = generate_password(length=32)
        assert len(pwd) == 32

    def test_minimum_length_boundary(self) -> None:
        pwd = generate_password(length=20)
        assert len(pwd) == 20

    def test_rejects_too_short(self) -> None:
        with pytest.raises(ValueError, match="must be >= 20"):
            generate_password(length=8)

    def test_contains_uppercase(self) -> None:
        for _ in range(20):
            pwd = generate_password()
            assert any(c in string.ascii_uppercase for c in pwd), f"No uppercase in: {pwd}"

    def test_contains_lowercase(self) -> None:
        for _ in range(20):
            pwd = generate_password()
            assert any(c in string.ascii_lowercase for c in pwd), f"No lowercase in: {pwd}"

    def test_contains_digit(self) -> None:
        for _ in range(20):
            pwd = generate_password()
            assert any(c in string.digits for c in pwd), f"No digit in: {pwd}"

    def test_contains_special(self) -> None:
        special = "!@#$%^&*()-_=+[]{}|;:,.<>?"
        for _ in range(20):
            pwd = generate_password()
            assert any(c in special for c in pwd), f"No special char in: {pwd}"

    def test_passwords_are_unique(self) -> None:
        passwords = {generate_password() for _ in range(100)}
        # Very unlikely to get duplicates with 24-char random passwords
        assert len(passwords) == 100

    def test_only_printable_ascii(self) -> None:
        for _ in range(20):
            pwd = generate_password()
            assert pwd.isprintable()
            assert all(32 <= ord(c) <= 126 for c in pwd)
