// =============================================================================
// env.bicep — JEDNO środowisko (dev / test / prod). Ten sam plik wdrażamy 3 razy
// do 3 osobnych Resource Groups: rg-ecg-dev, rg-ecg-test, rg-ecg-prod.
//
// Co tworzy:
//  - 2 managed identities: aplikacji (pull z ACR, sekrety, blob) i GitHub Actions (OIDC, bez haseł)
//  - Key Vault (model RBAC) z sekretem database-url
//  - Storage Account + kontener "ecg-files" (pliki EKG), soft delete + wersjonowanie
//  - Application Insights (połączony ze wspólnym Log Analytics)
//  - Container Apps Environment + aplikacje: redis (TCP, wewnętrzny), backend (HTTP, publiczny), workery Celery
//  - przypisania ról RBAC (least privilege) i opcjonalnie alerty
//
// Wdrożenie (PowerShell, z głównego folderu repo):
//   az deployment group create -g rg-ecg-dev -f infra/azure/env.bicep `
//     -p infra/environments/dev/env.bicepparam
// =============================================================================

targetScope = 'resourceGroup'

@allowed([
  'dev'
  'test'
  'prod'
])
param envName string

param location string = resourceGroup().location
param project string = 'ecg'
param sharedResourceGroupName string = 'rg-ecg-shared'

@description('Object ID osoby administrującej (Cloud) — dostaje dostęp do sekretów i blobów tego środowiska.')
param adminPrincipalId string

@description('Repozytorium GitHub, któremu ufamy przy logowaniu OIDC (format: właściciel/nazwa).')
param githubRepo string = 'olzeg/ECG-analysis-app'

@description('Czy pipeline tego środowiska może WYSYŁAĆ obrazy do ACR. Tylko DEV buduje obrazy; TEST/PROD wdrażają ten sam tag.')
param githubCanPush bool = false

param dbAdminLogin string = 'ecgadmin'
@secure()
param dbAdminPassword string

@description('Obraz backendu. Na start publiczny obraz testowy; DevOps podmienia na obraz z ACR.')
param backendImage string = 'mcr.microsoft.com/k8se/quickstart:latest'
@description('Port, na którym słucha backend: 80 dla obrazu testowego, 8000 dla FastAPI/uvicorn.')
param backendTargetPort int = 80
param backendMinReplicas int = 0
param backendHealthPath string = ''

@description('Obraz Redisa. Puste = <acr>/redis:7-alpine (najpierw: az acr import).')
param redisImage string = ''
param redisMinReplicas int = 1

@description('Obraz Pythona dla workerów Celery (ten sam co backend, inna komenda).')
param workerImage string = ''
@description('Workery Celery: [{ name, queue, module }]. Puste, dopóki moduły nie mają kodu.')
param workers array = []
param workerMinReplicas int = 0

@description('Wymaga dostępu przez Entra ID do Storage (bez kluczy konta). false tylko, jeśli coś musi używać klucza.')
param disableStorageSharedKey bool = true

param deployAlerts bool = false
param alertEmail string = ''

var suffix = uniqueString(subscription().subscriptionId, project)
var shortSuffix = take(suffix, 8)
var tags = {
  project: 'ecg-analysis-app'
  owner: 'cloud'
  environment: envName
}
var dbName = 'ecg_${envName}'

var roleIds = {
  contributor: 'b24988ac-6180-42a0-ab88-20f7382dd24c'
  kvSecretsUser: '4633458b-17de-408a-b874-0445c86b69e6'
  kvSecretsOfficer: 'b86a8fe4-44ce-4948-aee5-eccb2c155cd7'
  blobDataContributor: 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'
}

// -----------------------------------------------------------------------------
// Zasoby wspólne (tylko odczyt referencji)
// -----------------------------------------------------------------------------
resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: 'acr${project}${suffix}'
  scope: resourceGroup(sharedResourceGroupName)
}

resource law 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: 'log-${project}-shared'
  scope: resourceGroup(sharedResourceGroupName)
}

resource pg 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' existing = {
  name: 'psql-${project}-${suffix}'
  scope: resourceGroup(sharedResourceGroupName)
}

// -----------------------------------------------------------------------------
// Tożsamości
// -----------------------------------------------------------------------------
resource appIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-${project}-${envName}-app'
  location: location
  tags: tags
}

// Tożsamość dla GitHub Actions — logowanie OIDC, bez client secret i bez rejestracji aplikacji w Entra ID.
resource githubIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-${project}-${envName}-github'
  location: location
  tags: tags
}

// Token z GitHuba jest akceptowany tylko dla jobów z "environment: <envName>" w tym repo.
resource githubFederation 'Microsoft.ManagedIdentity/userAssignedIdentities/federatedIdentityCredentials@2023-01-31' = {
  parent: githubIdentity
  name: 'github-${envName}'
  properties: {
    issuer: 'https://token.actions.githubusercontent.com'
    subject: 'repo:${githubRepo}:environment:${envName}'
    audiences: [
      'api://AzureADTokenExchange'
    ]
  }
}

