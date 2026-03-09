# Architecture — CyberArk Cloud Onboarding

## Overview

This solution automates CyberArk PAM account onboarding and offboarding in response to
Azure virtual machine lifecycle events. It eliminates manual privilege account management
for Azure workloads while supporting both self-hosted CyberArk PVWA and CyberArk
Privilege Cloud (ISPSS).

---

## Flow Diagram

```mermaid
flowchart TD
    A([Azure VM Created / Deleted]) --> B[Azure Resource Manager]
    B --> C[Event Grid System Topic\n/subscriptions/...]
    C --> |ResourceWriteSuccess\nMicrosoft.Compute/virtualMachines| D[Function: cyberark_vm_created]
    C --> |ResourceDeleteSuccess\nMicrosoft.Compute/virtualMachines| E[Function: cyberark_vm_deleted]

    D --> F[Get VM Details\nazure_client.py]
    F --> G{Parse usernames}
    G --> |adminUsername| H[Generate Password\npassword_utils.py]
    G --> |CyberArkUsernames tag| H
    H --> I{CyberArkSafe tag?}
    I --> |Yes| J[Onboard to Safe\ncyberark_client.py]
    I --> |No| K[Add to Pending Accounts\ncyberark_client.py]
    J --> |Fails| K

    E --> L[Search accounts by VM name\ncyberark_client.py]
    L --> |Found| M[Delete each account]
    L --> |Not found| N[Log and continue ✓]

    D & E --> O[Azure Key Vault\nsecrets via MI]
    D & E --> P[App Configuration\nnon-secret settings]
    D --> |Private network| Q[(CyberArk PVWA / ISPSS)]
    E --> |Private network| Q
```

---

## Component Table

| Component | Type | Purpose |
|---|---|---|
| Azure Event Grid (System Topic) | PaaS | Delivers VM lifecycle events to Functions |
| Azure Function App (Premium EP1) | PaaS | Executes onboard/offboard logic |
| Azure Key Vault | PaaS | Stores CyberArk credentials (secrets) |
| Azure App Configuration | PaaS | Stores non-secret config (PVWA URL, platform IDs, etc.) |
| Azure Virtual Network | Networking | Private connectivity from Functions to CyberArk |
| System-Assigned Managed Identity | IAM | Zero-secret access to Key Vault + App Config |
| CyberArk PVWA / ISPSS | External | PAM vault — receives and manages privileged accounts |

---

## Configuration Reference

### Non-secret (Azure App Configuration or environment variables)

| Key | Values | Description |
|---|---|---|
| `DEPLOYMENT_TYPE` | `self-hosted` \| `ispss` | CyberArk deployment mode |
| `AUTH_METHOD` | `cyberark` \| `ldap` | Auth method (self-hosted only) |
| `PVWA_URL` | `https://pvwa.corp.com` | Base URL for self-hosted PVWA |
| `ISPSS_SUBDOMAIN` | `company` | Subdomain for ISPSS (Privilege Cloud) |
| `PENDING_ACCOUNTS_SAFE` | `PendingAccounts` | Safe for fallback pending accounts |
| `PLATFORM_ID` | `WinServerLocal` | Default CyberArk platform ID |

### Secrets (Azure Key Vault — accessed via Managed Identity)

| Secret name | Used when |
|---|---|
| `cyberark-username` | `DEPLOYMENT_TYPE=self-hosted` |
| `cyberark-password` | `DEPLOYMENT_TYPE=self-hosted` |
| `ispss-client-id` | `DEPLOYMENT_TYPE=ispss` |
| `ispss-client-secret` | `DEPLOYMENT_TYPE=ispss` |

### VM Tags (optional, per-VM override)

| Tag | Example | Effect |
|---|---|---|
| `CyberArkSafe` | `WebServerSafe` | Onboard to this safe (default: Pending Accounts) |
| `CyberArkUsernames` | `svc_iis,svc_backup` | Additional usernames to onboard (comma-separated) |
| `CyberArkPlatformId` | `WinServerLocal` | Override default platform ID for this VM |

