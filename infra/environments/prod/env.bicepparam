using '../../azure/env.bicep'

param envName = 'prod'

// Object ID Twojego konta:  $env:ECG_ADMIN_OBJECT_ID = (az ad signed-in-user show --query id -o tsv)
param adminPrincipalId = readEnvironmentVariable('ECG_ADMIN_OBJECT_ID')
param dbAdminPassword = readEnvironmentVariable('ECG_DB_ADMIN_PASSWORD')

param githubRepo = 'olzeg/ECG-analysis-app'
param githubCanPush = false

// Obraz (wersję) wybiera wdrożenie, nie plik: lokalnie i w GitHub Actions ustaw zmienną
//   $env:ECG_BACKEND_IMAGE = '<acr>.azurecr.io/ecg-probe:0.1.0'   (później: ecg-python:<tag>)
// Bez zmiennej = publiczny obraz testowy Microsoftu (słucha na porcie 80, nie 8000!).
param backendImage = readEnvironmentVariable('ECG_BACKEND_IMAGE', 'mcr.microsoft.com/k8se/quickstart:latest')
param workerImage = readEnvironmentVariable('ECG_PYTHON_IMAGE', '')
// Po przejściu na ecg-probe / prawdziwy backend: 8000 i '/health' (kontrakt modułu).
param backendTargetPort = 80
param backendHealthPath = ''
param backendMinReplicas = 0

// Poza testami/demo 0 (oszczędność). Przed użyciem: --min-replicas 1.
param redisMinReplicas = 0

// Workery dopiszemy, gdy moduły będą miały kod (modules/<NAZWA>/celery_app.py):
param workers = [
  // { name: 'module-r-peaks', module: 'modules.R_PEAKS', queue: 'r_peaks_queue' }
  // { name: 'module-ecg-preprocessing', module: 'modules.ECG_PREPROCESSING', queue: 'ecg_queue' }
  // { name: 'module-hrv1', module: 'modules.HRV1', queue: 'hrv1_queue' }
  // { name: 'module-hrv2', module: 'modules.HRV2', queue: 'hrv2_queue' }
]

// Etap 6 (CL-6-2): ustaw true i podaj e-mail.
param deployAlerts = false
param alertEmail = readEnvironmentVariable('ECG_ALERT_EMAIL', '')
