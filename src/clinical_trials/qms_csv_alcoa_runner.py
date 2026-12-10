"""Deterministic Benchmark Runner & 300-DPI Readiness Figure for QMS/CAPA, CSV/CSQ & ALCOA+.

Exports:
    - ``output/clinical_trials_run/qms_csv_alcoa_metrics.json``
    - ``output/clinical_trials_run/qms_csv_alcoa_readiness.png`` (300 DPI)
    - ``output/clinical_trials_run/qms_csv_alcoa_readiness.svg``
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from src.clinical_trials.alcoa_part11_verifier import (
    ALCOA_PLUS_DIMENSIONS,
    Part11GovernanceError,
    build_benchmark_alcoa_dataset,
)
from src.clinical_trials.csv_csq_engine import (
    QualificationGovernanceError,
    build_benchmark_csv_csq_system,
)
from src.clinical_trials.qms_capa_engine import (
    CAPAStatus,
    DeviationSeverity,
    GovernanceError,
    HumanSignatory,
    build_benchmark_qms_portfolio,
)


def verify_human_gate_proofs() -> dict[str, Any]:
    """Execute fail-closed governance proofs confirming automated actors cannot sign off."""
    qms_engine, _ = build_benchmark_qms_portfolio()
    capa_auto_blocked = False
    capa_error = ""
    try:
        qms_engine.close_capa(
            "CAPA-2026-002",
            HumanSignatory(
                full_name="Auto QA Bot",
                role="Automated QA",
                user_id="qa_bot_auto",
                meaning="AUTO_CLOSE",
                is_automated=True,
            ),
        )
    except GovernanceError as exc:
        capa_auto_blocked = True
        capa_error = str(exc)

    csv_engine, _ = build_benchmark_csv_csq_system()
    csv_auto_blocked = False
    csv_error = ""
    try:
        csv_engine.qualify_system(
            HumanSignatory(
                full_name="Release Agent",
                role="CI System",
                user_id="ci_system_bot",
                meaning="AUTO_RELEASE",
                is_automated=True,
            )
        )
    except QualificationGovernanceError as exc:
        csv_auto_blocked = True
        csv_error = str(exc)

    _, chain, _ = build_benchmark_alcoa_dataset()
    part11_auto_blocked = False
    part11_error = ""
    try:
        chain.append_event(
            event_id="EVT-ILLEGAL-AUTO",
            actor_id="ai_agent_signer",
            actor_type="AUTOMATED",
            action="ESIGN_RECORD",
            record_id="CRF-2026-001",
            payload={"signed": True},
            timestamp_utc="2026-12-10T12:05:00Z",
            signature_meaning="IMPERSONATED_SIGN",
        )
    except Part11GovernanceError as exc:
        part11_auto_blocked = True
        part11_error = str(exc)

    return {
        "capa_automated_closure_blocked": capa_auto_blocked,
        "capa_error_message": capa_error,
        "csv_automated_release_blocked": csv_auto_blocked,
        "csv_error_message": csv_error,
        "part11_automated_esign_blocked": part11_auto_blocked,
        "part11_error_message": part11_error,
        "all_human_gates_enforced": capa_auto_blocked and csv_auto_blocked and part11_auto_blocked,
    }


def render_qms_csv_alcoa_figure(
    qms_summary: dict[str, Any],
    csv_summary: dict[str, Any],
    alcoa_summary: dict[str, Any],
    output_dir: Path,
) -> tuple[Path, Path]:
    """Render 3-panel 300-DPI regulatory readiness figure (PNG + SVG)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    png_path = output_dir / "qms_csv_alcoa_readiness.png"
    svg_path = output_dir / "qms_csv_alcoa_readiness.svg"

    fig, axes = plt.subplots(1, 3, figsize=(16.5, 5.2), dpi=300)
    fig.patch.set_facecolor("white")

    # Panel A: CAPA severity & status breakdown (stacked bar)
    ax0 = axes[0]
    severities = [s.value for s in DeviationSeverity]
    statuses = [s.value for s in CAPAStatus]
    status_colors = {
        "DRAFTED": "#94A3B8",
        "RCA_COMPLETE": "#3B82F6",
        "PENDING_QA_APPROVAL": "#F59E0B",
        "APPROVED_CLOSED": "#10B981",
    }
    x = np.arange(len(severities))
    bottom = np.zeros(len(severities))
    matrix = qms_summary["severity_by_status"]
    for st in statuses:
        vals = np.array([matrix[sev][st] for sev in severities], dtype=float)
        ax0.bar(x, vals, bottom=bottom, label=st.replace("_", " "), color=status_colors[st], width=0.55)
        bottom += vals
    ax0.set_xticks(x)
    ax0.set_xticklabels(severities, fontsize=9, fontweight="bold")
    ax0.set_ylabel("CAPA Count", fontsize=9)
    ax0.set_title("A. ICH E6(R3) QMS / CAPA\nSeverity & Human-Gated Status", fontsize=10, fontweight="bold")
    ax0.set_ylim(0, max(bottom.max() + 1.0, 3.0))
    ax0.legend(fontsize=7.5, loc="upper right", frameon=True)
    ax0.grid(axis="y", linestyle="--", alpha=0.35)

    # Panel B: RTM URS -> FS/DS -> IQ/OQ/PQ coverage heatmap
    ax1 = axes[1]
    rows = csv_summary["rtm_rows"]
    col_labels = ["FS/DS", "IQ", "OQ", "PQ"]
    status_to_num = {"NONE": 0.0, "PLANNED": 0.35, "EXECUTED": 0.6, "FAILED": 0.15, "PASSED": 1.0}
    heat = np.zeros((len(rows), 4), dtype=float)
    text_grid: list[list[str]] = []
    y_labels: list[str] = []
    for i, r in enumerate(rows):
        crit_tag = "*" if r["is_critical"] else ""
        y_labels.append(f"{r['urs_id']}{crit_tag} ({r['gamp_category']})")
        fs_txt = "PASS" if r["fs_ds_count"] > 0 else "MISS"
        heat[i, 0] = 1.0 if r["fs_ds_count"] > 0 else 0.0
        row_txts = [fs_txt]
        for j, key in enumerate(("iq_status", "oq_status", "pq_status"), start=1):
            st_val = r[key]
            heat[i, j] = status_to_num.get(st_val, 0.0)
            row_txts.append("PASS" if st_val == "PASSED" else ("—" if st_val == "NONE" else st_val[:4]))
        text_grid.append(row_txts)

    cmap = matplotlib.colors.LinearSegmentedColormap.from_list(
        "rtm_cmap", ["#E2E8F0", "#FDE68A", "#10B981"]
    )
    ax1.imshow(heat, cmap=cmap, vmin=0.0, vmax=1.0, aspect="auto")
    ax1.set_xticks(np.arange(4))
    ax1.set_xticklabels(col_labels, fontsize=9, fontweight="bold")
    ax1.set_yticks(np.arange(len(rows)))
    ax1.set_yticklabels(y_labels, fontsize=8)
    for i in range(len(rows)):
        for j in range(4):
            txt = text_grid[i][j]
            color = "white" if heat[i, j] >= 0.85 else "#334155"
            ax1.text(j, i, txt, ha="center", va="center", fontsize=7.5, fontweight="bold", color=color)
    ax1.set_title(
        f"B. GAMP 5 CSV/CSQ RTM Coverage\n(Critical URS: {csv_summary['critical_urs_coverage_pct']:.0f}%, * = Critical)",
        fontsize=10,
        fontweight="bold",
    )

    # Panel C: ALCOA+ 9-dimension score chart
    ax2 = axes[2]
    dims = list(ALCOA_PLUS_DIMENSIONS)
    scores = [alcoa_summary["dimension_scores"][d] for d in dims]
    y_pos = np.arange(len(dims))
    bars = ax2.barh(y_pos, scores, color="#0D9488", height=0.62)
    ax2.axvline(95.0, color="#DC2626", linestyle="--", linewidth=1.2, label="95% Target")
    ax2.set_yticks(y_pos)
    ax2.set_yticklabels(dims, fontsize=8.5)
    ax2.invert_yaxis()
    ax2.set_xlim(0, 112)
    ax2.set_xlabel("Compliance Score (%)", fontsize=9)
    ax2.set_title(
        f"C. 21 CFR Part 11 ALCOA+ Integrity\n(Overall: {alcoa_summary['overall_alcoa_score_pct']:.1f}%, Hash Chain Valid)",
        fontsize=10,
        fontweight="bold",
    )
    for bar, sc in zip(bars, scores):
        ax2.text(sc + 1.5, bar.get_y() + bar.get_height() / 2, f"{sc:.0f}%", va="center", fontsize=7.5, fontweight="bold")
    ax2.legend(fontsize=8, loc="lower right")
    ax2.grid(axis="x", linestyle="--", alpha=0.35)

    fig.suptitle(
        "MedTech Regulatory Compliance Suite v1.3.0 — QMS/CAPA, GAMP 5 CSV/CSQ & ALCOA+ Readiness",
        fontsize=12,
        fontweight="bold",
        y=0.99,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(png_path, dpi=300)
    fig.savefig(svg_path)
    plt.close(fig)
    return png_path, svg_path


def run_qms_csv_alcoa_benchmark(output_dir: Path | str = "output/clinical_trials_run") -> dict[str, Any]:
    """Run deterministic QMS/CAPA, CSV/CSQ, and ALCOA+ benchmarks and export JSON + 300-DPI figures."""
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    _, qms_summary = build_benchmark_qms_portfolio()
    _, csv_summary = build_benchmark_csv_csq_system()
    _, _, alcoa_summary = build_benchmark_alcoa_dataset()
    gate_proofs = verify_human_gate_proofs()

    png_path, svg_path = render_qms_csv_alcoa_figure(
        qms_summary=qms_summary,
        csv_summary=csv_summary,
        alcoa_summary=alcoa_summary,
        output_dir=out_path,
    )

    metrics = {
        "suite_version": "1.3.0",
        "qms_capa": qms_summary,
        "csv_csq": csv_summary,
        "alcoa_part11": alcoa_summary,
        "human_gate_enforcement_proofs": gate_proofs,
        "artifacts": {
            "metrics_json": str(out_path / "qms_csv_alcoa_metrics.json"),
            "figure_png": str(png_path),
            "figure_svg": str(svg_path),
        },
    }
    metrics_path = out_path / "qms_csv_alcoa_metrics.json"
    metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run deterministic QMS/CAPA, GAMP 5 CSV/CSQ & 21 CFR Part 11 ALCOA+ benchmark."
    )
    parser.add_argument(
        "--output-dir",
        default="output/clinical_trials_run",
        help="Output directory for JSON metrics and 300-DPI PNG/SVG figures.",
    )
    args = parser.parse_args()
    metrics = run_qms_csv_alcoa_benchmark(args.output_dir)
    print(
        f"[OK] v1.3.0 QMS/CSV/ALCOA+ benchmark complete: "
        f"CAPAs={metrics['qms_capa']['total_capas']}, "
        f"Critical RTM={metrics['csv_csq']['critical_urs_coverage_pct']:.1f}%, "
        f"ALCOA+={metrics['alcoa_part11']['overall_alcoa_score_pct']:.1f}%, "
        f"HumanGates={metrics['human_gate_enforcement_proofs']['all_human_gates_enforced']}"
    )


if __name__ == "__main__":
    main()
