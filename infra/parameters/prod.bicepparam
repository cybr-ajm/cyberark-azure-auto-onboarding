// prod.bicepparam — Production environment parameters
using '../main.bicep'

param resourceGroupName = 'rg-cyberark-onboarding-prod'
param location = 'eastus'
param environment = 'prod'
param prefix = 'cyberark'

// VNet/subnet — replace with actual resource IDs from your production environment
param vnetId = '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-networking-prod/providers/Microsoft.Network/virtualNetworks/vnet-prod'
param functionSubnetId = '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-networking-prod/providers/Microsoft.Network/virtualNetworks/vnet-prod/subnets/snet-functions'
param privateEndpointSubnetId = '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-networking-prod/providers/Microsoft.Network/virtualNetworks/vnet-prod/subnets/snet-private-endpoints'

// CyberArk config — PVWA URL is a non-secret setting
param deploymentType = 'self-hosted'
param authMethod = 'cyberark'
param pvwaUrl = 'https://pvwa.corp.example.com'
param ispssSubdomain = ''
param pendingAccountsSafe = 'PendingAccounts'
param platformId = 'WinServerLocal'

param tags = {
  Environment: 'prod'
  ManagedBy: 'Bicep'
  Application: 'cyberark-cloud-onboarding'
  CostCenter: 'IT-Security'
}
