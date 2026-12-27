# Localization Catalogs (`locales/`) — OpenConcierge

*[Leggi in italiano](LeggiMi.md)*

This folder contains the JSON localization catalogs (`it.json`, `en.json`) loaded by `src/agent/i18n.py` and served to the web frontend via `/api/locales/{lang}`.

## Language Conventions

Because JSON does not support native comments, this file documents the conventions used across catalogs. The presence of English strings in non-English catalogs (such as `it.json`) is intentional:

* **`meta.language_name` and `meta.date_format_example`:** kept in English because they are interpolated directly into the English system prompt built by `src/agent/harness.py`.
* **LLM-facing strings in `harness` (`direct_auth_blocked`, `auth_required_tool`, `auth_state_synced`):** kept in English to match the English system prompt and the error messages returned by the MCP server tools (`src/mcp/server.py`).
* **UI button references in `meta` (`auth_buttons`, `bookings_button`, `delete_button`):** kept in the target UI language so the agent refers to the exact labels rendered in the top bar.
* **Guest-facing strings (`harness`, `web`, `ui`):** fully translated into the catalog's target language.

## Switching Languages (`IT` ↔ `EN`)

Guests can switch language at any time via the `IT` / `EN` buttons in the top bar, including mid-conversation:

* **Frontend:** fetches the selected catalog from `/api/locales/{lang}`, updates all interface labels immediately, and sends the active `lang` parameter on subsequent requests (`/api/chat`, `/api/confirm`, `/api/bookings`, `/api/reset`).
* **Backend and agent:** `AgentHarness` updates `session.language` and rebuilds the system prompt with the new target language (`meta.language_name`), date format (`meta.date_format_example`), and localized UI button labels (`meta.*`). Internal LLM-facing messages stay in English to keep conversation history consistent across mid-session switches.
* **Local inference note:** updating the system prompt on a language switch may invalidate the KV-cache prefix on local runtimes such as Ollama, triggering a full prompt prefill on the first turn in the new language.

## Parity Requirement

All locale files must maintain identical keys, value types, and `{placeholder}` names. This invariant is enforced automatically by `test_locale_files_key_and_placeholder_parity` in `tests/test_agent_harness.py`.
