"""Custom exception hierarchy for CyberArk Cloud Onboarding."""
from __future__ import annotations

from typing import Optional


class CyberArkError(Exception):
    """Base exception for all CyberArk-related errors."""

    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code

    def __str__(self) -> str:
        if self.status_code:
            return f"[HTTP {self.status_code}] {self.message}"
        return self.message


class AuthenticationError(CyberArkError):
    """Raised when authentication to CyberArk fails.

    This covers both self-hosted PVWA credential failures and
    ISPSS OAuth2 client credential errors.
    """


class AccountNotFoundError(CyberArkError):
    """Raised when an expected CyberArk account cannot be located.

    Used during offboarding when the account to delete does not exist.
    Callers should typically log and continue rather than re-raise.
    """


class OnboardingError(CyberArkError):
    """Raised when account onboarding or safe-assignment fails.

    May wrap underlying HTTP errors from the PVWA API.
    """


class ConfigurationError(CyberArkError):
    """Raised when required configuration is missing or invalid.

    Typically occurs at startup before any API calls are made.
    """
