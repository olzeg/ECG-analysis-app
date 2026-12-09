// =============================================================================
// shared.bicep — zasoby WSPÓLNE dla DEV/TEST/PROD (Resource Group: rg-ecg-shared)
//
//  - Azure Container Registry (jeden rejestr; ten sam obraz awansuje DEV→TEST→PROD)
//  - Log Analytics Workspace (logi wszystkich środowisk, z dziennym limitem = ochrona budżetu)
//  - PostgreSQL Flexible Server (jeden serwer B1ms, OSOBNA baza na każde środowisko)
//
// Wdrożenie:
//   az deployment group create -g rg-ecg-shared -f infra/azure/shared.bicep `
//     -p infra/environments/shared/shared.bicepparam
// =============================================================================

targetScope = 'resourceGroup'

@description('Region. Musi być na liście regionów dozwolonych w subskrypcji Azure for Students.')
param location string = resourceGroup().location

@description('Krótki prefiks projektu używany w nazwach zasobów.')
param project string = 'ecg'

@description('Dzienny limit danych w Log Analytics (GB). 0.15 GB/dzień ≈ 4.5 GB/mies. — w darmowym limicie 5 GB.')
param logDailyQuotaGb string = '0.15'

@description('Login administratora PostgreSQL.')
param dbAdminLogin string = 'ecgadmin'

@secure()
@description('Hasło administratora PostgreSQL. NIE wpisuj go do pliku — przekazywane ze zmiennej środowiskowej.')
param dbAdminPassword string

@description('Wersja PostgreSQL — zgodna z docker-compose.yml (postgres:15-alpine).')
param postgresVersion string = '15'

@description('Rozmiar serwera PostgreSQL. Standard_B1ms = najtańszy (i objęty darmową pulą). Standard_B2s = ok. 2x droższy.')
param postgresSkuName string = 'Standard_B1ms'

@description('Region bazy. Puste = ten sam co Resource Group. Ustaw, gdy w regionie aplikacji baza/rozmiar jest niedostępny.')
param postgresLocation string = ''

@description('Bazy danych — po jednej na środowisko (logiczne rozdzielenie danych).')
param databases array = [
  'ecg_dev'
  'ecg_test'
  'ecg_prod'
]

@description('Publiczny adres IP osoby administrującej (opcjonalnie) — dostęp do bazy z laptopa, np. psql. Puste = brak reguły.')
param adminClientIp string = ''

param tags object = {
  project: 'ecg-analysis-app'
  owner: 'cloud'
  environment: 'shared'
}

// Ten sam sufiks liczony w env.bicep — dzięki temu nazwy są przewidywalne i nie trzeba ich kopiować.
var suffix = uniqueString(subscription().subscriptionId, project)
var pgLocation = empty(postgresLocation) ? location : postgresLocation

// -----------------------------------------------------------------------------
// Container Registry
// -----------------------------------------------------------------------------
resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: 'acr${project}${suffix}'
  location: location
  tags: tags
  sku: {
    name: 'Basic'
  }
  properties: {
    adminUserEnabled: false // logowanie wyłącznie przez Entra ID / managed identity (bez haseł admina)
    publicNetworkAccess: 'Enabled'
  }
}

// -----------------------------------------------------------------------------
// Log Analytics — wspólny workspace (każde środowisko ma osobny Container Apps Environment
// i osobny Application Insights, więc logi da się filtrować per środowisko)
// -----------------------------------------------------------------------------
resource law 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-${project}-shared'
  location: location
  tags: tags
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 30
    workspaceCapping: {
      dailyQuotaGb: json(logDailyQuotaGb)
    }
  }
}

// -----------------------------------------------------------------------------
// PostgreSQL Flexible Server (Burstable B1ms) + bazy per środowisko
// -----------------------------------------------------------------------------
resource pg 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: 'psql-${project}-${suffix}'
  location: pgLocation
  tags: tags
  sku: {
    name: postgresSkuName
    tier: startsWith(postgresSkuName, 'Standard_B') ? 'Burstable' : 'GeneralPurpose'
  }
  properties: {
    version: postgresVersion
    administratorLogin: dbAdminLogin
    administratorLoginPassword: dbAdminPassword
    storage: {
      storageSizeGB: 32
      autoGrow: 'Disabled' // powyżej 32 GB wypada się z darmowego limitu
    }
    backup: {
      backupRetentionDays: 7
      geoRedundantBackup: 'Disabled'
    }
    highAvailability: {
      mode: 'Disabled'
    }
    network: {
      publicNetworkAccess: 'Enabled' // etap 6: zamiana na VNet / private endpoint
    }
    authConfig: {
      activeDirectoryAuth: 'Enabled'
      passwordAuth: 'Enabled'
      tenantId: subscription().tenantId
    }
  }
}

resource pgDatabases 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = [for db in databases: {
  parent: pg
  name: db
  properties: {
    charset: 'UTF8'
    collation: 'en_US.utf8'
  }
}]

// 0.0.0.0 = "zezwól usługom Azure". To minimum, żeby Container Apps bez VNet dostały się do bazy.
// Uwaga (do raportu): reguła wpuszcza ruch z całego Azure, nie tylko z naszej subskrypcji.
resource pgAllowAzure 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2024-08-01' = {
  parent: pg
  name: 'AllowAzureServices'
  properties: {
    startIpAddress: '0.0.0.0'
    endIpAddress: '0.0.0.0'
  }
}

resource pgAllowAdmin 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2024-08-01' = if (!empty(adminClientIp)) {
  parent: pg
  name: 'AllowAdminClient'
  properties: {
    startIpAddress: adminClientIp
    endIpAddress: adminClientIp
  }
}

// Logi audytowe/serwerowe bazy do Log Analytics
resource pgDiag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: pg
  properties: {
    workspaceId: law.id
    logs: [
      {
        categoryGroup: 'allLogs'
        enabled: true
      }
    ]
    metrics: [
      {
        category: 'AllMetrics'
        enabled: true
      }
    ]
  }
}

output acrName string = acr.name
output acrLoginServer string = acr.properties.loginServer
output logAnalyticsName string = law.name
output postgresServerName string = pg.name
output postgresFqdn string = pg.properties.fullyQualifiedDomainName