---

## Deployment Steps

### Prerequisites

1. Azure CLI (`az`) installed and authenticated
2. Bicep CLI (`az bicep install`)
3. An existing VNet with two subnets:
   - Function App subnet (`/28` minimum, delegated to `Microsoft.Web/serverFarms`)
   - Private endpoint subnet
4. CyberArk PVWA reachable from the Function App subnet

### 1. Create Key Vault secrets

```bash
KV_NAME="cyberark-prod-kv"

# Self-hosted
az keyvault secret set --vault-name $KV_NAME --name cyberark-username --value "SVC_CyberArk_Azure"
az keyvault secret set --vault-name $KV_NAME --name cyberark-password --value "<password>"

# OR ISPSS
az keyvault secret set --vault-name $KV_NAME --name ispss-client-id --value "<client-id>"
az keyvault secret set --vault-name $KV_NAME --name ispss-client-secret --value "<client-secret>"
```

### 2. Edit parameters file

Copy `infra/parameters/prod.bicepparam` and update:
- `resourceGroupName`
- `vnetId` and `functionSubnetId`
- `pvwaUrl` or `ispssSubdomain`

### 3. Deploy infrastructure

```bash
az deployment sub create \
  --location eastus \
  --template-file infra/main.bicep \
  --parameters infra/parameters/prod.bicepparam
```

### 4. Deploy function code

```bash
FUNC_APP=$(az deployment sub show --name <deploy-name> \
  --query "properties.outputs.functionAppName.value" -o tsv)
RG=$(az deployment sub show --name <deploy-name> \
  --query "properties.outputs.resourceGroupName.value" -o tsv)

zip -r deploy.zip function_app/ host.json requirements.txt
az functionapp deployment source config-zip \
  --resource-group $RG --name $FUNC_APP --src deploy.zip
```

### 5. Configure GitHub Actions (CI/CD)

Set the following secrets in your GitHub repository:

| Secret | Value |
|---|---|
| `AZURE_CLIENT_ID` | App registration client ID (OIDC federated) |
| `AZURE_TENANT_ID` | Azure AD tenant ID |
| `AZURE_SUBSCRIPTION_ID` | Target subscription |

Create a federated credential on the app registration:
- Issuer: `https://token.actions.githubusercontent.com`
- Subject: `repo:<org>/<repo>:environment:prod` (or `ref:refs/heads/main`)

---

## Multi-Subscription Deployment

To cover multiple Azure subscriptions:

1. Deploy the entire stack once per subscription (one Event Grid System Topic per subscription).
2. All Function Apps can share a single Key Vault and App Configuration if network routing allows, or deploy isolated instances per subscription for strict blast-radius control.
3. The OIDC identity used by GitHub Actions must have **Contributor** on each subscription for Bicep deployment, plus **Role Assignment** permission on the Key Vault resource group.

```
Subscription A  →  Event Grid  →  Function App A  ──┐
Subscription B  →  Event Grid  →  Function App B  ──┤──►  CyberArk PVWA
Subscription C  →  Event Grid  →  Function App C  ──┘
```

Each Function App uses its own Managed Identity; all are granted **Key Vault Secrets User**
on the shared (or per-subscription) Key Vault.

---

## Security Notes

- **No secrets in code or configuration files.** All credentials are in Key Vault.
- **VNet integration** prevents Function App traffic from reaching the public internet for CyberArk calls.
- **Private endpoints** on Key Vault and App Configuration prevent public access to secrets.
- **Managed Identity** eliminates long-lived service principal secrets.
- **Passwords generated per-account** using cryptographically secure RNG (`secrets` module).
- **Logs never contain passwords.** The `_redact()` helper is used wherever secret values might appear.
- **RBAC** (not access policies) is used for Key Vault — more auditable and fine-grained.
