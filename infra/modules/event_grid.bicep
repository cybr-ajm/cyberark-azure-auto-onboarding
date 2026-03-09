// modules/event_grid.bicep — Event Grid subscriptions for VM lifecycle events
@description('Azure region.')
param location string

@description('Resource naming prefix.')
param prefix string

@description('Environment label.')
param environment string

@description('Resource ID of the Function App to deliver events to.')
param functionAppId string

@description('Name of the Function App.')
param functionAppName string

@description('Azure subscription ID to monitor for VM events.')
param subscriptionId string

@description('Resource tags.')
param tags object

// ── System topic on the subscription ──────────────────────────────────────────
// NOTE: System topics scoped to a subscription are deployed at the subscription scope.
// This module is deployed at the resource-group scope, so we use an existing or
// create a system topic within the resource group scope for demonstration.
// In production, deploy the system topic at subscription scope separately if needed.

var systemTopicName = '${prefix}-${environment}-vm-events'

resource systemTopic 'Microsoft.EventGrid/systemTopics@2023-06-01-preview' = {
  name: systemTopicName
  location: 'global'           // Subscription-scope topics use 'global'
  tags: tags
  properties: {
    source: '/subscriptions/${subscriptionId}'
    topicType: 'Microsoft.Resources.Subscriptions'
  }
}

// ── Event subscription: VM Created ────────────────────────────────────────────
resource vmCreatedSubscription 'Microsoft.EventGrid/systemTopics/eventSubscriptions@2023-06-01-preview' = {
  parent: systemTopic
  name: '${prefix}-${environment}-vm-created'
  properties: {
    destination: {
      endpointType: 'AzureFunction'
      properties: {
        resourceId: '${functionAppId}/functions/cyberark_vm_created'
        maxEventsPerBatch: 1
        preferredBatchSizeInKilobytes: 64
      }
    }
    filter: {
      includedEventTypes: [
        'Microsoft.Resources.ResourceWriteSuccess'
      ]
      advancedFilters: [
        {
          operatorType: 'StringContains'
          key: 'data.resourceUri'
          values: [
            'Microsoft.Compute/virtualMachines'
          ]
        }
      ]
    }
    eventDeliverySchema: 'EventGridSchema'
    retryPolicy: {
      maxDeliveryAttempts: 30
      eventTimeToLiveInMinutes: 1440      // 24 hours
    }
    deadLetterDestination: null
  }
}

// ── Event subscription: VM Deleted ────────────────────────────────────────────
resource vmDeletedSubscription 'Microsoft.EventGrid/systemTopics/eventSubscriptions@2023-06-01-preview' = {
  parent: systemTopic
  name: '${prefix}-${environment}-vm-deleted'
  properties: {
    destination: {
      endpointType: 'AzureFunction'
      properties: {
        resourceId: '${functionAppId}/functions/cyberark_vm_deleted'
        maxEventsPerBatch: 1
        preferredBatchSizeInKilobytes: 64
      }
    }
    filter: {
      includedEventTypes: [
        'Microsoft.Resources.ResourceDeleteSuccess'
      ]
      advancedFilters: [
        {
          operatorType: 'StringContains'
          key: 'data.resourceUri'
          values: [
            'Microsoft.Compute/virtualMachines'
          ]
        }
      ]
    }
    eventDeliverySchema: 'EventGridSchema'
    retryPolicy: {
      maxDeliveryAttempts: 30
      eventTimeToLiveInMinutes: 1440
    }
    deadLetterDestination: null
  }
}

output systemTopicName string = systemTopic.name
output vmCreatedSubscriptionName string = vmCreatedSubscription.name
output vmDeletedSubscriptionName string = vmDeletedSubscription.name
