// Alerty środowiska (etap 6 — CL-6-2). Włączane parametrem deployAlerts=true w env.bicep.
//  1) Action Group — e-mail do zespołu
//  2) Metric alert — odpowiedzi 5xx backendu
//  3) Metric alert — restarty kontenera backendu
//  4) Log alert — linie z "ERROR"/"Traceback" w logach dowolnej aplikacji tego środowiska

param envName string
param location string
param tags object = {}
param backendAppId string
param logAnalyticsWorkspaceId string
param alertEmail string

resource actionGroup 'Microsoft.Insights/actionGroups@2023-01-01' = {
  name: 'ag-ecg-${envName}'
  location: 'global'
  tags: tags
  properties: {
    groupShortName: 'ecg${envName}'
    enabled: true
    emailReceivers: [
      {
        name: 'cloud-owner'
        emailAddress: alertEmail
        useCommonAlertSchema: true
      }
    ]
  }
}

resource backend5xx 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'alert-${envName}-backend-5xx'
  location: 'global'
  tags: tags
  properties: {
    description: 'Backend zwraca błędy 5xx (${envName}).'
    severity: 2
    enabled: true
    scopes: [
      backendAppId
    ]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT5M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          name: 'requests5xx'
          criterionType: 'StaticThresholdCriterion'
          metricName: 'Requests'
          metricNamespace: 'Microsoft.App/containerApps'
          operator: 'GreaterThan'
          threshold: 5
          timeAggregation: 'Total'
          dimensions: [
            {
              name: 'statusCodeCategory'
              operator: 'Include'
              values: [
                '5xx'
              ]
            }
          ]
        }
      ]
    }
    actions: [
      {
        actionGroupId: actionGroup.id
      }
    ]
  }
}

resource backendRestarts 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'alert-${envName}-backend-restarts'
  location: 'global'
  tags: tags
  properties: {
    description: 'Kontener backendu restartuje się (${envName}).'
    severity: 2
    enabled: true
    scopes: [
      backendAppId
    ]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          name: 'restarts'
          criterionType: 'StaticThresholdCriterion'
          metricName: 'RestartCount'
          metricNamespace: 'Microsoft.App/containerApps'
          operator: 'GreaterThan'
          threshold: 2
          timeAggregation: 'Maximum'
        }
      ]
    }
    actions: [
      {
        actionGroupId: actionGroup.id
      }
    ]
  }
}

resource errorLogs 'Microsoft.Insights/scheduledQueryRules@2023-03-15-preview' = {
  name: 'alert-${envName}-error-logs'
  location: location
  tags: tags
  properties: {
    displayName: 'Błędy w logach aplikacji (${envName})'
    severity: 3
    enabled: true
    evaluationFrequency: 'PT15M'
    windowSize: 'PT15M'
    scopes: [
      logAnalyticsWorkspaceId
    ]
    criteria: {
      allOf: [
        {
          query: 'ContainerAppConsoleLogs_CL | where EnvironmentName_s == "cae-ecg-${envName}" | where Log_s has_any ("ERROR", "Traceback", "CRITICAL")'
          timeAggregation: 'Count'
          operator: 'GreaterThan'
          threshold: 0
          failingPeriods: {
            numberOfEvaluationPeriods: 1
            minFailingPeriodsToAlert: 1
          }
        }
      ]
    }
    actions: {
      actionGroups: [
        actionGroup.id
      ]
    }
  }
}

output actionGroupId string = actionGroup.id
