// dev.bicepparam — Development environment parameters
using '../main.bicep'

param resourceGroupName = 'rg-cyberark-onboarding-dev'
param location = 'eastus'
param environment = 'dev'
param prefix = 'cyberark'

// VNet/subnet — replace with actual resource IDs from your dev environment
param vnetId = '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-networking-dev/providers/Microsoft.Network/virtualNetworks/vnet-dev'
param functionSubnetId = '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-networking-dev/providers/Microsoft.Network/virtualNetworks/vnet-dev/subnets/snet-functions'
param privateEndpointSubnetId = '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-networking-dev/providers/Microsoft.Network/virtualNetworks/vnet-dev/subnets/snet-private-endpoints'

// CyberArk config
param deploymentType = 'self-hosted'
param authMethod = 'cyberark'
param pvwaUrl = 'https://pvwa-dev.corp.example.com'
param ispssSubdomain = ''
param pendingAccountsSafe = 'PendingAccounts'
param platformId = 'WinServerLocal'

param tags = {
  Environment: 'dev'
  ManagedBy: 'Bicep'
  Application: 'cyberark-cloud-onboarding'
  CostCenter: 'IT-Security'
}
