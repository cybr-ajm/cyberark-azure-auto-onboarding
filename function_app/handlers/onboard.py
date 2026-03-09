"""VM creation handler — onboards accounts into CyberArk.

Called when an Azure Event Grid delivers a ``Microsoft.Resources.ResourceWriteSuccess``
event for a ``Microsoft.Compute/virtualMachines`` resource type.

Onboarding logic:
1. Pull ``adminUsername`` from VM OS profile — always onboard.
2. If VM has tag ``CyberArkUsernames`` (comma-separated) — onboard each.
3. Generate a secure random password per account, then onboard to CyberArk.
4. If VM has tag ``CyberArkSafe`` → use that safe.
5. If no safe tag or onboarding to safe fails → add to Pending Accounts.
"""
from __future__ import annotations

import logging
from typing import Any

from ..shared.azure_client import get_vm_details
from ..shared.config import Config
from ..shared.cyberark_client import CyberArkClient
from ..shared.exceptions import AccountNotFoundError, OnboardingError
from ..shared.password_utils import generate_password

logger = logging.getLogger(__name__)


def handle_vm_created(event_data: dict[str, Any], config: Config) -> None:
    """Process a VM creation event and onboard accounts into CyberArk.

    Args:
        event_data: Parsed Event Grid event ``data`` payload.
        config: Application configuration.

    Raises:
        Does not raise — all per-account errors are logged and processing continues
        for remaining accounts.
    """
    subscription_id, resource_group, vm_name = _parse_event(event_data)
    logger.info(
        "Handling VM created: subscription=%s rg=%s vm=%s",
        subscription_id,
        resource_group,
        vm_name,
    )

    # ── Fetch VM details ────────────────────────────────────────────────────
    try:
        vm = get_vm_details(subscription_id, resource_group, vm_name)
    except Exception as exc:
        logger.error(
            "Failed to retrieve details for VM '%s' (rg=%s sub=%s): %s",
            vm_name, resource_group, subscription_id, exc,
        )
        return

    address = vm["private_ip"] or vm_name  # fall back to name if no IP yet
    tags: dict[str, str] = vm.get("tags", {})
    platform_id: str = tags.get("CyberArkPlatformId", config.platform_id)
    safe_name: str = tags.get("CyberArkSafe", "")

    # ── Build username list ─────────────────────────────────────────────────
    usernames: list[str] = []
    if vm.get("admin_username"):
        usernames.append(vm["admin_username"])

    extra_tag = tags.get("CyberArkUsernames", "")
    for username in extra_tag.split(","):
        username = username.strip()
        if username and username not in usernames:
            usernames.append(username)

    if not usernames:
        logger.warning(
            "No usernames to onboard for VM '%s' — VM has no adminUsername and no CyberArkUsernames tag",
            vm_name,
        )
        return

    logger.info("Usernames to onboard for '%s': %s", vm_name, usernames)

    # ── Onboard each account ────────────────────────────────────────────────
    with CyberArkClient(config) as client:
        for username in usernames:
            _onboard_account(
                client=client,
                username=username,
                address=address,
                safe_name=safe_name,
                platform_id=platform_id,
                config=config,
            )


def _onboard_account(
    *,
    client: CyberArkClient,
    username: str,
    address: str,
    safe_name: str,
    platform_id: str,
    config: Config,
) -> None:
    """Onboard a single account, falling back to Pending Accounts on failure.

    Args:
        client: Authenticated CyberArkClient.
        username: Account username.
        address: VM hostname or private IP.
        safe_name: Desired safe (may be empty if no tag).
        platform_id: CyberArk platform ID.
        config: App configuration (for pending safe fallback).
    """
    # Skip if already onboarded
    try:
        if client.account_exists(username, address):
            logger.info("Account '%s' at '%s' already exists in CyberArk — skipping", username, address)
            return
    except Exception as exc:
        logger.warning("Could not check existence of '%s' at '%s': %s — proceeding with onboard", username, address, exc)

    password = generate_password()

    # Try onboarding to the specified safe first
    if safe_name:
        try:
            client.onboard_to_safe(
                username=username,
                address=address,
                password=password,
                safe_name=safe_name,
                platform_id=platform_id,
            )
            logger.info("Successfully onboarded '%s' to safe '%s'", username, safe_name)
            return
        except (OnboardingError, AccountNotFoundError) as exc:
            logger.warning(
                "Failed to onboard '%s' to safe '%s': %s — falling back to Pending Accounts",
                username, safe_name, exc,
            )
        except Exception as exc:
            logger.warning(
                "Unexpected error onboarding '%s' to safe '%s': %s — falling back to Pending Accounts",
                username, safe_name, exc,
            )

    # Fallback: Pending Accounts
    _add_to_pending_fallback(client=client, username=username, address=address)


def _add_to_pending_fallback(*, client: CyberArkClient, username: str, address: str) -> None:
    """Add account to Pending Accounts with error logging."""
    try:
        client.add_to_pending(
            username=username,
            address=address,
            reason="Azure VM auto-discovered — safe assignment pending manual review",
        )
    except Exception as exc:
        logger.error(
            "CRITICAL: Failed to add '%s' at '%s' to Pending Accounts: %s",
            username, address, exc,
        )


def _parse_event(event_data: dict[str, Any]) -> tuple[str, str, str]:
    """Extract subscription, resource group, and VM name from event data.

    Args:
        event_data: The ``data`` field of an Event Grid event.

    Returns:
        Tuple of (subscription_id, resource_group, vm_name).

    Raises:
        ValueError: If the resource URI is missing or malformed.
    """
    resource_uri: str = event_data.get("resourceUri", "")
    if not resource_uri:
        raise ValueError("Event data missing 'resourceUri'")

    # /subscriptions/{subId}/resourceGroups/{rg}/providers/Microsoft.Compute/virtualMachines/{name}
    parts = resource_uri.lower().split("/")
    try:
        sub_idx = parts.index("subscriptions")
        rg_idx = parts.index("resourcegroups")
        vm_idx = parts.index("virtualmachines")
        subscription_id = resource_uri.split("/")[sub_idx + 1]
        resource_group = resource_uri.split("/")[rg_idx + 1]
        vm_name = resource_uri.split("/")[vm_idx + 1]
    except (ValueError, IndexError) as exc:
        raise ValueError(f"Could not parse resource URI: {resource_uri!r}") from exc

    return subscription_id, resource_group, vm_name
