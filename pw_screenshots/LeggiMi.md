# Evidenze visive dei test End-to-End (E2E, `T01`–`T12`) — OpenConcierge

*[Read in English](ReadMe.md)*

Questa cartella raccoglie gli screenshot delle batterie di test End-to-End (E2E) dell'applicazione **OpenConcierge (Grand Hotel Partenope)** a supporto del Project Work.

Gli scatti sono mantenuti nel repository perché non possono essere inseriti integralmente nel PDF della relazione. Il grafico di sintesi (`consumo_token.png`) è invece tracciato in `docs/pw_latex/fig/` così che i sorgenti LaTeX risultino completi e compilabili.

## Struttura delle cartelle

```text
pw_screenshots/
├── LeggiMi.md               # Documentazione in italiano
├── ReadMe.md                # Documentazione in inglese
├── debian_cpu/              # Evidenze E2E — Debian CPU (offline)
│   ├── scenari_e2e.csv      # Mappatura scenari T01–T12, prompt e relativi file
│   └── *.png                # Screenshot (1920×1080, PNG RGBA 8-bit)
├── groq/                    # Evidenze E2E — Groq (cloud)
│   ├── scenari_e2e.csv      # Mappatura scenari T01–T12, prompt e relativi file
│   └── *.png                # Screenshot (1920×1080, PNG RGBA 8-bit)
└── win_gt1030/              # Evidenze E2E — Windows GT 1030 (offline)
    ├── scenari_e2e.csv      # Mappatura scenari T01–T12, prompt e relativi file
    └── *.png                # Screenshot (1920×1080, PNG RGBA 8-bit)
```

## Mappatura degli scenari (`scenari_e2e.csv`)

Ogni sottodirectory di ambiente contiene il proprio file **`scenari_e2e.csv`**, che associa ciascuno scenario `T01`–`T12` a fase, lingua, stato di autenticazione, nome evocativo usato nella relazione, richiesta inviata all'agente, file screenshot prodotti, tool invocato ed eventuali note di lettura della run.

## Convenzione di nomenclatura

Ogni scenario è associato a un nome file base con prefisso dell'ambiente (es. `groq_01_catalogo_camere_servizi.png`). Per i turni che richiedono più schermate, il file è suddiviso con un suffisso alfabetico progressivo:

* **`a` / `b` su risposte lunghe (`T01`, `T02`):** scorrimento verticale dell'intera tabella e riga di chiusura con i metadati.
* **`a` / `b` / `c` sui flussi HITL (`T07`, `T09`, `T11`, `T12`):** apertura della card di conferma (`pending_confirmation`), eventuale compilazione del modulo di garanzia (`T07`) e stato finale risolto (`Confermato` / `Annullato` / `Confirmed`).

## Note generali

* **Privacy:** negli screenshot l'utente autenticato compare solo tramite iniziali e i dati della carta di garanzia in `T07` sono fittizi/demo (`4242...`).
* **Documentazione e analisi:** i consumi di token, le metriche di latenza e i confronti tra ambienti sono documentati nel PDF del Project Work; i tracciati grezzi JSONL (`logs/*.jsonl`) sono gestiti separatamente dagli screenshot.