// -----------------------------------------------------------------------------
// Key Vault (RBAC, bez access policies)
// -----------------------------------------------------------------------------
resource kv 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: 'kv-${project}-${envName}-${shortSuffix}'
  location: location
  tags: tags
  properties: {
    tenantId: subscription().tenantId
    sku: {
      family: 'A'
      name: 'standard'
    }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
    publicNetworkAccess: 'Enabled'
  }
}

resource secretDatabaseUrl 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: kv
  name: 'database-url'
  properties: {
    value: 'postgresql://${dbAdminLogin}:${dbAdminPassword}@${pg.properties.fullyQualifiedDomainName}:5432/${dbName}?sslmode=require'
    contentType: 'PostgreSQL connection string (${envName})'
  }
}

resource kvDiag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: kv
  properties: {
    workspaceId: law.id
    logs: [
      {
        categoryGroup: 'audit'
        enabled: true
      }
    ]
  }
}

// -----------------------------------------------------------------------------
// Storage — pliki EKG
// -----------------------------------------------------------------------------
resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: 'st${project}${envName}${shortSuffix}'
  location: location
  tags: tags
  sku: {
    name: 'Standard_LRS'
  }
  kind: 'StorageV2'
  properties: {
    accessTier: 'Hot'
    allowBlobPublicAccess: false
    allowSharedKeyAccess: !disableStorageSharedKey
    defaultToOAuthAuthentication: true
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: storage
  name: 'default'
  properties: {
    isVersioningEnabled: true
    deleteRetentionPolicy: {
      enabled: true
      days: 7
    }
    containerDeleteRetentionPolicy: {
      enabled: true
      days: 7
    }
  }
}

resource ecgContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'ecg-files'
  properties: {
    publicAccess: 'None'
  }
}

// -----------------------------------------------------------------------------
// Monitoring
// -----------------------------------------------------------------------------
resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: 'appi-${project}-${envName}'
  location: location
  tags: tags
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: law.id
    IngestionMode: 'LogAnalytics'
  }
}

// -----------------------------------------------------------------------------
// Container Apps Environment
// -----------------------------------------------------------------------------
// API 2026-07-01: jawnie zamawiamy tryb standardowy (WorkloadProfiles).
// Bez tego Azure tworzy środowisko "Express", które nie obsługuje m.in. TCP (Redis),
// referencji do Key Vault, OpenTelemetry ani komunikacji aplikacji po nazwie.
resource cae 'Microsoft.App/managedEnvironments@2026-07-01' = {
  name: 'cae-${project}-${envName}'
  location: location
  tags: tags
  properties: {
    environmentMode: 'WorkloadProfiles'
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: law.properties.customerId
        sharedKey: law.listKeys().primarySharedKey
      }
    }
    workloadProfiles: [
      {
        name: 'Consumption'
        workloadProfileType: 'Consumption'
      }
    ]
  }
}

// -----------------------------------------------------------------------------
// RBAC — least privilege
// -----------------------------------------------------------------------------
module appAcrPull 'modules/acr-role.bicep' = {
  name: 'acrpull-${envName}-app'
  scope: resourceGroup(sharedResourceGroupName)
  params: {
    acrName: acr.name
    principalId: appIdentity.properties.principalId
    role: 'AcrPull'
  }
}

module githubAcrPush 'modules/acr-role.bicep' = if (githubCanPush) {
  name: 'acrpush-${envName}-github'
  scope: resourceGroup(sharedResourceGroupName)
  params: {
    acrName: acr.name
    principalId: githubIdentity.properties.principalId
    role: 'AcrPush'
  }
}

// GitHub Actions może aktualizować zasoby TYLKO w Resource Group własnego środowiska.
resource githubRgContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(resourceGroup().id, githubIdentity.id, roleIds.contributor)
  properties: {
    principalId: githubIdentity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.contributor)
  }
}

resource appKvSecretsUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(kv.id, appIdentity.id, roleIds.kvSecretsUser)
  scope: kv
  properties: {
    principalId: appIdentity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.kvSecretsUser)
  }
}

resource adminKvSecretsOfficer 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(kv.id, adminPrincipalId, roleIds.kvSecretsOfficer)
  scope: kv
  properties: {
    principalId: adminPrincipalId
    principalType: 'User'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.kvSecretsOfficer)
  }
}

resource appBlobContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(storage.id, appIdentity.id, roleIds.blobDataContributor)
  scope: storage
  properties: {
    principalId: appIdentity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.blobDataContributor)
  }
}

resource adminBlobContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(storage.id, adminPrincipalId, roleIds.blobDataContributor)
  scope: storage
  properties: {
    principalId: adminPrincipalId
    principalType: 'User'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.blobDataContributor)
  }
}

