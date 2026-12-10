"""Deterministic narrative generation.

Reports and the no-AI fallback use these functions. They only restate engine
output: no component names or consequences are invented.
"""
from __future__ import annotations


def describe_result(result: dict) -> str:
    counts = result["counts"]
    impact = result["impact"]
    scenario = result["scenario_name"]
    initial = ", ".join(i["component_name"] for i in result["initial_conditions"]) or "none"
    ops = [o for o in result["operations"] if o["affected"]]
    lines = [
        f"Scenario '{scenario}' began with: {initial}.",
        (
            f"The deterministic engine evaluated {counts['total_components']} modelled "
            f"components and changed {counts['affected_components']} of them "
            f"({counts['failed_components']} unavailable, {counts['degraded_components']} degraded). "
            f"Impact classification: {impact['classification']}."
        ),
    ]
    if ops:
        lines.append(
            "Affected business operations: "
            + "; ".join(f"{o['name']} ({o['criticality']}, {o['state']})" for o in ops)
            + "."
        )
    else:
        lines.append("No business operation became unavailable or degraded.")
    if result.get("preserved_alternatives"):
        preserved = result["preserved_alternatives"]
        lines.append(
            f"{len(preserved)} requirement group(s) stayed satisfied through an alternative "
            "provider despite a failed dependency: "
            + "; ".join(
                f"{p['component_name']} via group '{p['group_key']}'"
                for p in preserved[:6]
            )
            + "."
        )
    if result.get("assumptions"):
        lines.append("Assumptions: " + " ".join(result["assumptions"]))
    return " ".join(lines)


def describe_paths(result: dict, limit: int = 8) -> list[str]:
    lines = []
    for path in result["propagation_paths"][:limit]:
        lines.append(f"{path['path_names'][0]} → ... → {path['component_name']}: {path['explanation']}")
    return lines


def executive_summary(result: dict, findings: list[dict] | None = None) -> str:
    impact = result["impact"]["classification"]
    counts = result["counts"]
    parts = [
        f"{impact} impact scenario '{result['scenario_name']}': "
        f"{counts['affected_operations']} of {counts['business_operations']} modelled business "
        f"operations affected and {counts['affected_components']} components changed state."
    ]
    if findings:
        critical = [f for f in findings if f["severity"] == "critical"]
        parts.append(
            f"The current model contains {len(findings)} resilience finding(s), "
            f"{len(critical)} of them critical."
        )
    return " ".join(parts)
