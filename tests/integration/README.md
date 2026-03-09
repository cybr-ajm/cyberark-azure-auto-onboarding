# Integration Tests

Integration tests require a live CyberArk PVWA or ISPSS instance and live Azure connectivity.

## Prerequisites

- A running CyberArk PVWA instance (self-hosted) or ISPSS tenant
- Azure subscription with at least one VM
- `az login` authenticated to the correct subscription
- The following environment variables set:

```bash
# Common
export AZURE_KEYVAULT_URL="https://your-kv.vault.azure.net"
export AZURE_APPCONFIG_ENDPOINT="https://your-appconfig.azconfig.io"

# Self-hosted
export DEPLOYMENT_TYPE="self-hosted"
export PVWA_URL="https://pvwa.corp.example.com"
export AUTH_METHOD="cyberark"

# OR for ISPSS
export DEPLOYMENT_TYPE="ispss"
export ISPSS_SUBDOMAIN="yourcompany"
```

Secrets (`cyberark-username`, `cyberark-password`, `ispss-client-id`, `ispss-client-secret`)
must be present in the Key Vault referenced by `AZURE_KEYVAULT_URL`.

## Running

```bash
pytest tests/integration/ -v --timeout=60
```

## Test Scope

Integration tests should cover:

1. **Auth round-trip** — authenticate, verify token, logoff
2. **Account lifecycle** — onboard a test account, verify existence, delete it
3. **Pending fallback** — onboard to a non-existent safe, verify pending account created
4. **Event simulation** — construct a synthetic Event Grid payload and invoke handlers end-to-end

## Notes

- Use a dedicated test Safe (e.g. `IntegrationTestSafe`) to avoid polluting production
- Clean up all accounts created by tests in teardown
- Never commit real credentials or event payloads containing real subscription IDs
