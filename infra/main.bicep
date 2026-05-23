// infra/main.bicep
// Top-level infrastructure entry point.
// Deploys:
//   - Three Microsoft Foundry projects (dev / test / prod)
//   - Azure Container Registry (for hosted agent images)
//   - Managed identity for CI/CD with scoped RBAC per environment
//
// Deploy with:
//   azd up
// Or manually:
//   az deployment sub create \
//     --location australiaeast \
//     --template-file infra/main.bicep \
//     --parameters @infra/main.parameters.json

targetScope = 'subscription'

// ── Parameters ────────────────────────────────────────────────────────────────

@description('Azure region for all resources')
param location string = 'australiaeast'

@description('Base name for all resources (lowercase alphanumeric, max 12 chars)')
@maxLength(12)
param baseName string = 'foundryagent'

@description('Azure OpenAI model to deploy in each Foundry project')
param modelName string = 'gpt-4o'

@description('Model version')
param modelVersion string = '2024-08-06'

@description('Model capacity (TPM thousands)')
param modelCapacity int = 50

@description('Tags applied to all resources')
param tags object = {
  project: 'foundry-agents-lifecycle'
  managedBy: 'bicep'
}

// ── Resource groups ────────────────────────────────────────────────────────────

resource rgDev 'Microsoft.Resources/resourceGroups@2023-07-01' = {
  name: 'rg-${baseName}-dev'
  location: location
  tags: union(tags, { environment: 'dev' })
}

resource rgTest 'Microsoft.Resources/resourceGroups@2023-07-01' = {
  name: 'rg-${baseName}-test'
  location: location
  tags: union(tags, { environment: 'test' })
}

resource rgProd 'Microsoft.Resources/resourceGroups@2023-07-01' = {
  name: 'rg-${baseName}-prod'
  location: location
  tags: union(tags, { environment: 'prod' })
}

resource rgShared 'Microsoft.Resources/resourceGroups@2023-07-01' = {
  name: 'rg-${baseName}-shared'
  location: location
  tags: union(tags, { environment: 'shared' })
}

// ── Shared: Azure Container Registry ─────────────────────────────────────────

module acr 'modules/container-registry.bicep' = {
  name: 'acr-deployment'
  scope: rgShared
  params: {
    name: 'acr${baseName}shared'
    location: location
    tags: union(tags, { environment: 'shared' })
  }
}

// ── Foundry project: Dev ──────────────────────────────────────────────────────

module foundryDev 'modules/foundry-project.bicep' = {
  name: 'foundry-dev-deployment'
  scope: rgDev
  params: {
    name: '${baseName}-dev'
    location: location
    environment: 'dev'
    modelName: modelName
    modelVersion: modelVersion
    modelCapacity: modelCapacity
    acrResourceId: acr.outputs.acrResourceId
    tags: union(tags, { environment: 'dev' })
  }
}

// ── Foundry project: Test ─────────────────────────────────────────────────────

module foundryTest 'modules/foundry-project.bicep' = {
  name: 'foundry-test-deployment'
  scope: rgTest
  params: {
    name: '${baseName}-test'
    location: location
    environment: 'test'
    modelName: modelName
    modelVersion: modelVersion
    modelCapacity: modelCapacity
    acrResourceId: acr.outputs.acrResourceId
    tags: union(tags, { environment: 'test' })
  }
}

// ── Foundry project: Production ───────────────────────────────────────────────

module foundryProd 'modules/foundry-project.bicep' = {
  name: 'foundry-prod-deployment'
  scope: rgProd
  params: {
    name: '${baseName}-prod'
    location: location
    environment: 'prod'
    modelName: modelName
    modelVersion: modelVersion
    modelCapacity: modelCapacity * 2   // Higher capacity for prod
    acrResourceId: acr.outputs.acrResourceId
    tags: union(tags, { environment: 'prod' })
  }
}

// ── Outputs — used by azd and CI/CD pipeline scripts ─────────────────────────

output acrLoginServer string = acr.outputs.acrLoginServer

output devProjectEndpoint string = foundryDev.outputs.projectEndpoint
output testProjectEndpoint string = foundryTest.outputs.projectEndpoint
output prodProjectEndpoint string = foundryProd.outputs.projectEndpoint

output devResourceGroup string = rgDev.name
output testResourceGroup string = rgTest.name
output prodResourceGroup string = rgProd.name
output sharedResourceGroup string = rgShared.name
