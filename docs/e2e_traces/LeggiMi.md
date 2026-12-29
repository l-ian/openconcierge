# Trace E2E ripuliti (`T01`–`T12`) — OpenConcierge

*[Read in English](ReadMe.md)*

Questa cartella raccoglie i file di log in formato JSONL prodotti dall'agente durante la batteria di test End-to-End (`T01`–`T12`) nei tre ambienti di valutazione, per garantire la piena riproducibilità dei grafici di consumo token e latenza inclusi nella relazione del Project Work.

## Contenuto

* `trace_groq.jsonl` — Groq cloud (`openai/gpt-oss-120b`), 12 scenari (`T01`–`T12`).
* `trace_debian_cpu.jsonl` — Debian CPU offline (`qwen2.5:7b-cpu`), 12 scenari inclusi i due retry documentati su `T07` e `T08`.
* `trace_windows_gpu.jsonl` — Windows GT 1030 GPU offline (`qwen2.5:7b`), 12 scenari in sessione unica.

## Nota su privacy e pulizia dei log

Prima della pubblicazione nel repository, i file di trace sono stati **ripuliti e sanitizzati per ragioni di privacy e pulizia documentale**:

* **Oscuramento dei dati identificativi:** gli indirizzi email presenti negli eventi di autenticazione (`direct_auth`) sono stati sostituiti con il segnaposto `redacted@example.invalid` (RFC 2606), mentre le password restano mascherate (`***`). I nominativi usati nei test corrispondono a iniziali fittizie (`M R`) e il riferimento carta (`card_last4: "4242"`) è relativo a dati demo sintetici.
* **Rimozione di sessioni non pertinenti e pulizia finale:** sono state rimosse eventuali sessioni esplorative, prove con errori di rete esterne alla batteria `T01`–`T12` e gli eventi finali di eliminazione account, così da conservare esclusivamente i turni della batteria valutata.
* **Integrità delle metriche:** timestamp, identificativi di sessione, sequenze di chiamate ai tool e conteggi di token in ingresso/uscita non sono stati alterati.

## Rigenerazione dei grafici

Richiede le dipendenze documentali (non incluse in `requirements.txt` dell'applicazione): `pip install -r requirements-docs.txt`.

Dalla root del repository:

```bash
python3 scripts/generate_charts.py \
  --groq docs/e2e_traces/trace_groq.jsonl \
  --debian docs/e2e_traces/trace_debian_cpu.jsonl \
  --windows docs/e2e_traces/trace_windows_gpu.jsonl \
  --debian-retries sum
```
