# OpenConcierge

**English** | [Italiano](LeggiMi.md)

OpenConcierge is a self-hosted, containerized AI hotel concierge built for **Grand Hotel Partenope** (a fictional hotel created for demonstration purposes and populated with synthetic data) around the **Model Context Protocol (MCP)**, a local open-source LLM served via **Ollama**, a **SQLite** database, and a bilingual (`IT | EN`) **Starlette** web interface.

The entire stack runs locally via Docker Compose without requiring external API keys, and optionally supports any external OpenAI-compatible provider via `.env`.

## Architecture

The system is organized into three runtime components communicating over an internal Docker network:

| Service | Role | Endpoint |
| :--- | :--- | :--- |
| **`ollama`** (+ `ollama-pull`) | Local LLM runtime (`alpine/ollama:latest`, `qwen2.5:7b` with `qwen2.5:7b-cpu` alias by default) exposing an OpenAI-compatible API | Internal (`http://ollama:11434/v1`) |
| **`mcp-server`** | Starlette + MCP Streamable HTTP server acting as Single Writer over SQLite | Internal (`http://mcp-server:8000/mcp`) |
| **`agent-web`** | Agent Harness (LLM tool-calling loop, human-in-the-loop, history compaction & JSONL trace on `./logs`) + bilingual chat UI | Host (`http://localhost:8080`) |

### Exposed MCP Tools (9)

* **Catalog & Availability:** `search_catalog`, `check_availability`
* **Guest Accounts:** `register_user`, `authenticate_user`, `delete_account`
* **Booking Management:** `create_booking`, `get_booking_status`, `add_extra_service`, `cancel_booking`

In addition, `mcp-server` exposes `POST /internal/activity-log` (used by the Agent Harness to record user actions, outcomes, and real input/output token counts in SQLite) and `GET /health`.

## Prerequisites

* [Docker Engine](https://docs.docker.com/get-docker/) and **Docker Compose v2** (`docker compose`)
* At least **8–10 GB of available RAM** recommended for CPU inference with `qwen2.5:7b` (~4.7 GB weights + KV cache), not required when using an external provider with an API key
* Internet connection for the **first startup only** in local mode (to pull `alpine/ollama:latest` and download the `qwen2.5:7b` weights)

## Quick Start (Docker Compose)

1. Clone the repository:
   ```bash
   git clone https://github.com/l-ian/openconcierge.git
   cd openconcierge
   ```

2. Build and start the stack:
   ```bash
   docker compose up -d --build
   ```
   > **First startup note:** The first run downloads the `alpine/ollama:latest` image and lets the `ollama-pull` init container pull `qwen2.5:7b` (~4.7 GB) and create the lightweight `qwen2.5:7b-cpu` alias (`num_thread=6`, `num_ctx=8192`, sharing the same weights on disk). Both model weights (`ollama_data`) and the SQLite database (`openconcierge_data`) are persisted in Docker volumes, while structured agent traces are written to `./logs/agent_trace.jsonl` via bind mount. On subsequent startups, `ollama-pull` checks local availability first and skips remote pulls, so the stack starts in seconds and runs fully offline.

3. Open the web interface in your browser:
   ```text
   http://localhost:8080
   ```

To stop the stack while keeping downloaded model weights and database data:
```bash
docker compose down
```

To also wipe persisted database and model volumes:
```bash
docker compose down -v
```

### Using an External Provider with an API Key (Optional)

If you prefer using a cloud OpenAI-compatible provider (**OpenAI**, **Groq**, **OpenRouter**, or a custom endpoint) instead of running a local model on CPU/GPU, you can configure an API key without changing any code:

1. Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```

2. Open `.env`, comment out the *Modalità 1* local settings (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_TIMEOUT`), and uncomment one of the external profiles under *Modalità 2* with your API key, for example:
   ```env
   LLM_BASE_URL=https://api.openai.com/v1
   LLM_API_KEY=sk-...
   LLM_MODEL=gpt-4o-mini
   LLM_MAX_TOKENS=1536
   LLM_TIMEOUT=60
   ```
   *(Ready-to-use templates for **Groq** and **OpenRouter** are also included in `.env.example`.)*

3. Start or restart the stack:
   ```bash
   docker compose up -d --build
   ```
   When `LLM_BASE_URL` points to an external URL, `ollama-pull` automatically detects it and skips pulling weights or creating a local alias.

### Running with GPU Acceleration (Optional)

By default, `docker-compose.yml` uses `alpine/ollama:latest` in CPU-only mode (`qwen2.5:7b-cpu`) so the stack runs out of the box on any machine without specialized drivers.

* **NVIDIA GPU (Linux with NVIDIA Container Toolkit / Windows with Docker Desktop + WSL2):**
  ```bash
  docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build
  ```
  This switches Ollama to the official CUDA-enabled `ollama/ollama:latest` image, exposes the GPU to the container, and runs `qwen2.5:7b` directly on GPU (~4.7 GB VRAM required).
