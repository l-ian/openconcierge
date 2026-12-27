# Cataloghi di localizzazione (`locales/`) — OpenConcierge

*[Read in English](ReadMe.md)*

Questa cartella raccoglie i cataloghi JSON di localizzazione (`it.json`, `en.json`) caricati da `src/agent/i18n.py` ed esposti al frontend web tramite `/api/locales/{lang}`.

## Convenzioni linguistiche

Poiché il formato JSON non supporta commenti nativi, questo file documenta le convenzioni adottate nei cataloghi. La presenza di alcune stringhe in inglese nei file non inglesi (come `it.json`) è intenzionale:

* **`meta.language_name` e `meta.date_format_example`:** mantenute in inglese perché vengono interpolate direttamente nel *system prompt* in inglese generato da `src/agent/harness.py`.
* **Messaggi rivolti all'LLM in `harness` (`direct_auth_blocked`, `auth_required_tool`, `auth_state_synced`):** mantenuti in inglese per coerenza con il *system prompt* e con i messaggi di errore restituiti dai tool del server MCP (`src/mcp/server.py`).
* **Riferimenti ai pulsanti UI in `meta` (`auth_buttons`, `bookings_button`, `delete_button`):** mantenuti nella lingua dell'interfaccia affinché l'agente citi le etichette esatte visibili nella barra superiore.
* **Stringhe rivolte all'ospite (`harness`, `web`, `ui`):** interamente tradotte nella lingua di destinazione del catalogo.

## Passaggio da una lingua all'altra (`IT` ↔ `EN`)

Il cambio lingua può avvenire in qualsiasi momento tramite i pulsanti `IT` / `EN` nella barra superiore, anche a conversazione avviata:

* **Frontend:** carica il catalogo corrispondente da `/api/locales/{lang}`, aggiorna immediatamente tutte le etichette dell'interfaccia e trasmette il parametro `lang` nelle richieste successive (`/api/chat`, `/api/confirm`, `/api/bookings`, `/api/reset`).
* **Backend e agente:** `AgentHarness` aggiorna `session.language` e rigenera il *system prompt* con la nuova lingua attiva (`meta.language_name`), il formato date (`meta.date_format_example`) e i nomi localizzati dei pulsanti UI (`meta.*`). I messaggi interni rivolti all'LLM restano invece in inglese per evitare cambi di lingua incoerenti nella cronologia di sessione.
* **Impatto sull'inferenza locale:** la modifica del *system prompt* al cambio lingua può invalidare il prefisso nella KV cache su runtime locali come Ollama, causando un ricalcolo del *prompt prefill* al primo turno nella nuova lingua.

## Vincolo di parità

Tutti i file di localizzazione devono mantenere chiavi, tipi di valore e segnaposto `{placeholder}` identici. Il vincolo è verificato automaticamente da `test_locale_files_key_and_placeholder_parity` in `tests/test_agent_harness.py`.
