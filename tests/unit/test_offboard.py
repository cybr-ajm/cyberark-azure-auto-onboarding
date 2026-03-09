"""Unit tests for the offboard handler."""
from __future__ import annotations

from unittest.mock import MagicMock, patch, call
import pytest

from function_app.handlers.offboard import (
    _parse_event,
    _search_accounts_by_address,
    handle_vm_deleted,
)
from function_app.shared.config import Config
from function_app.shared.cyberark_client import CyberArkClient
from function_app.shared.exceptions import AccountNotFoundError, CyberArkError


RESOURCE_URI = (
    "/subscriptions/aaa-bbb-ccc"
    "/resourceGroups/rg-test"
    "/providers/Microsoft.Compute/virtualMachines/vm-db-01"
)


@pytest.fixture
def delete_event_data() -> dict:
    return {"resourceUri": RESOURCE_URI}


class TestParseEvent:
    def test_parses_correctly(self, delete_event_data: dict) -> None:
        sub, rg, vm = _parse_event(delete_event_data)
        assert sub == "aaa-bbb-ccc"
        assert rg == "rg-test"
        assert vm == "vm-db-01"

    def test_missing_uri_raises(self) -> None:
        with pytest.raises(ValueError, match="missing 'resourceUri'"):
            _parse_event({})


class TestHandleVmDeleted:
    @patch("function_app.handlers.offboard.CyberArkClient")
    @patch("function_app.handlers.offboard._search_accounts_by_address")
    def test_deletes_found_accounts(
        self,
        mock_search: MagicMock,
        mock_client_cls: MagicMock,
        selfhosted_config: Config,
        delete_event_data: dict,
    ) -> None:
        mock_search.return_value = [("acct-1", "administrator"), ("acct-2", "svc_app")]
        mock_client = MagicMock()
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        mock_client_cls.return_value = mock_client

        handle_vm_deleted(delete_event_data, selfhosted_config)

        assert mock_client.delete_account.call_count == 2

    @patch("function_app.handlers.offboard.CyberArkClient")
    @patch("function_app.handlers.offboard._search_accounts_by_address")
    def test_no_accounts_found_no_error(
        self,
        mock_search: MagicMock,
        mock_client_cls: MagicMock,
        selfhosted_config: Config,
        delete_event_data: dict,
    ) -> None:
        mock_search.return_value = []
        mock_client = MagicMock()
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        mock_client_cls.return_value = mock_client

        # Should not raise
        handle_vm_deleted(delete_event_data, selfhosted_config)
        mock_client.delete_account.assert_not_called()

    @patch("function_app.handlers.offboard.CyberArkClient")
    @patch("function_app.handlers.offboard._search_accounts_by_address")
    def test_account_not_found_during_delete_is_ignored(
        self,
        mock_search: MagicMock,
        mock_client_cls: MagicMock,
        selfhosted_config: Config,
        delete_event_data: dict,
    ) -> None:
        mock_search.return_value = [("gone-id", "administrator")]
        mock_client = MagicMock()
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        mock_client_cls.return_value = mock_client
        mock_client.delete_account.side_effect = AccountNotFoundError("Already gone")

        # Should NOT raise
        handle_vm_deleted(delete_event_data, selfhosted_config)

    @patch("function_app.handlers.offboard.CyberArkClient")
    @patch("function_app.handlers.offboard._search_accounts_by_address")
    def test_delete_cyberark_error_logged_not_raised(
        self,
        mock_search: MagicMock,
        mock_client_cls: MagicMock,
        selfhosted_config: Config,
        delete_event_data: dict,
    ) -> None:
        mock_search.return_value = [("bad-id", "administrator")]
        mock_client = MagicMock()
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        mock_client_cls.return_value = mock_client
        mock_client.delete_account.side_effect = CyberArkError("Internal error", 500)

        # Should NOT raise — errors are logged, not re-raised
        handle_vm_deleted(delete_event_data, selfhosted_config)


class TestSearchAccountsByAddress:
    def test_returns_accounts(self, selfhosted_config: Config) -> None:
        import requests as req

        mock_client = MagicMock(spec=CyberArkClient)
        mock_client._config = selfhosted_config
        response = MagicMock()
        response.json.return_value = {
            "value": [
                {"id": "100", "userName": "administrator"},
                {"id": "101", "userName": "svc_app"},
            ]
        }
        mock_client._request.return_value = response

        results = _search_accounts_by_address(mock_client, "10.0.0.1")
        assert results == [("100", "administrator"), ("101", "svc_app")]

    def test_returns_empty_on_not_found(self, selfhosted_config: Config) -> None:
        mock_client = MagicMock(spec=CyberArkClient)
        mock_client._config = selfhosted_config
        mock_client._request.side_effect = AccountNotFoundError("No accounts")

        results = _search_accounts_by_address(mock_client, "10.0.0.99")
        assert results == []

    def test_returns_empty_on_exception(self, selfhosted_config: Config) -> None:
        mock_client = MagicMock(spec=CyberArkClient)
        mock_client._config = selfhosted_config
        mock_client._request.side_effect = Exception("Connection error")

        results = _search_accounts_by_address(mock_client, "10.0.0.99")
        assert results == []