* **Apple Silicon (macOS M1/M2/M3/M4):** Docker containers on macOS cannot access Metal directly. Run Ollama natively on the host (`ollama pull qwen2.5:7b`), then set in `.env`:
  ```env
  LLM_BASE_URL=http://host.docker.internal:11434/v1
  LLM_MODEL=qwen2.5:7b
  ```
  `ollama-pull` automatically detects the external `LLM_BASE_URL` and skips downloading inside the container.
* **AMD GPU (Linux ROCm):** Replace `ollama/ollama:latest` with `ollama/ollama:rocm` and expose `/dev/kfd` and `/dev/dri` to the `ollama` service.

## Configuration

Default settings work out of the box without creating a `.env` file. To customize the model, CPU threads, context length, timeouts, or switch to an external OpenAI-compatible provider, copy `.env.example` to `.env` and edit the values:

```bash
cp .env.example .env
```

| Variable | Default | Description |
| :--- | :--- | :--- |
| `LLM_BASE_URL` | `http://ollama:11434/v1` | OpenAI-compatible API endpoint; if set to an external URL, `ollama-pull` skips local model download |
| `LLM_API_KEY` | `ollama` | API key for the LLM provider |
| `OLLAMA_BASE_MODEL` | `qwen2.5:7b` | Base Ollama model pulled on first startup |
| `LLM_MODEL` | `qwen2.5:7b-cpu` | Model tag used by `agent-web` (created automatically as a CPU-tuned alias when different from `OLLAMA_BASE_MODEL`) |
| `OLLAMA_NUM_THREAD` | `6` | CPU threads configured in the local alias `Modelfile` |
| `OLLAMA_CONTEXT_LENGTH` | `8192` | Context window allocated by Ollama and the local alias |
| `OLLAMA_FLASH_ATTENTION` | `1` | Enables Flash Attention in Ollama to reduce memory bandwidth |
| `OLLAMA_KEEP_ALIVE` | `30m` | Keeps the loaded model resident in RAM between requests |
| `LLM_DISABLE_THINKING` | `false` | Appends `/no_think` when using reasoning models (e.g., Qwen3) |
| `LLM_MAX_TOKENS` | `1536` | Max output tokens per LLM turn (`0` disables the limit) |
| `LLM_TIMEOUT` | `600` | Per-request LLM timeout in seconds |
| `AGENT_TRACE_LOG` | `/app/logs/agent_trace.jsonl` | Path for structured step-by-step JSONL execution logs (bind-mounted on host at `./logs/agent_trace.jsonl`; empty string disables) |
| `WEB_PORT` | `8080` | Host port mapped to the web chat UI |

## Running the Test Suite

The **18 automated tests** cover all 9 MCP tools, SQLite constraints, booking overlap boundaries, nightly rate and night count in `get_booking_status`, `it.json`/`en.json` translation key parity, authentication state synchronization in conversation history, deterministic catalog validation for extra services, `search_catalog` output compaction, REST endpoints (`/api/auth/*`, `/api/bookings`, `/api/confirm`, `/api/locales/*`), offline email validation, human-in-the-loop guarantee checkout, `max_steps` termination, unreachable MCP server handling, JSONL trace logging, and static asset serving (using mocked LLM/MCP clients so tests run in ~1.5 seconds without Ollama):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -v
```

## Project Structure

```text
openconcierge/
├── docs/
│   ├── diagrams/
│   │   ├── *.png                # Exported UML & E-R diagrams (5 files)
│   │   └── plantuml_src/
│   │       └── *.puml           # PlantUML sources for the 5 diagrams
│   ├── e2e_traces/              # Sanitized JSONL traces (T01–T12) for all 3 environments
│   └── pw_latex/
│       └── fig/                 # Generated PNG charts for the Project Work report
├── pw_screenshots/              # E2E test battery artifacts, screenshots & CSVs
├── scripts/
│   └── generate_charts.py       # Generates the 4 comparative charts from JSONL traces
├── src/
│   ├── db/
│   │   ├── database.py          # 7-domain-table SQLite schema & connection factory
│   │   └── seed.py              # Idempotent initial catalog seeding
│   ├── mcp/
│   │   └── server.py            # MCP server (9 tools + /internal/activity-log + /health)
│   └── agent/
│       ├── mcp_client.py        # Async JSON-RPC client for /mcp
│       ├── harness.py           # Tool-calling loop, HITL, session auth & JSONL tracing
│       ├── i18n.py              # Localized translation catalog loader (IT / EN)
│       ├── web.py               # Starlette web app (/api/*, /static/*, /health)
│       ├── locales/
│       │   ├── it.json          # Italian UI & harness strings
│       │   ├── en.json          # English UI & harness strings
│       │   ├── LeggiMi.md       # Localization conventions (IT)
│       │   └── ReadMe.md        # Localization conventions (EN)
│       └── static/
│           ├── index.html       # Bilingual chat UI & modals
│           ├── app.js           # Client logic, HITL checkout widget & modal handlers
│           └── styles.css       # Decoupled stylesheet served at /static/styles.css
├── tests/
│   ├── test_mcp_server.py       # 6 integration tests for MCP server & SQLite
│   └── test_agent_harness.py    # 12 tests for Agent Harness, HITL, i18n, auth security & Web UI
├── Dockerfile
├── docker-compose.yml
├── docker-compose.gpu.yml
├── .env.example
└── requirements.txt
```
