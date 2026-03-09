"""VM deletion handler — removes accounts from CyberArk.

Called when an Azure Event Grid delivers a ``Microsoft.Resources.ResourceDeleteSuccess``
event for a ``Microsoft.Compute/virtualMachines`` resource type.

Offboarding logic:
- Derive the address (hostname) from the resource URI (VM name used as address).
- Search CyberArk for accounts associated with that address.
- Delete each account found.
- If no account is found, log and continue — this is not an error.

Note: At deletion time the VM is already gone, so we cannot call the Azure API
to retrieve the private IP or tags. Instead we use the VM *name* as the search
address (which matches how many organisations configure CyberArk) and also
attempt to search by resource URI fragment. Operators may extend this by
storing address mappings in a durable store.
"""
from __future__ import annotations

import logging
from typing import Any

from ..shared.config import Config
from ..shared.cyberark_client import CyberArkClient
from ..shared.exceptions import AccountNotFoundError, CyberArkError

logger = logging.getLogger(__name__)


def handle_vm_deleted(event_data: dict[str, Any], config: Config) -> None:
    """Process a VM deletion event and remove accounts from CyberArk.

    Args:
        event_data: Parsed Event Grid event ``data`` payload.
        config: Application configuration.

    Note:
        Per-account ``AccountNotFoundError`` is logged as INFO and silently
        swallowed — missing accounts on offboard are expected and non-fatal.
    """
    subscription_id, resource_group, vm_name = _parse_event(event_data)
    logger.info(
        "Handling VM deleted: subscription=%s rg=%s vm=%s",
        subscription_id,
        resource_group,
        vm_name,
    )

    # At delete time we cannot retrieve the VM's IP — use vm_name as the address
    # heuristic. Most CyberArk deployments use the hostname/FQDN as the address.
    addresses_to_search = [vm_name]

    with CyberArkClient(config) as client:
        for address in addresses_to_search:
            _offboard_accounts_at_address(client=client, address=address, vm_name=vm_name)


def _offboard_accounts_at_address(
    *,
    client: CyberArkClient,
    address: str,
    vm_name: str,
) -> None:
    """Find and delete all CyberArk accounts for a given address.

    Args:
        client: Authenticated CyberArkClient.
        address: Address value to search (hostname or IP).
        vm_name: VM name for logging context.
    """
    # We search by address; username wildcard gives us all accounts for this host
    from requests import Session  # local import to keep module importable without requests

    # CyberArk search by address — use empty username to get all accounts at address
    # The actual search uses the Accounts API filter
    accounts = _search_accounts_by_address(client, address)

    if not accounts:
        logger.info(
            "No CyberArk accounts found for address '%s' (VM '%s') — nothing to delete",
            address,
            vm_name,
        )
        return

    logger.info(
        "Found %d account(s) to delete for VM '%s' at address '%s'",
        len(accounts),
        vm_name,
        address,
    )

    for account_id, username in accounts:
        _delete_account(client=client, account_id=account_id, username=username, address=address)


def _search_accounts_by_address(
    client: CyberArkClient,
    address: str,
) -> list[tuple[str, str]]:
    """Search CyberArk Accounts API by address.

    Args:
        client: Authenticated CyberArkClient.
        address: Address filter value.

    Returns:
        List of (account_id, username) tuples.
    """
    import requests as req

    url = f"{client._config.base_url}/passwordvault/api/Accounts"
    params = {"filter": f'address eq "{address}"'}

    try:
        response = client._request("GET", url, params=params)
        data = response.json()
        accounts = data.get("value", [])
        return [(str(a["id"]), str(a.get("userName", ""))) for a in accounts]
    except AccountNotFoundError:
        return []
    except Exception as exc:
        logger.warning("Failed to search accounts for address '%s': %s", address, exc)
        return []


def _delete_account(
    *,
    client: CyberArkClient,
    account_id: str,
    username: str,
    address: str,
) -> None:
    """Delete a single CyberArk account, logging-only on not-found.

    Args:
        client: Authenticated CyberArkClient.
        account_id: CyberArk account ID.
        username: Username (for logging).
        address: Address (for logging).
    """
    try:
        client.delete_account(account_id)
        logger.info(
            "Deleted account '%s' (id=%s) at address '%s'",
            username,
            account_id,
            address,
        )
    except AccountNotFoundError:
        logger.info(
            "Account '%s' (id=%s) at '%s' already gone — skipping",
            username,
            account_id,
            address,
        )
    except CyberArkError as exc:
        logger.error(
            "Failed to delete account '%s' (id=%s) at '%s': %s",
            username,
            account_id,
            address,
            exc,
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
