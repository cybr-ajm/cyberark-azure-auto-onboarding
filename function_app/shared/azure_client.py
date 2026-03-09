"""Azure resource client for retrieving VM details.

Uses azure-mgmt-compute and azure-mgmt-network with DefaultAzureCredential
(Managed Identity in Azure, developer identity locally via ``az login``).
"""
from __future__ import annotations

import logging
from typing import Any

from azure.identity import DefaultAzureCredential
from azure.mgmt.compute import ComputeManagementClient
from azure.mgmt.network import NetworkManagementClient

logger = logging.getLogger(__name__)


def get_vm_details(
    subscription_id: str,
    resource_group: str,
    vm_name: str,
) -> dict[str, Any]:
    """Retrieve key details for an Azure VM.

    Fetches the VM's admin username, OS type, tags, and primary private IP.
    Network calls are made only if a NIC is attached.

    Args:
        subscription_id: Azure subscription GUID.
        resource_group: Resource group containing the VM.
        vm_name: Name of the virtual machine.

    Returns:
        Dictionary with keys:
          - ``admin_username`` (str): OS profile admin username.
          - ``os_type`` (str): ``"Windows"`` or ``"Linux"``.
          - ``tags`` (dict[str, str]): VM tag key/value pairs.
          - ``private_ip`` (str): Primary private IP, or empty string if unavailable.
          - ``vm_id`` (str): Azure resource ID of the VM.

    Raises:
        azure.core.exceptions.ResourceNotFoundError: If the VM does not exist.
    """
    credential = DefaultAzureCredential()
    compute_client = ComputeManagementClient(credential, subscription_id)
    network_client = NetworkManagementClient(credential, subscription_id)

    logger.info(
        "Fetching VM details: subscription=%s rg=%s vm=%s",
        subscription_id,
        resource_group,
        vm_name,
    )
    vm = compute_client.virtual_machines.get(
        resource_group_name=resource_group,
        vm_name=vm_name,
        expand="instanceView",
    )

    # ── OS profile ─────────────────────────────────────────────────────────
    os_profile = vm.os_profile
    admin_username: str = ""
    if os_profile and os_profile.admin_username:
        admin_username = os_profile.admin_username

    # ── OS type ────────────────────────────────────────────────────────────
    os_type = "Unknown"
    if vm.storage_profile and vm.storage_profile.os_disk:
        os_type = str(vm.storage_profile.os_disk.os_type or "Unknown")

    # ── Tags ───────────────────────────────────────────────────────────────
    tags: dict[str, str] = dict(vm.tags) if vm.tags else {}

    # ── Private IP ─────────────────────────────────────────────────────────
    private_ip = ""
    try:
        nics = vm.network_profile.network_interfaces if vm.network_profile else []
        for nic_ref in nics:
            nic_id: str = nic_ref.id or ""
            # Parse NIC name and RG from resource ID
            # /subscriptions/.../resourceGroups/{rg}/providers/Microsoft.Network/networkInterfaces/{name}
            parts = nic_id.split("/")
            nic_name = parts[-1]
            nic_rg = parts[parts.index("resourceGroups") + 1] if "resourceGroups" in parts else resource_group
            nic = network_client.network_interfaces.get(nic_rg, nic_name)
            if nic.ip_configurations:
                for ip_config in nic.ip_configurations:
                    if ip_config.private_ip_address:
                        private_ip = ip_config.private_ip_address
                        break
            if private_ip:
                break
    except Exception as exc:
        logger.warning("Could not retrieve private IP for VM '%s': %s", vm_name, exc)

    result: dict[str, Any] = {
        "admin_username": admin_username,
        "os_type": os_type,
        "tags": tags,
        "private_ip": private_ip,
        "vm_id": vm.id or "",
    }
    logger.info(
        "VM details retrieved: name=%s admin_username=%s os_type=%s private_ip=%s tags=%s",
        vm_name,
        admin_username,
        os_type,
        private_ip,
        list(tags.keys()),
    )
    return result
