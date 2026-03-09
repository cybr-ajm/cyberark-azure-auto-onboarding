# cyberark-cloud-onboarding

> Event-driven CyberArk PAM account onboarding for Azure VMs.

When an Azure VM is **created**, its privileged accounts are automatically onboarded into CyberArk.  
When a VM is **deleted**, its accounts are removed. Zero manual steps. Zero hardcoded credentials.

---

## How It Works

```
Azure VM created/deleted
        │
        ▼
  Azure Event Grid
        │
        ▼
  Azure Function App  ──── Key Vault (secrets) ────► CyberArk PVWA / ISPSS
  (Python 3.11, EP1)  ──── App Config (settings)
        │
        ▼
  Accounts onboarded / offboarded
```

1. Event Grid delivers `Microsoft.Resources.ResourceWriteSuccess` (create) or `ResourceDeleteSuccess` (delete) for `Microsoft.Compute/virtualMachines`.
2. The Function App reads config from Azure App Configuration and secrets from Key Vault via Managed Identity.
3. On create: VM's `adminUsername` (and any `CyberArkUsernames` tagged accounts) are onboarded with a generated random password.
4. On delete: Accounts for the VM address are found and deleted from CyberArk.

---

## Quick Start

### Local Development

```bash
# Clone and set up
git clone <this-repo>
cd cyberark-cloud-onboarding
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

# Configure local settings (never commit this file)
cp local.settings.json.example local.settings.json
# Edit local.settings.json with your Key Vault URL and settings

# Run tests
pytest tests/unit/ -v

# Run lint + type checks
ruff check function_app/ tests/
mypy function_app/
```

### Deploy to Azure

See [docs/architecture.md](docs/architecture.md#deployment-steps) for full deployment instructions.

```bash
# One-command infrastructure deploy
az deployment sub create \
  --location eastus \
  --template-file infra/main.bicep \
  --parameters infra/parameters/prod.bicepparam
```

---

## VM Tags Reference

Control onboarding behaviour with tags on each VM:

| Tag | Example | Effect |
|---|---|---|
| `CyberArkSafe` | `WebServerSafe` | Onboard to this safe |
| `CyberArkUsernames` | `svc_iis,svc_backup` | Extra usernames to onboard |
| `CyberArkPlatformId` | `WinServerLocal` | Override default platform ID |

If `CyberArkSafe` is absent or onboarding to the safe fails, the account falls back to the
configured **Pending Accounts** safe for manual review.

---

## Configuration

| Setting | Source | Description |
|---|---|---|
| `DEPLOYMENT_TYPE` | App Config / env | `self-hosted` or `ispss` |
| `PVWA_URL` | App Config / env | Self-hosted PVWA base URL |
| `ISPSS_SUBDOMAIN` | App Config / env | ISPSS tenant subdomain |
| `AUTH_METHOD` | App Config / env | `cyberark` or `ldap` |
| `PENDING_ACCOUNTS_SAFE` | App Config / env | Fallback safe name |
| `PLATFORM_ID` | App Config / env | Default CyberArk platform |
| `cyberark-username` | Key Vault | Service account username |
| `cyberark-password` | Key Vault | Service account password |
| `ispss-client-id` | Key Vault | OAuth2 client ID |
| `ispss-client-secret` | Key Vault | OAuth2 client secret |

---

## Project Structure

```
cyberark-cloud-onboarding/
├── .github/workflows/       # CI (ruff + mypy + pytest) and deploy (OIDC)
├── function_app/
│   ├── function_app.py      # Azure Functions v2 entry point + Event Grid triggers
│   ├── handlers/
│   │   ├── onboard.py       # VM creation logic
│   │   └── offboard.py      # VM deletion logic
│   └── shared/
│       ├── config.py        # Config loader (App Config + Key Vault)
│       ├── cyberark_client.py  # CyberArk REST API client
│       ├── azure_client.py  # Azure VM details retrieval
│       ├── password_utils.py   # Cryptographic password generation
│       └── exceptions.py    # Typed exception hierarchy
├── infra/                   # Bicep templates (Function App, KV, App Config, Event Grid)
├── tests/unit/              # pytest unit tests (mocked)
├── tests/integration/       # Integration test guide
└── docs/architecture.md     # Mermaid diagrams, deployment guide
```

---

## Security

- ✅ No secrets in code or committed files
- ✅ Managed Identity for Key Vault + App Configuration access
- ✅ VNet integration — CyberArk traffic never leaves the private network
- ✅ Private endpoints on Key Vault and App Configuration
- ✅ RBAC (not legacy access policies) on Key Vault
- ✅ Passwords generated with Python `secrets` (CSPRNG), min 20 chars
- ✅ Passwords never appear in logs
- ✅ GitHub Actions uses OIDC federation — no stored Azure credentials

---

## Contributing

1. Fork → branch → PR against `main`
2. CI must pass (ruff + mypy + pytest)
3. All new code requires tests
4. Never commit `local.settings.json` or any file containing credentials

---

## License

MIT — see LICENSE file.
