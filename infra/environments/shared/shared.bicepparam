using '../../azure/shared.bicep'

// Region ustawiasz przy tworzeniu Resource Group (az group create -l <region>).
param project = 'ecg'
param logDailyQuotaGb = '0.15'
param postgresVersion = '15'

// Baza: rozmiar i region. Zmieniaj tylko, jeśli Azure zwraca SkuNotAvailable / "restricted".
// Puste postgresLocation = region Resource Group.
param postgresSkuName = 'Standard_B1ms'
param postgresLocation = 'switzerlandnorth'

// Hasło NIE jest w pliku. Przed wdrożeniem w PowerShell:  $env:ECG_DB_ADMIN_PASSWORD = '<hasło>'
param dbAdminPassword = readEnvironmentVariable('ECG_DB_ADMIN_PASSWORD')

// Opcjonalnie Twój publiczny IP (np. do psql z laptopa):  $env:ECG_ADMIN_IP = '1.2.3.4'
param adminClientIp = readEnvironmentVariable('ECG_ADMIN_IP', '')