// -----------------------------------------------------------------------------
// Aplikacje
// -----------------------------------------------------------------------------
var effectiveRedisImage = empty(redisImage) ? '${acr.properties.loginServer}/redis:7-alpine' : redisImage
var effectiveWorkerImage = empty(workerImage) ? backendImage : workerImage
var brokerUrl = 'redis://redis:6379/0'

var commonEnv = [
  {
    name: 'APP_ENV'
    value: envName
  }
  {
    name: 'AZURE_CLIENT_ID' // DefaultAzureCredential w Pythonie wybierze tę managed identity
    value: appIdentity.properties.clientId
  }
  {
    name: 'APPLICATIONINSIGHTS_CONNECTION_STRING'
    secretRef: 'appinsights-connection-string'
  }
  {
    name: 'CELERY_BROKER_URL'
    value: brokerUrl
  }
  {
    name: 'STORAGE_ACCOUNT_URL'
    value: storage.properties.primaryEndpoints.blob
  }
  {
    name: 'STORAGE_CONTAINER'
    value: ecgContainer.name
  }
]

module redisApp 'modules/container-app.bicep' = {
  name: 'app-${envName}-redis'
  params: {
    name: 'redis'
    location: location
    tags: tags
    environmentId: cae.id
    identityId: appIdentity.id
    acrLoginServer: acr.properties.loginServer
    image: effectiveRedisImage
    ingressMode: 'internal'
    transport: 'tcp'
    targetPort: 6379
    exposedPort: 6379
    minReplicas: redisMinReplicas
    maxReplicas: 1
  }
  dependsOn: [
    appAcrPull
  ]
}

module backendApp 'modules/container-app.bicep' = {
  name: 'app-${envName}-backend'
  params: {
    name: 'backend'
    location: location
    tags: tags
    environmentId: cae.id
    identityId: appIdentity.id
    acrLoginServer: acr.properties.loginServer
    image: backendImage
    ingressMode: 'external'
    transport: 'http'
    targetPort: backendTargetPort
    healthPath: backendHealthPath
    minReplicas: backendMinReplicas
    maxReplicas: 2
    envVars: concat(commonEnv, [
      {
        name: 'DATABASE_URL'
        secretRef: 'database-url'
      }
    ])
    keyVaultSecrets: [
      {
        name: 'database-url'
        keyVaultUrl: secretDatabaseUrl.properties.secretUri
      }
    ]
    inlineSecrets: {
      'appinsights-connection-string': appInsights.properties.ConnectionString
    }
  }
  dependsOn: [
    appAcrPull
    appKvSecretsUser
  ]
}

// Workery Celery: bez ingress, skalowane od 0 po długości kolejki w Redisie (KEDA).
module workerApps 'modules/container-app.bicep' = [for w in workers: {
  name: 'app-${envName}-${w.name}'
  params: {
    name: w.name
    location: location
    tags: tags
    environmentId: cae.id
    identityId: appIdentity.id
    acrLoginServer: acr.properties.loginServer
    image: effectiveWorkerImage
    command: [
      'python'
      '-m'
      'celery'
      '-A'
      '${w.module}.celery_app'
      'worker'
      '-Q'
      w.queue
      '--loglevel=info'
    ]
    ingressMode: 'none'
    minReplicas: workerMinReplicas
    maxReplicas: 2
    envVars: concat(commonEnv, [
      {
        name: 'DATABASE_URL'
        secretRef: 'database-url'
      }
    ])
    keyVaultSecrets: [
      {
        name: 'database-url'
        keyVaultUrl: secretDatabaseUrl.properties.secretUri
      }
    ]
    inlineSecrets: {
      'appinsights-connection-string': appInsights.properties.ConnectionString
    }
    scaleRules: [
      {
        name: 'queue-length'
        custom: {
          type: 'redis'
          metadata: {
            address: 'redis:6379'
            listName: w.queue
            listLength: '5'
          }
        }
      }
    ]
  }
  dependsOn: [
    appAcrPull
    appKvSecretsUser
    redisApp
  ]
}]

module alerts 'modules/alerts.bicep' = if (deployAlerts && !empty(alertEmail)) {
  name: 'alerts-${envName}'
  params: {
    envName: envName
    location: location
    tags: tags
    backendAppId: resourceId('Microsoft.App/containerApps', 'backend')
    logAnalyticsWorkspaceId: law.id
    alertEmail: alertEmail
  }
  dependsOn: [
    backendApp
  ]
}

output backendUrl string = 'https://${backendApp.outputs.fqdn}'
output containerAppsEnvironment string = cae.name
output keyVaultName string = kv.name
output storageAccountName string = storage.name
output appIdentityClientId string = appIdentity.properties.clientId
output githubClientId string = githubIdentity.properties.clientId
output appInsightsName string = appInsights.name