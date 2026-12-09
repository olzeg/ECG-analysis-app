// Generyczna aplikacja w Azure Container Apps.
// Ten sam moduł obsługuje: backend (HTTP, publiczny), redis (TCP, wewnętrzny) i workery Celery (bez ingress).
// Dodanie nowego modułu analitycznego = dopisanie jednego wpisu do listy `workers` w env.bicep.

param name string
param location string
param tags object = {}
param environmentId string

@description('Tożsamość (user-assigned managed identity) aplikacji — do pobierania obrazów z ACR i sekretów z Key Vault.')
param identityId string
param acrLoginServer string

param image string
param command array = []
param args array = []

@allowed([
  'none'
  'external'
  'internal'
])
param ingressMode string = 'none'

@allowed([
  'http'
  'tcp'
])
param transport string = 'http'
param targetPort int = 8000
@description('Tylko dla TCP: port widoczny dla innych aplikacji w środowisku.')
param exposedPort int = 0

@description('Zmienne środowiskowe: [{ name, value }] albo [{ name, secretRef }].')
param envVars array = []

@description('Sekrety z Key Vault: [{ name: "database-url", keyVaultUrl: "https://.../secrets/database-url" }].')
param keyVaultSecrets array = []

@secure()
@description('Sekrety przekazywane bezpośrednio (np. connection string App Insights): { "nazwa": "wartość" }.')
param inlineSecrets object = {}

param cpu string = '0.25'
param memory string = '0.5Gi'
param minReplicas int = 0
param maxReplicas int = 1

@description('Reguły skalowania KEDA (np. długość kolejki Redis dla workerów Celery).')
param scaleRules array = []

@description('Ścieżka health-checku (np. /health). Puste = brak sond.')
param healthPath string = ''

var kvSecretList = [for s in keyVaultSecrets: {
  name: s.name
  keyVaultUrl: s.keyVaultUrl
  identity: identityId
}]

var inlineSecretList = [for s in items(inlineSecrets): {
  name: s.key
  value: s.value
}]

var probes = empty(healthPath) ? [] : [
  {
    type: 'Liveness'
    httpGet: {
      path: healthPath
      port: targetPort
    }
    initialDelaySeconds: 10
    periodSeconds: 30
  }
  {
    type: 'Readiness'
    httpGet: {
      path: healthPath
      port: targetPort
    }
    initialDelaySeconds: 5
    periodSeconds: 15
  }
]

var ingressConfig = ingressMode == 'none' ? null : union({
  external: ingressMode == 'external'
  targetPort: targetPort
  transport: transport
  allowInsecure: false
}, transport == 'tcp' ? { exposedPort: exposedPort } : {})

resource app 'Microsoft.App/containerApps@2024-03-01' = {
  name: name
  location: location
  tags: tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${identityId}': {}
    }
  }
  properties: {
    environmentId: environmentId
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: ingressConfig
      registries: [
        {
          server: acrLoginServer
          identity: identityId
        }
      ]
      secrets: concat(kvSecretList, inlineSecretList)
    }
    template: {
      containers: [
        {
          name: name
          image: image
          command: empty(command) ? null : command
          args: empty(args) ? null : args
          env: envVars
          resources: {
            cpu: json(cpu)
            memory: memory
          }
          probes: probes
        }
      ]
      scale: {
        minReplicas: minReplicas
        maxReplicas: maxReplicas
        rules: scaleRules
      }
    }
  }
}

output name string = app.name
output fqdn string = ingressMode == 'none' ? '' : app.properties.configuration.ingress.fqdn
