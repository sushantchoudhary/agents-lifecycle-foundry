// infra/modules/container-registry.bicep
// Provisions the shared Azure Container Registry used by all environments.
// Hosted agent images are pushed here during CI and pulled by Foundry at runtime.

@description('ACR name (globally unique, alphanumeric only, max 50 chars)')
param name string

@description('Azure region')
param location string

@description('Resource tags')
param tags object = {}

// ── ACR resource ──────────────────────────────────────────────────────────────

resource acr 'Microsoft.ContainerRegistry/registries@2023-11-01-preview' = {
  name: name
  location: location
  tags: tags
  sku: {
    name: 'Standard'   // Standard: geo-replication available; upgrade to Premium for prod if needed
  }
  properties: {
    adminUserEnabled: false   // Use managed identity + OIDC; never admin credentials
    publicNetworkAccess: 'Enabled'
    zoneRedundancy: 'Disabled'
    anonymousPullEnabled: false
    policies: {
      retentionPolicy: {
        status: 'enabled'
        days: 30   // Auto-delete untagged manifests after 30 days
      }
      trustPolicy: {
        status: 'disabled'
        type: 'Notary'
      }
    }
  }
}

// ── Diagnostic settings — forward ACR logs to Log Analytics ──────────────────
// Uncomment and supply logAnalyticsWorkspaceId once the workspace is provisioned.
//
// resource acrDiagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
//   name: 'diag-${name}'
//   scope: acr
//   properties: {
//     workspaceId: logAnalyticsWorkspaceId
//     logs: [
//       { category: 'ContainerRegistryRepositoryEvents', enabled: true }
//       { category: 'ContainerRegistryLoginEvents', enabled: true }
//     ]
//     metrics: [
//       { category: 'AllMetrics', enabled: true }
//     ]
//   }
// }

// ── Outputs ───────────────────────────────────────────────────────────────────

output acrResourceId string = acr.id
output acrLoginServer string = acr.properties.loginServer
output acrName string = acr.name
