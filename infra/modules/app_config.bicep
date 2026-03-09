// modules/app_config.bicep — Azure App Configuration store (non-secret settings)
@description('Azure region.')
param location string

@description('Resource naming prefix.')
param prefix string

@description('Environment label.')
param environment string

@description('CyberArk deployment type.')
@allowed(['self-hosted', 'ispss'])
param deploymentType string

@description('Self-hosted PVWA URL.')
param pvwaUrl string = ''

@description('ISPSS subdomain.')
param ispssSubdomain string = ''

@description('Auth method for self-hosted.')
@allowed(['cyberark', 'ldap'])
param authMethod string = 'cyberark'

@description('Pending accounts safe name.')
param pendingAccountsSafe string = 'PendingAccounts'

@description('Default platform ID.')
param platformId string = 'WinServerLocal'

@description('Resource tags.')
param tags object

var appConfigName = '${prefix}-${environment}-appconfig'

resource appConfiguration 'Microsoft.AppConfiguration/configurationStores@2023-03-01' = {
  name: appConfigName
  location: location
  tags: tags
  sku: {
    name: 'standard'
  }
  properties: {
    publicNetworkAccess: 'Disabled'
    disableLocalAuth: false               // Allow both AAD and connection-string auth
  }
}

// ── Key-Value settings ─────────────────────────────────────────────────────────
resource kvDeploymentType 'Microsoft.AppConfiguration/configurationStores/keyValues@2023-03-01' = {
  parent: appConfiguration
  name: 'DEPLOYMENT_TYPE'
  properties: {
    value: deploymentType
    contentType: 'text/plain'
    tags: {}
  }
}

resource kvAuthMethod 'Microsoft.AppConfiguration/configurationStores/keyValues@2023-03-01' = {
  parent: appConfiguration
  name: 'AUTH_METHOD'
  properties: {
    value: authMethod
    contentType: 'text/plain'
    tags: {}
  }
}

resource kvPvwaUrl 'Microsoft.AppConfiguration/configurationStores/keyValues@2023-03-01' = if (!empty(pvwaUrl)) {
  parent: appConfiguration
  name: 'PVWA_URL'
  properties: {
    value: pvwaUrl
    contentType: 'text/plain'
    tags: {}
  }
}

resource kvIspssSubdomain 'Microsoft.AppConfiguration/configurationStores/keyValues@2023-03-01' = if (!empty(ispssSubdomain)) {
  parent: appConfiguration
  name: 'ISPSS_SUBDOMAIN'
  properties: {
    value: ispssSubdomain
    contentType: 'text/plain'
    tags: {}
  }
}

resource kvPendingAccountsSafe 'Microsoft.AppConfiguration/configurationStores/keyValues@2023-03-01' = {
  parent: appConfiguration
  name: 'PENDING_ACCOUNTS_SAFE'
  properties: {
    value: pendingAccountsSafe
    contentType: 'text/plain'
    tags: {}
  }
}

resource kvPlatformId 'Microsoft.AppConfiguration/configurationStores/keyValues@2023-03-01' = {
  parent: appConfiguration
  name: 'PLATFORM_ID'
  properties: {
    value: platformId
    contentType: 'text/plain'
    tags: {}
  }
}

output endpoint string = appConfiguration.properties.endpoint
output appConfigName string = appConfiguration.name
output appConfigId string = appConfiguration.id
