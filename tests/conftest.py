"""Shared pytest fixtures for CyberArk Cloud Onboarding tests."""
from __future__ import annotations

import pytest

from function_app.shared.config import Config
from function_app.shared.cyberark_client import CyberArkClient


@pytest.fixture
def selfhosted_config() -> Config:
    """Return a minimal self-hosted Config for unit tests."""
    return Config(
        deployment_type="self-hosted",
        auth_method="cyberark",
        pvwa_url="https://pvwa.test.local",
        cyberark_username="svc_cyberark",
        cyberark_password="S3cur3P@ssword!Unit",
        pending_accounts_safe="PendingAccounts",
        platform_id="WinServerLocal",
    )


@pytest.fixture
def ispss_config() -> Config:
    """Return a minimal ISPSS Config for unit tests."""
    return Config(
        deployment_type="ispss",
        ispss_subdomain="testcorp",
        ispss_client_id="client-id-test",
        ispss_client_secret="client-secret-test",
        pending_accounts_safe="PendingAccounts",
        platform_id="WinServerLocal",
    )


@pytest.fixture
def vm_event_data() -> dict:
    """Minimal VM created/deleted event data payload."""
    return {
        "resourceUri": (
            "/subscriptions/00000000-0000-0000-0000-000000000000"
            "/resourceGroups/rg-test"
            "/providers/Microsoft.Compute/virtualMachines/vm-test-01"
        ),
        "operationName": "Microsoft.Compute/virtualMachines/write",
        "status": "Succeeded",
    }
