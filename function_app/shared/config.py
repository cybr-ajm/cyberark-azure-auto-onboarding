"""Configuration loader for CyberArk Cloud Onboarding.

Priority order:
  1. Azure App Configuration (if AZURE_APPCONFIG_ENDPOINT is set)
  2. Environment variables (local dev / fallback)

Secrets are always loaded from Azure Key Vault via DefaultAzureCredential
(AZURE_KEYVAULT_URL must be set). In local dev with a connected Key Vault
this still works — just ensure your identity has the Key Vault Secrets User role.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from typing import Literal

from azure.identity import DefaultAzureCredential
from azure.keyvault.secrets import SecretClient

from .exceptions import ConfigurationError

logger = logging.getLogger(__name__)

DeploymentType = Literal["self-hosted", "ispss"]
AuthMethod = Literal["cyberark", "ldap"]


@dataclass
class Config:
    """Typed, immutable configuration for the onboarding function."""

    # ── Deployment mode ──────────────────────────────────────────────────────
    deployment_type: DeploymentType = "self-hosted"
    auth_method: AuthMethod = "cyberark"  # self-hosted only

    # ── CyberArk endpoint ────────────────────────────────────────────────────
    pvwa_url: str = ""                  # self-hosted: https://pvwa.corp.com
    ispss_subdomain: str = ""           # ISPSS: {subdomain}.privilegecloud.cyberark.cloud

    # ── Onboarding defaults ──────────────────────────────────────────────────
    pending_accounts_safe: str = "PendingAccounts"
    platform_id: str = "WinServerLocal"

    # ── Secrets (populated from Key Vault, never from env files) ─────────────
    cyberark_username: str = field(default="", repr=False)
    cyberark_password: str = field(default="", repr=False)
    ispss_client_id: str = field(default="", repr=False)
    ispss_client_secret: str = field(default="", repr=False)

    def validate(self) -> None:
        """Raise ConfigurationError if required fields are missing."""
        if self.deployment_type not in ("self-hosted", "ispss"):
            raise ConfigurationError(
                f"DEPLOYMENT_TYPE must be 'self-hosted' or 'ispss', got '{self.deployment_type}'"
            )

        if self.deployment_type == "self-hosted":
            if not self.pvwa_url:
                raise ConfigurationError("PVWA_URL is required for self-hosted deployment")
            if not self.cyberark_username or not self.cyberark_password:
                raise ConfigurationError(
                    "Key Vault secrets 'cyberark-username' and 'cyberark-password' are required "
                    "for self-hosted deployment"
                )
        else:  # ispss
            if not self.ispss_subdomain:
                raise ConfigurationError("ISPSS_SUBDOMAIN is required for ISPSS deployment")
            if not self.ispss_client_id or not self.ispss_client_secret:
                raise ConfigurationError(
                    "Key Vault secrets 'ispss-client-id' and 'ispss-client-secret' are required "
                    "for ISPSS deployment"
                )

    @property
    def base_url(self) -> str:
        """Return the PVWA base URL regardless of deployment type."""
        if self.deployment_type == "self-hosted":
            return self.pvwa_url.rstrip("/")
        subdomain = self.ispss_subdomain
        return f"https://{subdomain}.privilegecloud.cyberark.cloud"

    @property
    def ispss_token_url(self) -> str:
        """OAuth2 token endpoint for ISPSS."""
        subdomain = self.ispss_subdomain
        return (
            f"https://{subdomain}.privilegecloud.cyberark.cloud"
            f"/oauth2/token/{subdomain}"
        )


def _get_appconfig_values(endpoint: str, keys: list[str]) -> dict[str, str]:
    """Fetch key-value pairs from Azure App Configuration.

    Args:
        endpoint: App Configuration endpoint URL.
        keys: List of setting keys to retrieve.

    Returns:
        Mapping of key → value for found settings.
    """
    try:
        from azure.appconfiguration import AzureAppConfigurationClient  # type: ignore[import]

        credential = DefaultAzureCredential()
        client = AzureAppConfigurationClient(endpoint, credential)
        values: dict[str, str] = {}
        for key in keys:
            try:
                setting = client.get_configuration_setting(key=key)
                if setting.value is not None:
                    values[key] = setting.value
            except Exception as exc:
                logger.debug("App Config key '%s' not found: %s", key, exc)
        return values
    except ImportError:
        logger.warning("azure-appconfiguration not installed; falling back to env vars")
        return {}
    except Exception as exc:
        logger.warning("Failed to connect to App Configuration: %s; falling back to env vars", exc)
        return {}


def _get_keyvault_secret(client: SecretClient, name: str) -> str:
    """Retrieve a secret from Key Vault, returning empty string if not found."""
    try:
        secret = client.get_secret(name)
        return secret.value or ""
    except Exception as exc:
        logger.debug("Key Vault secret '%s' not found: %s", name, exc)
        return ""


def load_config() -> Config:
    """Load and validate the full application configuration.

    Reads non-secret settings from Azure App Configuration (or env vars),
    then fetches secrets from Azure Key Vault.

    Returns:
        Validated Config instance.

    Raises:
        ConfigurationError: If required settings are missing or invalid.
    """
    # ── Non-secret settings ───────────────────────────────────────────────
    appconfig_endpoint = os.environ.get("AZURE_APPCONFIG_ENDPOINT", "")
    setting_keys = [
        "DEPLOYMENT_TYPE",
        "AUTH_METHOD",
        "PVWA_URL",
        "ISPSS_SUBDOMAIN",
        "PENDING_ACCOUNTS_SAFE",
        "PLATFORM_ID",
    ]

    if appconfig_endpoint:
        logger.info("Loading config from Azure App Configuration: %s", appconfig_endpoint)
        raw = _get_appconfig_values(appconfig_endpoint, setting_keys)
    else:
        logger.info("AZURE_APPCONFIG_ENDPOINT not set; loading config from environment variables")
        raw = {}

    def get(key: str, default: str = "") -> str:
        return raw.get(key) or os.environ.get(key, default)

    deployment_type = get("DEPLOYMENT_TYPE", "self-hosted")
    auth_method = get("AUTH_METHOD", "cyberark")

    # ── Secrets from Key Vault ─────────────────────────────────────────────
    keyvault_url = os.environ.get("AZURE_KEYVAULT_URL", "")
    cyberark_username = ""
    cyberark_password = ""
    ispss_client_id = ""
    ispss_client_secret = ""

    if keyvault_url:
        logger.info("Loading secrets from Key Vault: %s", keyvault_url)
        credential = DefaultAzureCredential()
        kv_client = SecretClient(vault_url=keyvault_url, credential=credential)
        cyberark_username = _get_keyvault_secret(kv_client, "cyberark-username")
        cyberark_password = _get_keyvault_secret(kv_client, "cyberark-password")
        ispss_client_id = _get_keyvault_secret(kv_client, "ispss-client-id")
        ispss_client_secret = _get_keyvault_secret(kv_client, "ispss-client-secret")
    else:
        logger.warning(
            "AZURE_KEYVAULT_URL not set; secrets will not be loaded from Key Vault. "
            "This is only acceptable for local unit testing."
        )

    cfg = Config(
        deployment_type=deployment_type,  # type: ignore[arg-type]
        auth_method=auth_method,  # type: ignore[arg-type]
        pvwa_url=get("PVWA_URL"),
        ispss_subdomain=get("ISPSS_SUBDOMAIN"),
        pending_accounts_safe=get("PENDING_ACCOUNTS_SAFE", "PendingAccounts"),
        platform_id=get("PLATFORM_ID", "WinServerLocal"),
        cyberark_username=cyberark_username,
        cyberark_password=cyberark_password,
        ispss_client_id=ispss_client_id,
        ispss_client_secret=ispss_client_secret,
    )
    cfg.validate()
    return cfg
