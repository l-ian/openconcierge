# OpenConcierge

[English](ReadMe.md) | **Italiano**

OpenConcierge è un concierge alberghiero AI self-hosted e containerizzato progettato per il **Grand Hotel Partenope** (struttura ricettiva fittizia creata a scopo dimostrativo e popolata con dati sintetici), basato su **Model Context Protocol (MCP)**, un LLM open source locale eseguito tramite **Ollama**, un database **SQLite** e un'interfaccia web bilingue (`IT | EN`) in **Starlette**.

L'intero stack gira in locale tramite Docker Compose senza richiedere chiavi API esterne, con supporto opzionale a qualsiasi provider esterno compatibile OpenAI tramite `.env`.

## Architettura

Il sistema è suddiviso in tre componenti principali che comunicano su una rete Docker interna:

| Servizio | Ruolo | Endpoint |
| :--- | :--- | :--- |
| **`ollama`** (+ `ollama-pull`) | Runtime LLM locale (`alpine/ollama:latest`, `qwen2.5:7b` con alias `qwen2.5:7b-cpu` di default) con API compatibile OpenAI | Interno (`http://ollama:11434/v1`) |
| **`mcp-server`** | Server Starlette + MCP Streamable HTTP (*Single Writer* su SQLite) | Interno (`http://mcp-server:8000/mcp`) |
| **`agent-web`** | Agent Harness (ciclo di *tool calling*, *human-in-the-loop*, compattazione cronologia e log JSONL su `./logs`) + UI chat bilingue | Host (`http://localhost:8080`) |

### Tool MCP esposti (9)

* **Catalogo e disponibilità:** `search_catalog`, `check_availability`
* **Account ospiti:** `register_user`, `authenticate_user`, `delete_account`
* **Gestione prenotazioni:** `create_booking`, `get_booking_status`, `add_extra_service`, `cancel_booking`

