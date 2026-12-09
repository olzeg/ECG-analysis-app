// Nadaje rolę na rejestrze ACR (który leży w rg-ecg-shared) tożsamości ze środowiska.
// Wywoływane z env.bicep z scope: resourceGroup(sharedResourceGroupName).

param acrName string
param principalId string

@allowed([
  'AcrPull'
  'AcrPush'
])
param role string

var roleIds = {
  AcrPull: '7f951dda-4ed3-4680-a7ca-43fe172d538d'
  AcrPush: '8311e382-0749-4cb8-b61a-304f252e45ec'
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: acrName
}

resource assignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acr.id, principalId, roleIds[role])
  scope: acr
  properties: {
    principalId: principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds[role])
  }
}
