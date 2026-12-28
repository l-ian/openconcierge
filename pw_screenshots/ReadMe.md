# End-to-End (E2E) Test Visual Evidence (`T01`–`T12`) — OpenConcierge

*[Leggi in italiano](LeggiMi.md)*

This folder collects the screenshots from the End-to-End (E2E) test runs of the **OpenConcierge (Grand Hotel Partenope)** application supporting the Project Work.

The captures are stored in the repository because they cannot all fit inside the final report PDF. The summary charts (`consumo_token_groq.png`, `consumo_token_debian_cpu.png`, `consumo_token_windows_gpu.png`, and `confronto_ambienti.png`) are tracked in `docs/pw_latex/fig/` so the LaTeX sources remain self-contained and compilable.

## Folder Structure

```text
pw_screenshots/
├── LeggiMi.md               # Italian documentation
├── ReadMe.md                # English documentation
├── debian_cpu/              # E2E evidence — Debian CPU (offline)
│   ├── scenari_e2e.csv      # Scenario mapping (T01–T12), prompts, files, and notes
│   └── *.png                # Screenshots (1920×1080, 8-bit RGBA PNG)
├── groq/                    # E2E evidence — Groq (cloud)
│   ├── scenari_e2e.csv      # Scenario mapping (T01–T12), prompts, files, and notes
│   └── *.png                # Screenshots (1920×1080, 8-bit RGBA PNG)
└── windows_gpu/             # E2E evidence — Windows GT 1030 (offline)
    ├── scenari_e2e.csv      # Scenario mapping (T01–T12), prompts, files, and notes
    └── *.png                # Screenshots (1920×1080, 8-bit RGBA PNG)
```

## Scenario Mapping (`scenari_e2e.csv`)

Each environment subfolder includes its own **`scenari_e2e.csv`** file, mapping scenarios `T01`–`T12` to test phase, language, authentication state, test type, user prompt, screenshot filenames, and optional notes on errors or anomalies observed during execution. Invoked tools and detailed run-level evaluations are documented in the Project Work report.

## Naming Convention

Each scenario is mapped to a base filename prefixed with the target environment (e.g., `groq_01_catalogo_camere_servizi.png`). For turns spanning multiple screens, files are split using a sequential alphabetic suffix.

## General Notes

* **Errors and anomalies found during testing:** any defects or unexpected behaviors visible in the screenshots are flagged in the `Note` column of each `scenari_e2e.csv`. Root causes and resulting UI or agent-orchestration fixes from the E2E runs are documented in the Project Work report and tracked in the repository history.
* **Privacy:** authenticated users appear only as initials, and payment card details used in `T07` are dummy/demo data (`4242...`).
* **Report and metrics:** token consumption, latency metrics, and cross-environment comparisons are documented in the Project Work PDF.
