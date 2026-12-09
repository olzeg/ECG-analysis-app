# infra/ — infrastruktura Azure (Cloud / Security / Monitoring)

Infrastruktura jest opisana w **Bicep** (IaC). Nie klikamy zasobów w portalu — każda zmiana idzie przez te pliki i Pull Request.

```
infra/
├── azure/
│   ├── shared.bicep              # wspólne: ACR, Log Analytics, PostgreSQL (3 bazy: ecg_dev/test/prod)
│   ├── env.bicep                 # jedno środowisko: KV, Storage, App Insights, Container Apps, RBAC
│   └── modules/
│       ├── container-app.bicep   # generyczna aplikacja (backend / redis / worker)
│       ├── acr-role.bicep        # rola AcrPull/AcrPush na wspólnym ACR
│       └── alerts.bicep          # action group + alerty (etap 6)
├── environments/
│   ├── shared/shared.bicepparam
│   ├── dev/env.bicepparam
│   ├── test/env.bicepparam
│   └── prod/env.bicepparam
└── probe/                        # próbna usługa (CL-3-1): /health, /version, /analyze, /fail
```

## Układ zasobów

| Resource Group | Zawartość | Kto zmienia |
| --- | --- | --- |
| `rg-ecg-shared` | ACR, Log Analytics, PostgreSQL Flexible Server (B1ms) | Cloud |
| `rg-ecg-dev` | `cae-ecg-dev`, aplikacje, `kv-ecg-dev-*`, `stecgdev*`, `appi-ecg-dev`, tożsamości | Cloud (IaC), DevOps (wersje obrazów) |
| `rg-ecg-test` | to samo dla TEST | j.w. |
| `rg-ecg-prod` | to samo dla PROD | j.w. |

Dane środowisk są rozdzielone: osobna baza (`ecg_dev`/`ecg_test`/`ecg_prod`), osobne konto Storage, osobny Key Vault, osobna tożsamość aplikacji i osobna tożsamość GitHub Actions.

## Wdrożenie od zera (PowerShell, z głównego folderu repo)

```powershell
az login
$LOC = "polandcentral"          # ZMIEŃ na region dozwolony w Twojej subskrypcji
$env:ECG_ADMIN_OBJECT_ID   = az ad signed-in-user show --query id -o tsv
$env:ECG_DB_ADMIN_PASSWORD = "<hasło: tylko litery i cyfry, min. 16 znaków>"

# 1. Resource Groups
"rg-ecg-shared","rg-ecg-dev","rg-ecg-test","rg-ecg-prod" | ForEach-Object { az group create -n $_ -l $LOC -o none }

# 2. Zasoby wspólne
az deployment group create -g rg-ecg-shared -f infra/azure/shared.bicep -p infra/environments/shared/shared.bicepparam
$ACR = az acr list -g rg-ecg-shared --query "[0].name" -o tsv

# 3. Redis do naszego ACR (bez limitów Docker Hub)
az acr import -n $ACR --source docker.io/library/redis:7-alpine --image redis:7-alpine

# 4. Środowiska
az deployment group create -g rg-ecg-dev  -f infra/azure/env.bicep -p infra/environments/dev/env.bicepparam
az deployment group create -g rg-ecg-test -f infra/azure/env.bicep -p infra/environments/test/env.bicepparam
az deployment group create -g rg-ecg-prod -f infra/azure/env.bicep -p infra/environments/prod/env.bicepparam
```

Podgląd zmian przed wdrożeniem: zamień `create` na `what-if`.

## Wersja obrazu

Obraz backendu i workerów **nie** jest zapisany w plikach parametrów. Podaje go wdrożenie:

```powershell
$env:ECG_BACKEND_IMAGE = "<acr>.azurecr.io/ecg-python:<tag>"   # backend
$env:ECG_PYTHON_IMAGE  = "<acr>.azurecr.io/ecg-python:<tag>"   # workery (puste = ten sam co backend)
az deployment group create -g rg-ecg-dev -f infra/azure/env.bicep -p infra/environments/dev/env.bicepparam
```

Nie używaj `az containerapp update --image`: następne wdrożenie Bicep cofnęłoby obraz do domyślnego.
Bez zmiennej wdraża się publiczny obraz testowy Microsoftu (port 80).

## Sekrety

- Hasło bazy **nie** jest w plikach. `*.bicepparam` czytają je ze zmiennej środowiskowej `ECG_DB_ADMIN_PASSWORD`.
- W Azure hasło trafia tylko do Key Vault (`database-url`). Aplikacje czytają je przez managed identity.
- Odczyt: `az keyvault secret show --vault-name <kv> -n database-url --query value -o tsv`

## GitHub Actions (dla DevOps)

Logowanie bez sekretów (OIDC). Wartości z outputów `env.bicep` (`githubClientId`):

```yaml
permissions:
  id-token: write
  contents: read
jobs:
  deploy-dev:
    environment: dev            # MUSI się zgadzać z federated credential
    steps:
      - uses: azure/login@v2
        with:
          client-id: ${{ vars.AZURE_CLIENT_ID }}      # githubClientId dla dev
          tenant-id: ${{ vars.AZURE_TENANT_ID }}
          subscription-id: ${{ vars.AZURE_SUBSCRIPTION_ID }}
```

Tylko tożsamość `dev` ma `AcrPush`. TEST i PROD wdrażają ten sam tag obrazu (bez przebudowy).