Inoltre, `mcp-server` espone `POST /internal/activity-log` (usato dall'Agent Harness per salvare azioni, esiti e token reali di input/output su SQLite) e `GET /health`.

## Prerequisiti

* [Docker Engine](https://docs.docker.com/get-docker/) e **Docker Compose v2** (`docker compose`)
* Almeno **8–10 GB di RAM disponibile** consigliati per l'inferenza su CPU con `qwen2.5:7b` (~4,7 GB di pesi + KV cache), non necessari se si utilizza un provider esterno con API key
* Connessione Internet **solo al primo avvio** in modalità locale (per scaricare l'immagine `alpine/ollama:latest` e i pesi di `qwen2.5:7b`)

## Avvio rapido (Docker Compose)

1. Clonare il repository:
   ```bash
   git clone https://github.com/l-ian/openconcierge.git
   cd openconcierge
   ```

2. Costruire e avviare lo stack:
   ```bash
   docker compose up -d --build
   ```
   > **Nota sul primo avvio:** la prima esecuzione scarica l'immagine `alpine/ollama:latest` e avvia il container di inizializzazione `ollama-pull`, che scarica `qwen2.5:7b` (~4,7 GB) e crea l'alias leggero `qwen2.5:7b-cpu` (`num_thread=6`, `num_ctx=8192`, condividendo gli stessi pesi su disco). Sia i pesi del modello (`ollama_data`) sia il database SQLite (`openconcierge_data`) restano salvati in volumi Docker persistenti, mentre i log strutturati vengono scritti in `./logs/agent_trace.jsonl` tramite bind mount. Negli avvii successivi `ollama-pull` verifica prima la presenza locale e salta il download remoto: lo stack parte in pochi secondi e funziona completamente offline.

3. Aprire l'interfaccia web nel browser:
   ```text
   http://localhost:8080
   ```

Per fermare lo stack mantenendo modello e database salvati:
```bash
docker compose down
```

Per fermare lo stack ed eliminare anche i volumi persistenti:
```bash
docker compose down -v
```

### Uso con provider esterno e API key (opzionale)

Se non si dispone di hardware sufficiente per l'inferenza locale o si preferisce utilizzare un servizio cloud compatibile con le API OpenAI (**OpenAI**, **Groq**, **OpenRouter** o endpoint compatibili), è possibile configurare una API key senza modificare il codice:

1. Creare il file `.env` a partire dal template:
   ```bash
   cp .env.example .env
   ```

2. Aprire `.env`, commentare le variabili della *Modalità 1* (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_TIMEOUT`) e decommentare uno dei profili della *Modalità 2* inserendo la propria chiave API, ad esempio:
   ```env
   LLM_BASE_URL=https://api.openai.com/v1
   LLM_API_KEY=sk-...
   LLM_MODEL=gpt-4o-mini
   LLM_MAX_TOKENS=1536
   LLM_TIMEOUT=60
   ```
   *(In alternativa sono già presenti in `.env.example` i profili pronti per **Groq** e **OpenRouter**.)*

3. Avviare o riavviare lo stack:
   ```bash
   docker compose up -d --build
   ```
   Quando `LLM_BASE_URL` punta a un indirizzo esterno, il servizio `ollama-pull` lo rileva automaticamente e salta sia il download dei pesi sia la creazione dell'alias locale.

### Avvio con accelerazione GPU (opzionale)

Per impostazione predefinita, `docker-compose.yml` utilizza `alpine/ollama:latest` in modalità solo CPU (`qwen2.5:7b-cpu`), così lo stack si avvia senza errori su qualsiasi macchina priva di driver dedicati.

* **GPU NVIDIA (Linux con NVIDIA Container Toolkit / Windows con Docker Desktop + WSL2):**
  ```bash
  docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build
  ```
  Questo override passa all'immagine ufficiale `ollama/ollama:latest` con supporto CUDA, espone la GPU al container ed esegue `qwen2.5:7b` direttamente su scheda video (richiede circa 4,7 GB di VRAM).
* **Apple Silicon (macOS M1/M2/M3/M4):** Docker su macOS non espone la GPU Metal ai container Linux. Avviare Ollama nativamente sul Mac (`ollama pull qwen2.5:7b`), poi impostare in `.env`:
  ```env
  LLM_BASE_URL=http://host.docker.internal:11434/v1
  LLM_MODEL=qwen2.5:7b
  ```
  Il servizio `ollama-pull` rileva automaticamente l'URL esterno e salta il download nel container.
* **GPU AMD (Linux ROCm):** Sostituire `ollama/ollama:latest` con `ollama/ollama:rocm` ed esporre i device `/dev/kfd` e `/dev/dri` al servizio `ollama`.

## Configurazione

I valori predefiniti funzionano subito senza creare alcun file `.env`. Per cambiare modello, thread CPU, lunghezza del contesto, timeout o passare a un provider esterno compatibile OpenAI, copiare `.env.example` in `.env` e modificare i parametri:

```bash
cp .env.example .env
```

| Variabile | Default | Descrizione |
| :--- | :--- | :--- |
| `LLM_BASE_URL` | `http://ollama:11434/v1` | Endpoint API compatibile OpenAI; se punta a un URL esterno, `ollama-pull` salta il download locale |
| `LLM_API_KEY` | `ollama` | Chiave API per il provider LLM |
| `OLLAMA_BASE_MODEL` | `qwen2.5:7b` | Modello Ollama di base scaricato al primo avvio |
| `LLM_MODEL` | `qwen2.5:7b-cpu` | Tag del modello usato da `agent-web` (creato automaticamente come alias ottimizzato per CPU se diverso da `OLLAMA_BASE_MODEL`) |
| `OLLAMA_NUM_THREAD` | `6` | Numero di thread CPU configurati nel `Modelfile` dell'alias locale |
| `OLLAMA_CONTEXT_LENGTH` | `8192` | Finestra di contesto allocata da Ollama e dall'alias locale |
| `OLLAMA_FLASH_ATTENTION` | `1` | Abilita Flash Attention in Ollama per ridurre il carico di memoria |
| `OLLAMA_KEEP_ALIVE` | `30m` | Mantiene il modello caricato in RAM tra una richiesta e l'altra |
| `LLM_DISABLE_THINKING` | `false` | Aggiunge `/no_think` quando si usano modelli reasoning (es. Qwen3) |
| `LLM_MAX_TOKENS` | `1536` | Limite massimo di token generati per turno (`0` disabilita il limite) |
| `LLM_TIMEOUT` | `600` | Timeout per singola richiesta LLM (in secondi) |
| `AGENT_TRACE_LOG` | `/app/logs/agent_trace.jsonl` | Percorso del log strutturato JSONL passo-passo (mappato sull'host in `./logs/agent_trace.jsonl`; stringa vuota per disabilitare) |
| `WEB_PORT` | `8080` | Porta esposta sull'host per l'interfaccia chat |

## Esecuzione della suite di test

I **18 test automatici** coprono tutti i 9 tool MCP, i vincoli SQLite, i casi limite di sovrapposizione delle prenotazioni, la tariffa notturna e il numero di notti in `get_booking_status`, la parità dei cataloghi di traduzione `it.json`/`en.json`, la sincronizzazione dello stato di autenticazione nella cronologia, la validazione deterministica del catalogo per i servizi extra, la compattazione dell'output di `search_catalog`, gli endpoint REST (`/api/auth/*`, `/api/bookings`, `/api/confirm`, `/api/locales/*`), la validazione email offline, il blocco *human-in-the-loop* con carta a garanzia, il limite massimo di iterazioni (`max_steps`), la gestione del server MCP irraggiungibile, il log JSONL e il servizio degli asset statici (usando client LLM/MCP mockati, così girano in ~1,5 secondi senza Ollama):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -v
```

## Struttura del progetto

```text
openconcierge/
├── docs/
│   ├── diagrams/
│   │   ├── *.png                # Diagrammi UML e Schema E-R esportati (5 file)
│   │   └── plantuml_src/
│   │       └── *.puml           # Sorgenti PlantUML dei 5 diagrammi
│   ├── e2e_traces/              # Trace JSONL sanitizzati (T01–T12) per i 3 ambienti
│   └── pw_latex/
│       └── fig/                 # Grafici PNG generati per la relazione del PW
├── pw_screenshots/              # Artefatti, screenshot e CSV delle batterie E2E
├── scripts/
│   └── generate_charts.py       # Generazione dei 4 grafici comparativi da trace JSONL
├── src/
│   ├── db/
│   │   ├── database.py          # Schema SQLite (7 tabelle di dominio) e connessione DB
│   │   └── seed.py              # Popolamento iniziale idempotente del catalogo
│   ├── mcp/
│   │   └── server.py            # Server MCP (9 tool + /internal/activity-log + /health)
│   └── agent/
│       ├── mcp_client.py        # Client JSON-RPC asincrono verso /mcp
│       ├── harness.py           # Loop tool calling, HITL, auth di sessione e log JSONL
│       ├── i18n.py              # Loader traduzioni localizzate (IT / EN)
│       ├── web.py               # App web Starlette (/api/*, /static/*, /health)
│       ├── locales/
│       │   ├── it.json          # Catalogo testi e messaggi in italiano
│       │   ├── en.json          # Catalogo testi e messaggi in inglese
│       │   ├── LeggiMi.md       # Convenzioni di localizzazione (IT)
│       │   └── ReadMe.md        # Convenzioni di localizzazione (EN)
│       └── static/
│           ├── index.html       # Interfaccia chat bilingue e modali
│           ├── app.js           # Logica client, widget checkout HITL e gestione modali
│           └── styles.css       # Foglio di stile separato servito su /static/styles.css
├── tests/
│   ├── test_mcp_server.py       # 6 test di integrazione per server MCP e SQLite
│   └── test_agent_harness.py    # 12 test per Agent Harness, HITL, i18n, sicurezza auth e Web UI
├── Dockerfile
├── docker-compose.yml
├── docker-compose.gpu.yml
├── .env.example
└── requirements.txt
```
