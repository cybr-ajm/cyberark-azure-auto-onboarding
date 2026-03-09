"""Unit tests for CyberArkClient."""
from __future__ import annotations

from unittest.mock import MagicMock, patch, PropertyMock
import pytest
import requests

from function_app.shared.config import Config
from function_app.shared.cyberark_client import CyberArkClient, _backoff
from function_app.shared.exceptions import (
    AccountNotFoundError,
    AuthenticationError,
    CyberArkError,
    OnboardingError,
)


def _make_response(status_code: int = 200, json_data: dict | None = None, text: str = "") -> MagicMock:
    resp = MagicMock(spec=requests.Response)
    resp.status_code = status_code
    resp.ok = status_code < 400
    resp.json.return_value = json_data or {}
    resp.text = text
    return resp


# ── Authentication tests ────────────────────────────────────────────────────────

class TestSelfHostedAuth:
    def test_authenticate_selfhosted_success(self, selfhosted_config: Config) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = MagicMock()
        session.request.return_value = _make_response(200, text='"my-session-token"')

        client = CyberArkClient(selfhosted_config, session=session)
        client.authenticate()

        assert client._token == "my-session-token"
        assert client._authenticated is True
        session.headers.update.assert_called()

    def test_authenticate_selfhosted_empty_token_raises(self, selfhosted_config: Config) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        response = _make_response(200, text='""')
        response.text = '""'
        session.request.return_value = response

        client = CyberArkClient(selfhosted_config, session=session)
        with pytest.raises(AuthenticationError, match="Empty token"):
            client.authenticate()

    def test_authenticate_401_raises_auth_error(self, selfhosted_config: Config) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.request.return_value = _make_response(401, text="Unauthorized")

        client = CyberArkClient(selfhosted_config, session=session)
        with pytest.raises(AuthenticationError):
            client.authenticate()


class TestIspssAuth:
    def test_authenticate_ispss_success(self, ispss_config: Config) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.request.return_value = _make_response(
            200, json_data={"access_token": "bearer-abc123", "token_type": "Bearer"}
        )

        client = CyberArkClient(ispss_config, session=session)
        client.authenticate()

        assert client._token == "bearer-abc123"

    def test_authenticate_ispss_missing_token_raises(self, ispss_config: Config) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.request.return_value = _make_response(200, json_data={"error": "invalid_client"})

        client = CyberArkClient(ispss_config, session=session)
        with pytest.raises(AuthenticationError, match="No access_token"):
            client.authenticate()


# ── Account existence ───────────────────────────────────────────────────────────

class TestAccountExists:
    def test_account_found(self, selfhosted_config: Config) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.request.return_value = _make_response(
            200,
            json_data={"value": [{"id": "123", "userName": "administrator", "address": "10.0.0.5"}]},
        )
        client = CyberArkClient(selfhosted_config, session=session)
        client._authenticated = True
        assert client.account_exists("administrator", "10.0.0.5") is True

    def test_account_not_found(self, selfhosted_config: Config) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.request.return_value = _make_response(200, json_data={"value": []})
        client = CyberArkClient(selfhosted_config, session=session)
        client._authenticated = True
        assert client.account_exists("nobody", "10.0.0.99") is False

    def test_get_account_id_exact_match(self, selfhosted_config: Config) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.request.return_value = _make_response(
            200,
            json_data={"value": [{"id": "999", "userName": "Administrator", "address": "10.0.0.5"}]},
        )
        client = CyberArkClient(selfhosted_config, session=session)
        client._authenticated = True
        account_id = client.get_account_id("Administrator", "10.0.0.5")
        assert account_id == "999"

    def test_get_account_id_not_found_raises(self, selfhosted_config: Config) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.request.return_value = _make_response(200, json_data={"value": []})
        client = CyberArkClient(selfhosted_config, session=session)
        client._authenticated = True
        with pytest.raises(AccountNotFoundError):
            client.get_account_id("nobody", "10.0.0.99")


# ── Onboarding ──────────────────────────────────────────────────────────────────

