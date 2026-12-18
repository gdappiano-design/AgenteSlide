# AgenteSlide

Integrazione Python con l'agente Vertex AI Search / Agentspace (`agentId: 11947507420349418391`, location `eu`) tramite Discovery Engine API (`assistants:streamAssist`).

## Setup

1. Crea virtual environment e installa dipendenze:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. Copia `.env.example` in `.env` e imposta `GCP_PROJECT_ID` e `GCP_APP_ID` (Engine ID).
3. Autenticati su Google Cloud con uno dei due metodi:
   - **ADC (consigliato in locale):** `gcloud auth application-default login`
   - **Service Account:** imposta `GOOGLE_APPLICATION_CREDENTIALS` in `.env` verso il file JSON della chiave.

## Uso

Singola richiesta da CLI:
```powershell
python agente_client.py "Genera una scaletta di 5 slide su..."
```

Chat multi-turno interattiva:
```powershell
python agente_client.py
```

Da codice Python:
```python
from agente_client import VertexAgentClient

client = VertexAgentClient.from_env()
res = client.ask("Prepara la struttura di una presentazione")
print(res.text)
```
