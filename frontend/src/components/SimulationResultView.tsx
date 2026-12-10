import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { Badge, Button, Card, Tabs } from "./ui";
import { impactTone, severityTone, statusTone } from "../lib/format";
import type { SimulationResult } from "../types";

export default function SimulationResultView({ result }: { result: SimulationResult }) {
  const [expanded, setExpanded] = useState<string | null>(null);

  const counts = result.counts;

  return (
    <div className="space-y-6">
      <div className="grid gap-3 md:grid-cols-4">
        <div className="rounded-xl border border-border bg-panel p-4">
          <div className="label">Impact</div>
          <div className={`mt-2 text-lg font-semibold ${impactTone(result.impact.classification).split(" ").pop()}`}>
            {result.impact.classification}
          </div>
          <div className="mt-1 text-xs text-muted">{result.impact.rule}</div>
        </div>
        <div className="rounded-xl border border-border bg-panel p-4">
          <div className="label">Affected components</div>
          <div className="mt-2 text-2xl font-semibold text-slate-100">{counts.affected_components}</div>
          <div className="mt-1 text-xs text-muted">{counts.failed_components} unavailable · {counts.degraded_components} degraded · {counts.unaffected_components} unchanged</div>
        </div>
        <div className="rounded-xl border border-border bg-panel p-4">
          <div className="label">Business operations</div>
          <div className="mt-2 text-2xl font-semibold text-slate-100">{counts.affected_operations}</div>
          <div className="mt-1 text-xs text-muted">of {counts.business_operations} modelled</div>
        </div>
        <div className="rounded-xl border border-border bg-panel p-4">
          <div className="label">Propagation depth</div>
          <div className="mt-2 text-2xl font-semibold text-slate-100">{counts.max_depth}</div>
          <div className="mt-1 text-xs text-muted">{counts.directly_affected} direct · {counts.indirectly_affected} indirect</div>
        </div>
      </div>

      <Card title="Impact factors" subtitle="Deterministic inputs to the classification">
        <div className="grid gap-2 md:grid-cols-2">
          {result.impact.factors.map((factor: any) => (
            <div key={factor.label} className="rounded-lg border border-border bg-surface/50 p-3">
              <div className="flex items-center justify-between">
                <span className="text-sm text-slate-100">{factor.label}</span>
                <span className="text-sm font-semibold text-accent">{factor.value}</span>
              </div>
              <div className="mt-1 text-xs text-muted">{factor.detail}</div>
            </div>
          ))}
        </div>
      </Card>

      <Tabs
        tabs={[
          {
            id: "components",
            label: "Components",
            content: (
              <Card>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="text-left text-xs uppercase tracking-wider text-muted">
                        <th className="pb-3">Component</th>
                        <th className="pb-3">Type</th>
                        <th className="pb-3">Criticality</th>
                        <th className="pb-3">Baseline</th>
                        <th className="pb-3">Result</th>
                        <th className="pb-3">Depth</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {result.components.map((component: any) => (
                        <tr key={component.id} className={component.affected ? "bg-warning/5" : ""}>
                          <td className="py-2">
                            <button
                              className="text-left text-slate-100 hover:text-accent"
                              onClick={() => setExpanded(expanded === component.id ? null : component.id)}
                            >
                              <span className="inline-flex items-center gap-1">
                                {expanded === component.id ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                                {component.name}
                              </span>
                            </button>
                            {expanded === component.id && component.cause ? (
                              <div className="mt-1 text-xs text-muted">{component.cause.reason}</div>
                            ) : null}
                          </td>
                          <td className="py-2 text-muted">{component.type.replace(/_/g, " ")}</td>
                          <td className="py-2">
                            <Badge tone={component.criticality === "critical" ? "danger" : "neutral"}>{component.criticality}</Badge>
                          </td>
                          <td className="py-2">
                            <span className={`badge ${statusTone(component.baseline_state)}`}>{component.baseline_state}</span>
                          </td>
                          <td className="py-2">
                            <span className={`badge ${statusTone(component.state)}`}>{component.state}</span>
                            {component.is_initial ? <Badge tone="danger" className="ml-1">initial</Badge> : null}
                          </td>
                          <td className="py-2 text-muted">{component.depth || "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>
            ),
          },
          {
            id: "operations",
            label: "Operations",
            content: (
              <Card>
                {result.operations.length === 0 ? (
                  <p className="text-sm text-muted">No business operations are modelled in this environment.</p>
                ) : (
                  <div className="space-y-2">
                    {result.operations.map((operation: any) => (
                      <div key={operation.id} className="rounded-lg border border-border bg-surface/50 p-3">
                        <div className="flex items-center justify-between">
                          <span className="text-sm font-medium text-slate-100">{operation.name}</span>
                          <div className="flex items-center gap-2">
                            <Badge tone={operation.criticality === "critical" ? "danger" : "neutral"}>{operation.criticality}</Badge>
                            <span className={`badge ${statusTone(operation.state)}`}>{operation.state}</span>
                          </div>
                        </div>
                        {operation.path_names?.length ? (
                          <div className="mt-2 text-xs text-muted">
                            Path: {operation.path_names.join(" → ")}
                          </div>
                        ) : null}
                        {operation.affected && operation.cause ? (
                          <div className="mt-1 text-xs text-muted">{operation.cause.reason}</div>
                        ) : null}
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            ),
          },
          {
            id: "paths",
            label: "Propagation paths",
            content: (
              <Card>
                {result.propagation_paths.length === 0 ? (
                  <p className="text-sm text-muted">No propagation paths were recorded.</p>
                ) : (
                  <div className="space-y-3">
                    {result.propagation_paths.map((path: any) => (
                      <div key={path.component_id} className="rounded-lg border border-border bg-surface/50 p-3">
                        <div className="text-sm font-medium text-slate-100">{path.component_name}</div>
                        <div className="mt-1 font-mono text-xs text-muted">{path.path_names.join(" → ")}</div>
                        <div className="mt-1 text-xs text-slate-300">{path.explanation}</div>
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            ),
          },
          {
            id: "redundancy",
            label: "Preserved alternatives",
            content: (
              <Card>
                {result.preserved_alternatives.length === 0 ? (
                  <p className="text-sm text-muted">No requirement group survived through an alternative provider.</p>
                ) : (
                  <div className="space-y-2">
                    {result.preserved_alternatives.map((item: any, index: number) => (
                      <div key={index} className="rounded-lg border border-border bg-surface/50 p-3">
                        <div className="text-sm text-slate-100">
                          {item.component_name} · group {item.group_key} ({item.policy})
                        </div>
                        <div className="mt-1 text-xs text-muted">{item.explanation}</div>
                        <div className="mt-2 text-xs text-muted">
                          Failed: {item.failed_providers.map((p: any) => p.name).join(", ")} · Available: {item.available_providers.map((p: any) => p.name).join(", ")}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            ),
          },
        ]}
      />

      {result.assumptions?.length ? (
        <Card title="Assumptions" subtitle="Inputs the engine had to infer">
          <ul className="list-disc space-y-1 pl-5 text-sm text-muted">
            {result.assumptions.map((assumption: string, i: number) => <li key={i}>{assumption}</li>)}
          </ul>
        </Card>
      ) : null}

      {result.validation_warnings?.length ? (
        <Card title="Validation warnings" subtitle="Graph issues noted during simulation">
          <ul className="list-disc space-y-1 pl-5 text-sm text-warning">
            {result.validation_warnings.map((warning: any, i: number) => <li key={i}>{warning.message}</li>)}
          </ul>
        </Card>
      ) : null}

      {result.recovered_components?.length ? (
        <Card title="Recovery" subtitle="Components restored by the scenario">
          <div className="space-y-2">
            {result.recovered_components.map((item: any) => (
              <div key={item.id} className="rounded-lg border border-border bg-surface/50 p-3 text-sm">
                {item.name}: {item.state_before} → {item.state_after}
              </div>
            ))}
          </div>
        </Card>
      ) : null}
    </div>
  );
}
