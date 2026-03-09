// main.bicep — CyberArk Cloud Onboarding — top-level orchestration
// Deploy with: az deployment sub create --location eastus --template-file infra/main.bicep --parameters infra/parameters/prod.bicepparam
targetScope = 'subscription'

@description('Name of the resource group to create/use.')
param resourceGroupName string

@description('Azure region for all resources.')
param location string = deployment().location

@description('Environment tag (dev | staging | prod).')
@allowed(['dev', 'staging', 'prod'])
param environment string = 'prod'

@description('Short prefix for resource naming (max 8 chars, lowercase alphanumeric).')
@maxLength(8)
param prefix string = 'cyberark'

@description('VNet resource ID to integrate the Function App with.')
param vnetId string

@description('Subnet resource ID for Function App VNet integration (must be /28 or larger, delegated to Microsoft.Web/serverFarms).')
param functionSubnetId string

@description('Subnet resource ID for private endpoints (optional).')
param privateEndpointSubnetId string = ''

@description('CyberArk deployment type.')
@allowed(['self-hosted', 'ispss'])
param deploymentType string = 'self-hosted'

@description('Self-hosted PVWA URL (required when deploymentType=self-hosted).')
param pvwaUrl string = ''

@description('ISPSS subdomain (required when deploymentType=ispss).')
param ispssSubdomain string = ''

@description('CyberArk auth method for self-hosted.')
@allowed(['cyberark', 'ldap'])
param authMethod string = 'cyberark'

@description('Default pending accounts safe name.')
param pendingAccountsSafe string = 'PendingAccounts'

@description('Default CyberArk Platform ID.')
param platformId string = 'WinServerLocal'

@description('Tags applied to all resources.')
param tags object = {
  Environment: environment
  ManagedBy: 'Bicep'
  Application: 'cyberark-cloud-onboarding'
}

// ── Resource Group ─────────────────────────────────────────────────────────────
resource rg 'Microsoft.Resources/resourceGroups@2023-07-01' = {
  name: resourceGroupName
  location: location
  tags: tags
}

// ── Modules ────────────────────────────────────────────────────────────────────
module keyVault 'modules/keyvault.bicep' = {
  name: 'keyvault'
  scope: rg
  params: {
    location: location
    prefix: prefix
    environment: environment
    tags: tags
  }
}

module appConfig 'modules/app_config.bicep' = {
  name: 'app-config'
  scope: rg
  params: {
    location: location
    prefix: prefix
    environment: environment
    deploymentType: deploymentType
    pvwaUrl: pvwaUrl
    ispssSubdomain: ispssSubdomain
    authMethod: authMethod
    pendingAccountsSafe: pendingAccountsSafe
    platformId: platformId
    tags: tags
  }
}

module functionApp 'modules/function_app.bicep' = {
  name: 'function-app'
  scope: rg
  params: {
    location: location
    prefix: prefix
    environment: environment
    functionSubnetId: functionSubnetId
    keyVaultName: keyVault.outputs.keyVaultName
    appConfigEndpoint: appConfig.outputs.endpoint
    tags: tags
  }
}

// Grant the Function App managed identity access to Key Vault secrets
module keyVaultRbac 'modules/keyvault.bicep' = {
  name: 'keyvault-rbac'
  scope: rg
  params: {
    location: location
    prefix: prefix
    environment: environment
    tags: tags
    functionPrincipalId: functionApp.outputs.principalId
  }
  dependsOn: [keyVault, functionApp]
}

module eventGrid 'modules/event_grid.bicep' = {
  name: 'event-grid'
  scope: rg
  params: {
    location: location
    prefix: prefix
    environment: environment
    functionAppId: functionApp.outputs.functionAppId
    functionAppName: functionApp.outputs.functionAppName
    subscriptionId: subscription().subscriptionId
    tags: tags
  }
  dependsOn: [functionApp]
}

// ── Outputs ────────────────────────────────────────────────────────────────────
output functionAppName string = functionApp.outputs.functionAppName
output keyVaultName string = keyVault.outputs.keyVaultName
output appConfigEndpoint string = appConfig.outputs.endpoint
output resourceGroupName string = rg.name
