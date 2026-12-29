"""Generate E2E token consumption and latency charts for OpenConcierge.

This script parses JSONL agent trace logs from the three evaluation environments
(Groq cloud, Windows GT 1030 GPU, and Debian CPU) across the 12-scenario E2E
test suite (T01-T12) and exports four publication-ready PNG charts for the
Project Work LaTeX report:
  - consumo_token_groq.png
  - consumo_token_windows_gpu.png
  - consumo_token_debian_cpu.png
  - confronto_ambienti.png

Note:
  Chart titles, axis labels, legends, and number formatting intentionally use
  Italian conventions to match the report language.

Example:
  python3 scripts/generate_charts.py \\
    --groq logs/trace_groq.jsonl \\
    --debian logs/trace_debian_cpu.jsonl \\
    --windows logs/trace_windows_gpu.jsonl \\
    --debian-retries sum
"""

import argparse
import json
from datetime import datetime
from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib.ticker as ticker
import numpy as np

# Shared palette aligned with the Grand Hotel Partenope / report visual theme
BG = "#F8F5EE"
NAVY = "#162944"
GOLD = "#C49B52"
GOLD_EDGE = "#9E7B3B"
CRIMSON = "#A62626"
TEAL = "#2F6F73"
SPINE = "#C8C2B8"


def parse_turns(trace_path: Path):
    """Parse a JSONL trace file and return per-turn token and latency records.

    Turn latency is measured from the latest `user_message` event to the
    corresponding `turn_completed` event within the same `session_id`.
    """
    turns = []
    last_user_ts = {}
    with trace_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            ev = json.loads(line)
            sid = ev.get("session_id")
            if ev.get("event") == "user_message":
                last_user_ts[sid] = datetime.fromisoformat(ev["timestamp"])
            elif ev.get("event") == "turn_completed":
                t_end = datetime.fromisoformat(ev["timestamp"])
                t_start = last_user_ts.get(sid, t_end)
                turns.append(
                    {
                        "ts": ev["timestamp"],
                        "session_id": sid,
                        "action": ev.get("action", "chat"),
                        "tool": ev.get("action") != "chat",
                        "in": int(ev["input_tokens"]),
                        "out": int(ev["output_tokens"]),
                        "latency": (t_end - t_start).total_seconds(),
                        "retry": False,
                    }
                )
    return turns


def extract_groq(path: Path):
    """Extract the official 12-turn Groq E2E run (excluding earlier/later tests)."""
    turns = [
        t for t in parse_turns(path)
        if t["session_id"] == "c017c1b9a6db4ba78636229e5ca56874"
        and "2026-12-22T14:35:00" <= t["ts"] <= "2026-12-22T15:31:00"
    ]
    assert len(turns) == 12, f"Groq: expected 12 turns, found {len(turns)}"
    return turns


def extract_windows(path: Path):
    """Extract the clean single-session 12-turn Windows GT 1030 E2E run."""
    turns = parse_turns(path)
    assert len(turns) == 12, f"Windows GPU: expected 12 turns, found {len(turns)}"
    return turns


def extract_debian(path: Path, retries: str = "sum"):
    """Extract the 12 Debian CPU scenarios, handling retries on T07 and T08.

    The raw trace includes an extra post-suite `delete_account` cleanup turn
    (filtered out) and two retried scenarios (T07 and T08, indices 6-7 and 8-9).
    When `retries="sum"`, both attempts are summed to reflect actual resource
    usage; when `retries="last"`, only the resolving attempt is kept.
    """
    all_turns = [t for t in parse_turns(path) if t["action"] != "delete_account"]
    assert len(all_turns) == 14, f"Debian CPU: expected 14 turns, found {len(all_turns)}"

    def combine(t1, t2):
        if retries == "last":
            return {**t2, "retry": True}
        return {
            **t2,
            "in": t1["in"] + t2["in"],
            "out": t1["out"] + t2["out"],
            "latency": t1["latency"] + t2["latency"],
            "tool": t1["tool"] or t2["tool"],
            "retry": True,
        }

    return (
        all_turns[0:6]
        + [combine(all_turns[6], all_turns[7]), combine(all_turns[8], all_turns[9])]
        + all_turns[10:14]
    )


def fmt_int(n: int) -> str:
    """Format an integer with Italian thousands separators (e.g., 46678 -> '46.678')."""
    return f"{n:,}".replace(",", ".")


