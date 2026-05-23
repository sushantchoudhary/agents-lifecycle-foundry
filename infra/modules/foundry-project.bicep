// infra/modules/foundry-project.bicep
// Provisions a single Microsoft Foundry (Azure AI Foundry) project environment.
//
// Resources created:
//   - Azure AI Hub (Foundry workspace)
//   - Azure AI Project
//   - Azure OpenAI model deployment
//   - Log Analytics workspace (for OpenTelemetry + Application Insights)
//   - Application Insights
//   - Managed identity for the CI/CD service principal

// ── Parameters ────────────────────────────────────────────────────────────────

@description('Name for this Foundry project (e.g. foundryagent-dev)')
param name string

@description('Azure region')
param location string

@description('Environment label: dev | test | prod')
@allowed(['dev', 'test', 'prod'])
param environment string

@description('Azure OpenAI model name')
param modelName string

@description('Model version')
param modelVersion string

@description('Model deployment capacity (TPM thousands)')
param modelCapacity int

@description('Resource ID of the shared Azure Container Registry')
param acrResourceId string

@description('Resource tags')
param tags object = {}

// ── Log Analytics workspace ────────────────────────────────────────────────────

resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-${name}'
  location: location
  tags: tags
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: environment == 'prod' ? 90 : 30
    features: {
      enableLogAccessUsingOnlyResourcePermissions: true
    }
  }
}

// ── Application Insights ──────────────────────────────────────────────────────

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: 'appi-${name}'
  location: location
  kind: 'web'
  tags: tags
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logAnalytics.id
    publicNetworkAccessForIngestion: 'Enabled'
    publicNetworkAccessForQuery: 'Enabled'
  }
}

// ── Azure AI Hub (Foundry parent workspace) ────────────────────────────────────

resource aiHub 'Microsoft.MachineLearningServices/workspaces@2024-04-01' = {
  name: 'hub-${name}'
  location: location
  kind: 'Hub'
  tags: tags
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    friendlyName: 'Foundry Hub — ${environment}'
    description: 'AI Hub for ${environment} environment'
    applicationInsights: appInsights.id
    hbiWorkspace: environment == 'prod'   // High Business Impact for prod
  }
}

// ── Azure AI Project ──────────────────────────────────────────────────────────

resource aiProject 'Microsoft.MachineLearningServices/workspaces@2024-04-01' = {
  name: 'proj-${name}'
  location: location
  kind: 'Project'
  tags: tags
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    friendlyName: 'Agent Project — ${environment}'
    hubResourceId: aiHub.id
  }
}

// ── Azure OpenAI deployment (model) ──────────────────────────────────────────
// Note: In Foundry the model connection is typically provisioned through
// the Hub's Azure OpenAI connection. This resource creates the underlying
// cognitive services account when deploying standalone.

resource openAIAccount 'Microsoft.CognitiveServices/accounts@2024-04-01-preview' = {
  name: 'oai-${name}'
  location: location
  kind: 'OpenAI'
  tags: tags
  sku: {
    name: 'S0'
  }
  properties: {
    publicNetworkAccess: 'Enabled'
    customSubDomainName: 'oai-${name}'
  }
}

resource modelDeployment 'Microsoft.CognitiveServices/accounts/deployments@2024-04-01-preview' = {
  parent: openAIAccount
  name: modelName
  sku: {
    name: 'GlobalStandard'
    capacity: modelCapacity
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: modelName
      version: modelVersion
    }
    versionUpgradeOption: 'OnceCurrentVersionExpired'
  }
}

// ── Managed identity for CI/CD ────────────────────────────────────────────────

resource cicdIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-cicd-${name}'
  location: location
  tags: tags
}

// Grant the CI/CD identity Contributor on the AI Project (scoped, not subscription-wide)
resource cicdProjectContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(aiProject.id, cicdIdentity.id, 'Contributor')
  scope: aiProject
  properties: {
    principalId: cicdIdentity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      'b24988ac-6180-42a0-ab88-20f7382dd24c'  // Contributor
    )
  }
}

// Grant ACR pull access so the agent runtime can pull container images
resource acrPullAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acrResourceId, cicdIdentity.id, 'AcrPull')
  scope: aiProject   // Scoped to project; adjust if ACR is in a different scope
  properties: {
    principalId: aiHub.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      '7f951dda-4ed3-4680-a7ca-43fe172d538d'  // AcrPull
    )
  }
}

// ── Outputs ───────────────────────────────────────────────────────────────────

@description('Foundry project endpoint URL used by azure-ai-projects SDK')
output projectEndpoint string = aiProject.properties.discoveryUrl ?? 'https://${aiProject.name}.api.azureml.ms'

output projectResourceId string = aiProject.id
output hubResourceId string = aiHub.id
output openAIEndpoint string = openAIAccount.properties.endpoint
output appInsightsConnectionString string = appInsights.properties.ConnectionString
output logAnalyticsWorkspaceId string = logAnalytics.id
output cicdIdentityClientId string = cicdIdentity.properties.clientId
output cicdIdentityPrincipalId string = cicdIdentity.properties.principalId
