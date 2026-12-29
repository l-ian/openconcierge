# Sanitized E2E Agent Traces (`T01`–`T12`) — OpenConcierge

*[Leggi in italiano](LeggiMi.md)*

This folder stores the JSONL agent execution traces collected during the End-to-End (E2E) test suite (`T01`–`T12`) across the three evaluation environments, enabling full reproducibility of the token and latency charts included in the Project Work report.

## Files

* `trace_groq.jsonl` — Groq cloud (`openai/gpt-oss-120b`), 12 scenarios (`T01`–`T12`).
* `trace_debian_cpu.jsonl` — Debian CPU offline (`qwen2.5:7b-cpu`), 12 scenarios including the two documented retries on `T07` and `T08`.
* `trace_windows_gpu.jsonl` — Windows GT 1030 GPU offline (`qwen2.5:7b`), 12 scenarios in a single session.

## Privacy and Sanitization Notice

The trace files committed in this directory have been **cleaned and sanitized for privacy and scope hygiene** prior to publication:

* **Credential and PII redaction:** email addresses recorded in authentication events (`direct_auth`) were replaced with the RFC 2606 placeholder `redacted@example.invalid`, and passwords remain masked (`***`). User display names use dummy initials (`M R`), and payment confirmation references (`card_last4: "4242"`) correspond to synthetic demo card data.
* **Removal of unrelated sessions and cleanup events:** exploratory runs, network-error trials outside the `T01`–`T12` suite, and post-test account deletion events were stripped so each file strictly reflects the evaluated E2E test battery.
* **Metric integrity:** timestamps, session identifiers, tool call sequences, and input/output token counts for all evaluated turns were left unmodified.

## Regenerating the Report Charts

Requires the documentation dependencies (not included in the app's `requirements.txt`): `pip install -r requirements-docs.txt`.

From the repository root:

```bash
python3 scripts/generate_charts.py \
  --groq docs/e2e_traces/trace_groq.jsonl \
  --debian docs/e2e_traces/trace_debian_cpu.jsonl \
  --windows docs/e2e_traces/trace_windows_gpu.jsonl \
  --debian-retries sum
```