def fmt_dec(val: float, decimals: int = 1) -> str:
    """Format a float using Italian locale separators (e.g., 1731.6 -> '1.731,6')."""
    return f"{val:,.{decimals}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def phase_bg(xi: int) -> str:
    """Return the background tint color for the test phase of scenario index `xi`."""
    if xi <= 5:
        return "#FDFBF7"  # Phase A: Guest (IT), T01-T06
    if xi <= 10:
        return "#FAF5EA"  # Phase B: Authenticated (IT), T07-T11
    return "#F3F6FA"      # Phase C: English switch (EN), T12


def style_axes(ax):
    """Apply consistent phase shading, vertical dividers, grid, and spine styling."""
    ax.set_facecolor("#FFFFFF")
    # Lock x-limits to bar edges so phase background spans cover the full plot width
    ax.set_xlim(-0.5, 11.5)
    ax.axvspan(-0.5, 5.5, color="#FDFBF7", zorder=0)
    ax.axvspan(5.5, 10.5, color="#FAF5EA", zorder=0)
    ax.axvspan(10.5, 11.5, color="#F3F6FA", zorder=0)
    ax.axvline(5.5, color=GOLD, linestyle=":", linewidth=1.6, zorder=1)
    ax.axvline(10.5, color=NAVY, linestyle=":", linewidth=1.6, zorder=1)
    ax.yaxis.grid(True, color="#E4DFD5", linestyle="--", linewidth=0.8, zorder=0)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(SPINE)
    ax.spines["bottom"].set_color(SPINE)


def plot_single_env(
    turns,
    title: str,
    out_path: Path,
    extra_footnote: str = "",
    ymax1: int = 9400,
    ymax2: int = 1080,
):
    """Render a two-panel token breakdown chart for a single test environment.

    Top panel: stacked input + output tokens per scenario.
    Bottom panel: output tokens per scenario with the suite-wide mean line.
    Fixed default y-axis limits keep visual scales comparable across environments.
    """
    labels = [f"T{i:02d}" for i in range(1, 13)]
    x = np.arange(len(labels))
    inp = np.array([t["in"] for t in turns])
    out = np.array([t["out"] for t in turns])
    tot = inp + out
    mean_out = float(out.mean())

    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(13.5, 8.2), sharex=True,
        gridspec_kw={"height_ratios": [2.2, 1.0], "hspace": 0.12},
        facecolor=BG,
    )
    for ax in (ax1, ax2):
        style_axes(ax)

    # Top panel: stacked input/output token bars
    ax1.bar(x, inp, width=0.62, color=NAVY, label="Token in ingresso (input)", zorder=3)
    ax1.bar(x, out, width=0.62, bottom=inp, color=GOLD, label="Token in uscita (output)", zorder=3)

    ax1.set_ylim(0, max(ymax1, int(tot.max() * 1.16)))
    ax1.set_ylabel("Token totali per turno", fontsize=11, color="#1F1F1F")
    ax1.legend(
        loc="upper left", bbox_to_anchor=(0.01, 0.90), frameon=True,
        facecolor="#FFFFFF", edgecolor="#DDD6C9", fontsize=10,
    )

    y1_top = ax1.get_ylim()[1]
    for xi, t, turn in zip(x, tot, turns):
        # Annotate tool-calling turns (*) and retried scenarios (†)
        marks = ("*" if turn["tool"] else "") + ("†" if turn["retry"] else "")
        ax1.text(xi, t + y1_top * 0.014, f"{fmt_int(int(t))}{marks}",
                 ha="center", va="bottom", fontsize=9.2, color="#2B2B2B", zorder=5)

    ax1.text(2.5, y1_top * 0.94, "Fase A: Ospite (IT)", ha="center", va="center",
             fontsize=10.5, color="#6B655B")
    ax1.text(8.0, y1_top * 0.94, "Fase B: Autenticato (IT)", ha="center", va="center",
             fontsize=10.5, color="#9A742B")
    ax1.text(11.0, y1_top * 0.94, "Fase C\n(EN)", ha="center", va="center",
             fontsize=10, color=NAVY)

    # Bottom panel: output tokens and dashed mean reference line
    ax2.bar(x, out, width=0.62, color=GOLD, edgecolor=GOLD_EDGE, linewidth=0.9, zorder=3)
    ax2.axhline(
        mean_out, color=CRIMSON, linestyle="--", linewidth=1.6, zorder=4,
        label=f"Media output ({fmt_dec(mean_out)})",
    )

    y2_top = max(ymax2, int(out.max() * 1.18))
    ax2.set_ylim(0, y2_top)
    ax2.set_ylabel("Token output", fontsize=11, color="#1F1F1F")
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=10.5)
    ax2.legend(loc="upper right", frameon=True, facecolor="#FFFFFF",
               edgecolor="#DDD6C9", fontsize=10)

    for xi, o in zip(x, out):
        # Phase-matched opaque bbox keeps bar labels legible when intersecting the mean line
        ax2.text(
            xi, o + y2_top * 0.02, str(int(o)),
            ha="center", va="bottom", fontsize=9.0, color="#2B2B2B", zorder=6,
            bbox=dict(facecolor=phase_bg(int(xi)), edgecolor="none", alpha=0.92, pad=0.6),
        )

    fig.suptitle(title, fontsize=14, color="#1F1F1F", y=0.96)
    note = (
        "* Turno con chiamata a tool MCP. I turni di conferma HITL successivi "
        "(esecuzione deterministica) non consumano token LLM."
    )
    if extra_footnote:
        note += f"  {extra_footnote}"
    fig.text(0.04, 0.02, note, fontsize=8.8, color="#555555")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.subplots_adjust(left=0.08, right=0.98, top=0.90, bottom=0.09)
    fig.savefig(out_path, dpi=180, facecolor=BG)
    plt.close(fig)
    print(f"Saved: {out_path}")


