"""CyberArk REST API client supporting both self-hosted PVWA and ISPSS.

Features:
- Transparent auth for self-hosted (CyberArk/LDAP) and ISPSS (OAuth2)
- Automatic retry on 429/503 with exponential backoff + jitter
- Context-manager support (logs off on exit for self-hosted)
- Passwords are never logged — all secret values are redacted in logs
"""
from __future__ import annotations

import logging
import time
import random
from types import TracebackType
from typing import Any

import requests
from requests import Response

from .config import Config
from .exceptions import (
    AccountNotFoundError,
    AuthenticationError,
    CyberArkError,
    OnboardingError,
)

logger = logging.getLogger(__name__)

# Retry configuration
_MAX_RETRIES = 4
_BACKOFF_BASE = 1.5   # seconds
_RETRYABLE_CODES = {429, 503}


def _redact(value: str) -> str:
    """Return a redacted placeholder so secrets never appear in logs."""
    if not value:
        return "<empty>"
    return f"<redacted:{len(value)}chars>"


class CyberArkClient:
    """High-level CyberArk REST API client.

    Supports both self-hosted PVWA and CyberArk Privilege Cloud (ISPSS).
    Use as a context manager to ensure proper session cleanup.

    Example::

        with CyberArkClient(config) as client:
            if not client.account_exists("administrator", "10.0.0.5"):
                client.onboard_to_safe("administrator", "10.0.0.5", "MyPassword", "WinSafe")
    """

    def __init__(self, config: Config, session: requests.Session | None = None) -> None:
        self._config = config
        self._session = session or requests.Session()
        self._session.headers.update({"Content-Type": "application/json"})
        self._token: str | None = None
        self._authenticated = False

    # ── Context manager ───────────────────────────────────────────────────────

    def __enter__(self) -> "CyberArkClient":
        self.authenticate()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        try:
            self.logoff()
        except Exception as exc:
            logger.warning("Logoff failed (ignored): %s", exc)

    # ── Authentication ────────────────────────────────────────────────────────

    def authenticate(self) -> None:
        """Authenticate to CyberArk and store the session token.

        Raises:
            AuthenticationError: If authentication fails.
        """
        if self._config.deployment_type == "ispss":
            self._authenticate_ispss()
        else:
            self._authenticate_selfhosted()
        self._authenticated = True
        logger.info(
            "Authenticated to CyberArk (%s, deployment=%s)",
            self._config.base_url,
            self._config.deployment_type,
        )

    def _authenticate_selfhosted(self) -> None:
        """Authenticate using CyberArk or LDAP credentials."""
        auth_type = self._config.auth_method  # "cyberark" or "ldap"
        url = f"{self._config.base_url}/PasswordVault/API/auth/{auth_type}/Logon"
        payload = {
            "username": self._config.cyberark_username,
            "password": self._config.cyberark_password,
        }
        logger.debug("POST %s (username=%s, password=%s)", url, self._config.cyberark_username, _redact(self._config.cyberark_password))
        response = self._request("POST", url, json=payload, _auth_call=True)
        # Token is returned as a quoted string body
        token = response.text.strip().strip('"')
        if not token:
            raise AuthenticationError("Empty token received from CyberArk logon")
        self._token = token
        self._session.headers.update({"Authorization": token})

    def _authenticate_ispss(self) -> None:
        """Authenticate via OAuth2 client credentials for ISPSS."""
        url = self._config.ispss_token_url
        payload = {
            "grant_type": "client_credentials",
            "client_id": self._config.ispss_client_id,
            "client_secret": self._config.ispss_client_secret,
        }
        logger.debug(
            "POST %s (client_id=%s, client_secret=%s)",
            url,
            self._config.ispss_client_id,
            _redact(self._config.ispss_client_secret),
        )
        # OAuth2 token endpoint expects form-encoded body
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        response = self._request("POST", url, data=payload, headers=headers, _auth_call=True)
        data = response.json()
        access_token = data.get("access_token", "")
        if not access_token:
            raise AuthenticationError("No access_token in ISPSS OAuth2 response")
        self._token = access_token
        self._session.headers.update({"Authorization": f"Bearer {access_token}"})

    # ── Account operations ────────────────────────────────────────────────────

    def account_exists(self, username: str, address: str) -> bool:
        """Check whether an account already exists in CyberArk.

        Args:
            username: The account username to search for.
            address: The VM hostname or IP address.

        Returns:
            True if at least one matching account is found.
        """
        account_id = self._find_account_id(username, address)
        return account_id is not None

    def get_account_id(self, username: str, address: str) -> str:
        """Return the CyberArk account ID for the given username + address.

        Args:
            username: The account username.
            address: The VM hostname or IP address.

        Returns:
            The CyberArk account ID string.

        Raises:
            AccountNotFoundError: If the account does not exist.
        """
        account_id = self._find_account_id(username, address)
        if account_id is None:
            raise AccountNotFoundError(
                f"Account '{username}' at address '{address}' not found in CyberArk"
            )
        return account_id

    def _find_account_id(self, username: str, address: str) -> str | None:
        """Search CyberArk Accounts API; return first matching ID or None."""
        url = f"{self._config.base_url}/passwordvault/api/Accounts"
        params = {
            "search": username,
            "filter": f'address eq "{address}"',
        }
        response = self._request("GET", url, params=params)
        data = response.json()
        accounts: list[dict[str, Any]] = data.get("value", [])
        if not accounts:
            return None
        # Prefer exact username match
        for acct in accounts:
            if acct.get("userName", "").lower() == username.lower():
                return str(acct["id"])
        return str(accounts[0]["id"])

    def onboard_to_safe(
        self,
        username: str,
        address: str,
        password: str,
        safe_name: str,
        platform_id: str | None = None,
        account_name: str | None = None,
    ) -> str:
        """Add an account to a CyberArk safe.

        Args:
            username: Account username.
            address: VM hostname or IP.
            password: The initial password to vault.
            safe_name: Target safe name.
            platform_id: CyberArk platform ID (overrides config default).
            account_name: Optional friendly name (defaults to ``username@address``).

        Returns:
            The newly created account's CyberArk ID.

        Raises:
            OnboardingError: If the API returns an error.
        """
        url = f"{self._config.base_url}/passwordvault/api/Accounts"
        name = account_name or f"{username}@{address}"
        payload: dict[str, Any] = {
            "name": name,
            "address": address,
            "userName": username,
            "platformId": platform_id or self._config.platform_id,
            "safeName": safe_name,
            "secretType": "password",
            "secret": password,
        }
        logger.info(
            "Onboarding account '%s' at '%s' to safe '%s' (platform=%s)",
            username,
            address,
            safe_name,
            platform_id or self._config.platform_id,
        )
        # Do not log payload — it contains the password
        response = self._request("POST", url, json=payload)
        data = response.json()
        account_id = str(data.get("id", ""))
        if not account_id:
            raise OnboardingError(f"Onboarding succeeded but no account ID returned for '{username}'")
        logger.info("Onboarded account '%s' (id=%s) to safe '%s'", username, account_id, safe_name)
        return account_id

    def add_to_pending(self, username: str, address: str, reason: str = "Auto-discovered via Azure Event Grid") -> None:
        """Add an account to CyberArk Pending Accounts (IncomingConnections).

        Args:
            username: Account username.
            address: VM hostname or IP.
            reason: Human-readable reason string.
        """
        url = f"{self._config.base_url}/passwordvault/api/IncomingConnections"
        payload = {
            "userName": username,
            "address": address,
            "reason": reason,
        }
        logger.info("Adding '%s' at '%s' to Pending Accounts", username, address)
        self._request("POST", url, json=payload)
        logger.info("Added '%s' at '%s' to Pending Accounts", username, address)

    def delete_account(self, account_id: str) -> None:
        """Delete an account from CyberArk by ID.

        Args:
            account_id: CyberArk account ID to delete.

        Raises:
            CyberArkError: If the deletion fails (non-404 errors).
        """
        url = f"{self._config.base_url}/passwordvault/api/Accounts/{account_id}"
        logger.info("Deleting CyberArk account id=%s", account_id)
        self._request("DELETE", url)
        logger.info("Deleted CyberArk account id=%s", account_id)

    def logoff(self) -> None:
        """Log off from self-hosted CyberArk PVWA.

        No-op for ISPSS (token-based, no server-side session).
        """
        if not self._authenticated:
            return
        if self._config.deployment_type != "self-hosted":
            return
        try:
            url = f"{self._config.base_url}/PasswordVault/API/Auth/Logoff"
            self._request("POST", url)
            logger.info("Logged off from CyberArk PVWA")
        finally:
            self._authenticated = False
            self._token = None
            self._session.headers.pop("Authorization", None)

    # ── HTTP internals ────────────────────────────────────────────────────────

    def _request(
        self,
        method: str,
        url: str,
        *,
        _auth_call: bool = False,
        **kwargs: Any,
    ) -> Response:
        """Execute an HTTP request with retry logic.

        Retries on 429 and 503 using exponential backoff with full jitter.

        Args:
            method: HTTP method (GET, POST, DELETE, …).
            url: Full URL to request.
            _auth_call: If True, suppress auth-header injection (used during logon).
            **kwargs: Passed directly to ``requests.Session.request``.

        Returns:
            The successful ``Response`` object.

        Raises:
            AuthenticationError: On 401/403.
            AccountNotFoundError: On 404.
            OnboardingError: On 409 (conflict).
            CyberArkError: On other 4xx/5xx after retries are exhausted.
        """
        last_exc: Exception | None = None
        for attempt in range(_MAX_RETRIES):
            try:
                response = self._session.request(method, url, timeout=30, **kwargs)
                if response.status_code in _RETRYABLE_CODES:
                    wait = _backoff(attempt)
                    logger.warning(
                        "Received %s from %s %s; retrying in %.1fs (attempt %d/%d)",
                        response.status_code, method, url, wait, attempt + 1, _MAX_RETRIES,
                    )
                    time.sleep(wait)
                    continue
                self._raise_for_status(response)
                return response
            except (AuthenticationError, AccountNotFoundError, OnboardingError):
                raise
            except CyberArkError as exc:
                last_exc = exc
                if attempt < _MAX_RETRIES - 1:
                    wait = _backoff(attempt)
                    logger.warning("CyberArkError on attempt %d; retrying in %.1fs", attempt + 1, wait)
                    time.sleep(wait)
                else:
                    raise
            except requests.RequestException as exc:
                last_exc = exc
                if attempt < _MAX_RETRIES - 1:
                    wait = _backoff(attempt)
                    logger.warning("Request error on attempt %d: %s; retrying in %.1fs", attempt + 1, exc, wait)
                    time.sleep(wait)
                else:
                    raise CyberArkError(f"HTTP request failed after {_MAX_RETRIES} attempts: {exc}") from exc

        raise CyberArkError(f"All {_MAX_RETRIES} attempts failed") from last_exc

    @staticmethod
    def _raise_for_status(response: Response) -> None:
        """Map HTTP error codes to typed exceptions."""
        if response.ok:
            return
        code = response.status_code
        # Try to extract a message from the response body
        try:
            body = response.json()
            msg = body.get("Details") or body.get("Message") or body.get("ErrorMessage") or response.text
        except Exception:
            msg = response.text or f"HTTP {code}"

        if code in (401, 403):
            raise AuthenticationError(f"Authentication/authorisation error: {msg}", status_code=code)
        if code == 404:
            raise AccountNotFoundError(f"Resource not found: {msg}", status_code=code)
        if code == 409:
            raise OnboardingError(f"Conflict (account may already exist): {msg}", status_code=code)
        raise CyberArkError(f"CyberArk API error: {msg}", status_code=code)


def _backoff(attempt: int) -> float:
    """Full jitter exponential backoff."""
    cap = 60.0
    base = _BACKOFF_BASE ** (attempt + 1)
    return random.uniform(0, min(cap, base))
