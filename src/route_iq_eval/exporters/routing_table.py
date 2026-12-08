from __future__ import annotations

import csv
import json
from pathlib import Path

from route_iq_eval.contracts.models import RoutingTable


def write_json(table: RoutingTable, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(table.model_dump_json(indent=2), encoding="utf-8")


def write_csv(table: RoutingTable, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "task",
                "slot",
                "model_id",
                "provider",
                "quality_score",
                "mean_cost_usd",
                "mean_latency_ms",
                "eligible",
                "reason",
            ]
        )
        for task, entry in table.tasks.items():
            for slot, row in entry.slots.items():
                writer.writerow(
                    [
                        task.value,
                        slot.value,
                        row.model_id or "",
                        row.provider or "",
                        row.quality_score if row.quality_score is not None else "",
                        row.mean_cost_usd if row.mean_cost_usd is not None else "",
                        row.mean_latency_ms if row.mean_latency_ms is not None else "",
                        row.eligible,
                        row.reason or "",
                    ]
                )


def write_markdown(table: RoutingTable, path: Path) -> None:
    lines = [
        f"# Route-iQ routing table (`{table.eval_run_id}`)",
        "",
        f"- Generated: {table.generated_at.isoformat()}",
        f"- Budget: ${table.budget_usd:.2f}",
        f"- Actual cost: ${table.actual_cost_usd:.6f} ({table.cost_completeness})",
        f"- Pricing snapshot: {table.pricing_snapshot_id}",
        "",
    ]
    for task, entry in table.tasks.items():
        lines.append(f"## {task.value}")
        lines.append("")
        lines.append("| Slot | Model | Quality | Mean cost (USD) | Mean latency (ms) | Why |")
        lines.append("|---|---|---|---|---|---|")
        for slot, row in entry.slots.items():
            lines.append(
                f"| {slot.value} | {row.model_id or '—'} | "
                f"{_fmt(row.quality_score)} | {_fmt(row.mean_cost_usd)} | "
                f"{_fmt(row.mean_latency_ms)} | {row.reason or ''} |"
            )
        if entry.excluded:
            lines.append("")
            lines.append("Excluded:")
            for item in entry.excluded:
                lines.append(f"- `{item.get('model_id')}`: {item.get('reason')}")
        lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def _fmt(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.4f}"


def dump_table(table: RoutingTable, directory: Path) -> None:
    write_json(table, directory / "routing_table.json")
    write_csv(table, directory / "routing_table.csv")
    write_markdown(table, directory / "routing_table.md")
    (directory / "routing_table.min.json").write_text(
        json.dumps(table.model_dump(mode="json"), separators=(",", ":")),
        encoding="utf-8",
    )