def plot_comparison(groq, win, deb, out_path: Path, debian_retries: str):
    """Render a two-panel cross-environment comparison (tokens and log-scale latency)."""
    labels = [f"T{i:02d}" for i in range(1, 13)]
    x = np.arange(len(labels))
    w = 0.26

    tok_g = np.array([t["in"] + t["out"] for t in groq])
    tok_w = np.array([t["in"] + t["out"] for t in win])
    tok_d = np.array([t["in"] + t["out"] for t in deb])

    lat_g = np.array([t["latency"] for t in groq])
    lat_w = np.array([t["latency"] for t in win])
    lat_d = np.array([t["latency"] for t in deb])

    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(14.0, 9.0), sharex=True,
        gridspec_kw={"height_ratios": [1.05, 1.05], "hspace": 0.16},
        facecolor=BG,
    )
    for ax in (ax1, ax2):
        style_axes(ax)

    # Top panel: grouped total tokens (input + output)
    ax1.bar(x - w, tok_g, width=w, color=NAVY,
            label=f"Groq cloud — gpt-oss-120b (tot. {fmt_int(int(tok_g.sum()))})", zorder=3)
    ax1.bar(x, tok_w, width=w, color=GOLD,
            label=f"Windows GPU (GT 1030) — qwen2.5:7b (tot. {fmt_int(int(tok_w.sum()))})", zorder=3)
    ax1.bar(x + w, tok_d, width=w, color=TEAL,
            label=f"Debian CPU — qwen2.5:7b-cpu (tot. {fmt_int(int(tok_d.sum()))})", zorder=3)

    ymax1 = int(max(tok_g.max(), tok_w.max(), tok_d.max()) * 1.22)
    ax1.set_ylim(0, ymax1)
    ax1.set_ylabel("Token totali (input + output)", fontsize=11, color="#1F1F1F")
    ax1.legend(loc="upper left", bbox_to_anchor=(0.01, 0.90), frameon=True,
               facecolor="#FFFFFF", edgecolor="#DDD6C9", fontsize=9.5)

    ax1.text(2.5, ymax1 * 0.94, "Fase A: Ospite (IT)", ha="center", va="center",
             fontsize=10.5, color="#6B655B")
    ax1.text(8.0, ymax1 * 0.94, "Fase B: Autenticato (IT)", ha="center", va="center",
             fontsize=10.5, color="#9A742B")
    ax1.text(11.0, ymax1 * 0.94, "Fase C\n(EN)", ha="center", va="center",
             fontsize=10, color=NAVY)

    # Bottom panel: grouped turn latency on a log scale spanning sub-second cloud to CPU runs
    ax2.bar(x - w, lat_g, width=w, color=NAVY,
            label=f"Groq cloud — tot. {fmt_dec(float(lat_g.sum()))} s", zorder=3)
    ax2.bar(x, lat_w, width=w, color=GOLD,
            label=f"Windows GPU (GT 1030) — tot. {fmt_dec(float(lat_w.sum()))} s", zorder=3)
    ax2.bar(x + w, lat_d, width=w, color=TEAL,
            label=f"Debian CPU — tot. {fmt_dec(float(lat_d.sum()))} s", zorder=3)

    ax2.set_yscale("log")
    ax2.set_ylim(0.2, max(lat_d.max(), lat_w.max()) * 2.5)
    ax2.set_yticks([0.5, 1, 10, 100, 1000])
    ax2.yaxis.set_major_formatter(
        ticker.FuncFormatter(lambda v, _: fmt_int(int(v)) if v >= 1 else fmt_dec(v))
    )
    ax2.set_ylabel("Latenza turno (s, scala log)", fontsize=11, color="#1F1F1F")
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=10.5)
    ax2.legend(loc="upper right", frameon=True, facecolor="#FFFFFF",
               edgecolor="#DDD6C9", fontsize=9.5)

    for xi, lg, lw, ld in zip(x, lat_g, lat_w, lat_d):
        ax2.text(xi - w, lg * 1.12, fmt_dec(float(lg)), ha="center", va="bottom",
                 fontsize=7.6, color=NAVY, zorder=5)
        ax2.text(xi, lw * 1.12, f"{lw:.0f}", ha="center", va="bottom",
                 fontsize=7.6, color="#7A5A1E", zorder=5)
        ax2.text(xi + w, ld * 1.12, f"{ld:.0f}", ha="center", va="bottom",
                 fontsize=7.6, color="#1E4D50", zorder=5)

    fig.suptitle("Confronto ambienti E2E (T01–T12): consumo token e latenza",
                 fontsize=14, color="#1F1F1F", y=0.96)
    deb_note = (
        "Debian CPU include i due retry su T07 e T08; nuova sessione chat da T08."
        if debian_retries == "sum"
        else "Debian CPU mostra il solo turno risolutivo per T07 e T08; nuova sessione chat da T08."
    )
    fig.text(0.04, 0.02, f"Nota: {deb_note}", fontsize=9.0, color="#555555")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.subplots_adjust(left=0.08, right=0.98, top=0.90, bottom=0.09)
    fig.savefig(out_path, dpi=180, facecolor=BG)
    plt.close(fig)
    print(f"Saved: {out_path}")