class TestOnboardToSafe:
    def test_onboard_success(self, selfhosted_config: Config) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.request.return_value = _make_response(201, json_data={"id": "555"})
        client = CyberArkClient(selfhosted_config, session=session)
        client._authenticated = True

        account_id = client.onboard_to_safe("admin", "10.0.0.5", "P@ssword1!", "MySafe")
        assert account_id == "555"

    def test_onboard_no_id_in_response_raises(self, selfhosted_config: Config) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.request.return_value = _make_response(201, json_data={})
        client = CyberArkClient(selfhosted_config, session=session)
        client._authenticated = True

        with pytest.raises(OnboardingError, match="no account ID returned"):
            client.onboard_to_safe("admin", "10.0.0.5", "P@ssword1!", "MySafe")

    def test_onboard_conflict_raises_onboarding_error(self, selfhosted_config: Config) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.request.return_value = _make_response(409, text="Account already exists")
        client = CyberArkClient(selfhosted_config, session=session)
        client._authenticated = True

        with pytest.raises(OnboardingError):
            client.onboard_to_safe("admin", "10.0.0.5", "P@ssword1!", "MySafe")


# ── Pending Accounts ────────────────────────────────────────────────────────────

class TestAddToPending:
    def test_add_to_pending_success(self, selfhosted_config: Config) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.request.return_value = _make_response(200)
        client = CyberArkClient(selfhosted_config, session=session)
        client._authenticated = True
        # Should not raise
        client.add_to_pending("admin", "10.0.0.5")


# ── Delete ──────────────────────────────────────────────────────────────────────

class TestDeleteAccount:
    def test_delete_success(self, selfhosted_config: Config) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.request.return_value = _make_response(204)
        client = CyberArkClient(selfhosted_config, session=session)
        client._authenticated = True
        # Should not raise
        client.delete_account("123")

    def test_delete_404_raises_account_not_found(self, selfhosted_config: Config) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.request.return_value = _make_response(404, text="Not found")
        client = CyberArkClient(selfhosted_config, session=session)
        client._authenticated = True
        with pytest.raises(AccountNotFoundError):
            client.delete_account("999")


# ── Retry logic ─────────────────────────────────────────────────────────────────

class TestRetryLogic:
    def test_retries_on_429_then_succeeds(self, selfhosted_config: Config) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        rate_limited = _make_response(429)
        success = _make_response(200, json_data={"value": []})
        session.request.side_effect = [rate_limited, rate_limited, success]

        client = CyberArkClient(selfhosted_config, session=session)
        client._authenticated = True

        with patch("function_app.shared.cyberark_client.time.sleep"):
            result = client._request("GET", "https://pvwa.test.local/passwordvault/api/Accounts")
        assert result.status_code == 200

    def test_raises_after_max_retries(self, selfhosted_config: Config) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.request.return_value = _make_response(503, text="Service Unavailable")

        client = CyberArkClient(selfhosted_config, session=session)
        client._authenticated = True

        with patch("function_app.shared.cyberark_client.time.sleep"):
            with pytest.raises(CyberArkError):
                client._request("GET", "https://pvwa.test.local/passwordvault/api/Accounts")


# ── Backoff ─────────────────────────────────────────────────────────────────────

class TestBackoff:
    def test_backoff_returns_non_negative(self) -> None:
        for attempt in range(5):
            delay = _backoff(attempt)
            assert delay >= 0

    def test_backoff_capped_at_60(self) -> None:
        for attempt in range(20):
            delay = _backoff(attempt)
            assert delay <= 60.0


# ── Context manager ─────────────────────────────────────────────────────────────

class TestContextManager:
    def test_context_manager_calls_logoff(self, selfhosted_config: Config) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        # Auth returns token, logoff returns 200
        session.request.side_effect = [
            _make_response(200, text='"token123"'),
            _make_response(200),
        ]
        with CyberArkClient(selfhosted_config, session=session) as client:
            assert client._authenticated is True
        assert client._authenticated is False

    def test_context_manager_logoff_error_suppressed(self, selfhosted_config: Config) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.request.side_effect = [
            _make_response(200, text='"token123"'),
            Exception("logoff failed"),
        ]
        # Should not raise even if logoff fails
        with CyberArkClient(selfhosted_config, session=session):
            pass
