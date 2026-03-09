"""Unit tests for the onboard handler."""
from __future__ import annotations

from unittest.mock import MagicMock, patch, call
import pytest

from function_app.handlers.onboard import (
    _parse_event,
    handle_vm_created,
)
from function_app.shared.config import Config
from function_app.shared.exceptions import OnboardingError


RESOURCE_URI = (
    "/subscriptions/aaa-bbb-ccc"
    "/resourceGroups/rg-test"
    "/providers/Microsoft.Compute/virtualMachines/vm-web-01"
)


@pytest.fixture
def event_data() -> dict:
    return {"resourceUri": RESOURCE_URI}


class TestParseEvent:
    def test_parses_correctly(self, event_data: dict) -> None:
        sub, rg, vm = _parse_event(event_data)
        assert sub == "aaa-bbb-ccc"
        assert rg == "rg-test"
        assert vm == "vm-web-01"

    def test_missing_resource_uri_raises(self) -> None:
        with pytest.raises(ValueError, match="missing 'resourceUri'"):
            _parse_event({})

    def test_malformed_uri_raises(self) -> None:
        with pytest.raises(ValueError):
            _parse_event({"resourceUri": "/bad/uri"})


class TestHandleVmCreated:
    def _make_vm_details(self, *, admin: str = "administrator", tags: dict | None = None) -> dict:
        return {
            "admin_username": admin,
            "os_type": "Windows",
            "tags": tags or {},
            "private_ip": "10.0.1.10",
            "vm_id": RESOURCE_URI,
        }

    @patch("function_app.handlers.onboard.CyberArkClient")
    @patch("function_app.handlers.onboard.get_vm_details")
    def test_onboards_admin_user(
        self,
        mock_get_vm: MagicMock,
        mock_client_cls: MagicMock,
        selfhosted_config: Config,
        event_data: dict,
    ) -> None:
        mock_get_vm.return_value = self._make_vm_details(tags={"CyberArkSafe": "CorpSafe"})
        mock_client = MagicMock()
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        mock_client_cls.return_value = mock_client
        mock_client.account_exists.return_value = False
        mock_client.onboard_to_safe.return_value = "account-123"

        handle_vm_created(event_data, selfhosted_config)

        mock_client.onboard_to_safe.assert_called_once()
        args = mock_client.onboard_to_safe.call_args
        assert args.kwargs["username"] == "administrator" or args[1].get("username") == "administrator" \
               or args[0][0] == "administrator"

    @patch("function_app.handlers.onboard.CyberArkClient")
    @patch("function_app.handlers.onboard.get_vm_details")
    def test_onboards_extra_tag_usernames(
        self,
        mock_get_vm: MagicMock,
        mock_client_cls: MagicMock,
        selfhosted_config: Config,
        event_data: dict,
    ) -> None:
        mock_get_vm.return_value = self._make_vm_details(
            tags={"CyberArkUsernames": "svc_app1, svc_app2", "CyberArkSafe": "AppSafe"}
        )
        mock_client = MagicMock()
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        mock_client_cls.return_value = mock_client
        mock_client.account_exists.return_value = False
        mock_client.onboard_to_safe.return_value = "acct-id"

        handle_vm_created(event_data, selfhosted_config)

        # Should be called 3 times: administrator + svc_app1 + svc_app2
        assert mock_client.onboard_to_safe.call_count == 3

    @patch("function_app.handlers.onboard.CyberArkClient")
    @patch("function_app.handlers.onboard.get_vm_details")
    def test_fallback_to_pending_on_safe_failure(
        self,
        mock_get_vm: MagicMock,
        mock_client_cls: MagicMock,
        selfhosted_config: Config,
        event_data: dict,
    ) -> None:
        mock_get_vm.return_value = self._make_vm_details(
            tags={"CyberArkSafe": "MySafe"}
        )
        mock_client = MagicMock()
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        mock_client_cls.return_value = mock_client
        mock_client.account_exists.return_value = False
        mock_client.onboard_to_safe.side_effect = OnboardingError("Safe not found")

        handle_vm_created(event_data, selfhosted_config)

        mock_client.add_to_pending.assert_called_once()

    @patch("function_app.handlers.onboard.CyberArkClient")
    @patch("function_app.handlers.onboard.get_vm_details")
    def test_skips_existing_accounts(
        self,
        mock_get_vm: MagicMock,
        mock_client_cls: MagicMock,
        selfhosted_config: Config,
        event_data: dict,
    ) -> None:
        mock_get_vm.return_value = self._make_vm_details()
        mock_client = MagicMock()
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        mock_client_cls.return_value = mock_client
        mock_client.account_exists.return_value = True  # Already exists

        handle_vm_created(event_data, selfhosted_config)

        mock_client.onboard_to_safe.assert_not_called()
        mock_client.add_to_pending.assert_not_called()

    @patch("function_app.handlers.onboard.get_vm_details")
    def test_get_vm_failure_logs_and_returns(
        self,
        mock_get_vm: MagicMock,
        selfhosted_config: Config,
        event_data: dict,
    ) -> None:
        mock_get_vm.side_effect = Exception("Azure API unreachable")
        # Should not raise
        handle_vm_created(event_data, selfhosted_config)

    @patch("function_app.handlers.onboard.CyberArkClient")
    @patch("function_app.handlers.onboard.get_vm_details")
    def test_no_pending_tag_uses_pending_accounts(
        self,
        mock_get_vm: MagicMock,
        mock_client_cls: MagicMock,
        selfhosted_config: Config,
        event_data: dict,
    ) -> None:
        """When no CyberArkSafe tag, account goes to Pending Accounts."""
        mock_get_vm.return_value = self._make_vm_details(tags={})
        mock_client = MagicMock()
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        mock_client_cls.return_value = mock_client
        mock_client.account_exists.return_value = False

        handle_vm_created(event_data, selfhosted_config)

        # With no safe tag, fallback to pending
        mock_client.add_to_pending.assert_called_once()
        mock_client.onboard_to_safe.assert_not_called()