def main():
    """Parse CLI arguments and generate all four E2E report charts."""
    p = argparse.ArgumentParser(
        description="Generate E2E token and latency charts from OpenConcierge JSONL traces."
    )
    p.add_argument("--groq", required=True, type=Path, help="Path to Groq JSONL trace file")
    p.add_argument("--debian", required=True, type=Path, help="Path to Debian CPU JSONL trace file")
    p.add_argument("--windows", required=True, type=Path, help="Path to Windows GPU JSONL trace file")
    p.add_argument(
        "--out-dir", default=Path("docs/pw_latex/fig"), type=Path,
        help="Output directory for generated PNG charts (default: docs/pw_latex/fig)",
    )
    p.add_argument(
        "--debian-retries", choices=["sum", "last"], default="sum",
        help="How to account for retried T07/T08 turns on Debian CPU ('sum' or 'last')",
    )
    args = p.parse_args()

    groq = extract_groq(args.groq)
    win = extract_windows(args.windows)
    deb = extract_debian(args.debian, retries=args.debian_retries)

    plot_single_env(
        groq,
        "Consumo token per scenario — Groq cloud · openai/gpt-oss-120b (batteria T01–T12)",
        args.out_dir / "consumo_token_groq.png",
    )
    plot_single_env(
        win,
        "Consumo token per scenario — Windows GPU (GT 1030) · qwen2.5:7b (batteria T01–T12)",
        args.out_dir / "consumo_token_windows_gpu.png",
    )

    deb_note = (
        "† Include il tentativo ripetuto (T07, T08); sessione azzerata prima di T08."
        if args.debian_retries == "sum"
        else "† Solo turno risolutivo dopo retry (T07, T08); sessione azzerata prima di T08."
    )
    plot_single_env(
        deb,
        "Consumo token per scenario — Debian CPU · qwen2.5:7b-cpu (batteria T01–T12)",
        args.out_dir / "consumo_token_debian_cpu.png",
        extra_footnote=deb_note,
    )
    plot_comparison(
        groq, win, deb,
        args.out_dir / "confronto_ambienti.png",
        debian_retries=args.debian_retries,
    )


if __name__ == "__main__":
    main()
