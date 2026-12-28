# Evidenze visive dei test End-to-End (E2E, `T01`–`T12`) — OpenConcierge

*[Read in English](ReadMe.md)*

Questa cartella raccoglie gli screenshot delle batterie di test End-to-End (E2E) dell'applicazione **OpenConcierge (Grand Hotel Partenope)** a supporto del Project Work.

Gli scatti sono mantenuti nel repository perché non possono essere inseriti integralmente nel PDF della relazione. I grafici di sintesi (`consumo_token_groq.png`, `consumo_token_debian_cpu.png`, `consumo_token_windows_gpu.png` e `confronto_ambienti.png`) sono invece tracciati in `docs/pw_latex/fig/` in modo che i sorgenti LaTeX risultino completi e compilabili.

## Struttura delle cartelle

```text
pw_screenshots/
├── LeggiMi.md               # Documentazione in italiano
├── ReadMe.md                # Documentazione in inglese
├── debian_cpu/              # Evidenze E2E — Debian CPU (offline)
│   ├── scenari_e2e.csv      # Mappatura scenari T01–T12, prompt, file e note
│   └── *.png                # Screenshot (1920×1080, PNG RGBA 8-bit)
├── groq/                    # Evidenze E2E — Groq (cloud)
│   ├── scenari_e2e.csv      # Mappatura scenari T01–T12, prompt, file e note
│   └── *.png                # Screenshot (1920×1080, PNG RGBA 8-bit)
└── windows_gpu/             # Evidenze E2E — Windows GT 1030 (offline)
    ├── scenari_e2e.csv      # Mappatura scenari T01–T12, prompt, file e note
    └── *.png                # Screenshot (1920×1080, PNG RGBA 8-bit)
```

## Mappatura degli scenari (`scenari_e2e.csv`)

Ogni sottodirectory di ambiente contiene il proprio file **`scenari_e2e.csv`**, che associa ciascuno scenario `T01`–`T12` a fase, lingua, stato di autenticazione, tipo di test, richiesta inviata all'agente, file screenshot prodotti ed eventuali note su errori o anomalie rilevati durante l'esecuzione. I dettagli sui tool invocati e sull'analisi completa delle singole run sono riportati nella relazione del Project Work.

## Convenzione di nomenclatura

Ogni scenario è associato a un nome file base con prefisso dell'ambiente (es. `groq_01_catalogo_camere_servizi.png`). Per i turni che richiedono più schermate, il file è suddiviso con un suffisso alfabetico progressivo.

## Note generali

* **Errori e anomalie emersi nei test:** eventuali difetti o comportamenti anomali visibili negli screenshot sono segnalati nella colonna `Note` del rispettivo `scenari_e2e.csv`. Le cause e gli interventi correttivi su interfaccia e orchestrazione dell'agente emersi dalle batterie E2E sono documentati nella relazione del Project Work e tracciati nella cronologia del repository.
* **Privacy:** negli screenshot l'utente autenticato compare solo tramite iniziali e i dati della carta di garanzia in `T07` sono fittizi/demo (`4242...`).
* **Documentazione e analisi:** i consumi di token, le metriche di latenza e i confronti tra ambienti sono documentati nel PDF del Project Work.
