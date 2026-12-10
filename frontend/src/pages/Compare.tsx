import { useEffect, useState } from "react";
import { api } from "../api";
import { Badge, Button, Card, EmptyState, Select } from "../components/ui";
import { impactTone } from "../lib/format";
import type { SimulationRun, Workspace } from "../types";

export default function Compare() {
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [environmentId, setEnvironmentId] = useState("");
  const [runs, setRuns] = useState<SimulationRun[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [comparison, setComparison] = useState<any>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    api.get("/workspace").then((d: Workspace) => {
      setWorkspace(d);
      setEnvironmentId(d.default_environment_id);
    });
    api.get("/simulations").then((d) => setRuns(d.items));
  }, []);

  async function compare() {
    if (selected.length < 2) return;
    setLoading(true);
    try {
      setComparison(await api.post("/simulations/compare", { simulation_ids: selected }));
    } finally {
      setLoading(false);
    }
  }

  function toggle(id: string) {
    setSelected((current) => (current.includes(id) ? current.filter((v) => v !== id) : [...current, id]));
  }

  return (
    <div className="space-y-6">
      <header>
        <div className="label">Scenario comparison</div>
        <h1 className="mt-1 text-3xl font-semibold text-slate-100">Compare failure outcomes</h1>
        <p className="mt-1 text-sm text-muted">
          Select two or more stored simulations to see how affected components, operations and propagation paths differ.
        </p>
      </header>

      <Card title="Select simulations" subtitle={`${selected.length} selected`}>
        <div className="grid gap-2 md:grid-cols-2">
          {runs.map((run) => (
            <button
              key={run.id}
              onClick={() => toggle(run.id)}
              className={`rounded-lg border px-3 py-2 text-left text-sm transition ${
                selected.includes(run.id)
                  ? "border-accent bg-accent/10 text-slate-100"
                  : "border-border bg-surface/50 text-muted hover:border-accent/40"
              }`}
            >
              <div className="font-medium">{run.name}</div>
              <div className="text-xs text-muted">{run.affected_components} components · {run.affected_operations} operations</div>
            </button>
          ))}
        </div>
        <div className="mt-4 flex gap-2">
          <Button onClick={compare} disabled={selected.length < 2} loading={loading}>
            Compare
          </Button>
          <Button variant="ghost" onClick={() => setSelected([])}>Clear</Button>
        </div>
      </Card>

      {comparison ? (
        <>
          <Card title="Summary">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs uppercase tracking-wider text-muted">
                    <th className="pb-3">Scenario</th>
                    <th className="pb-3">Impact</th>
                    <th className="pb-3">Affected components</th>
                    <th className="pb-3">Affected operations</th>
                    <th className="pb-3">Critical affected</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {comparison.simulations.map((sim: any) => (
                    <tr key={sim.simulation_id}>
                      <td className="py-2 text-slate-100">{sim.name}</td>
                      <td className="py-2"><Badge className={impactTone(sim.impact)} tone="neutral">{sim.impact}</Badge></td>
                      <td className="py-2">{sim.affected_components}</td>
                      <td className="py-2">{sim.affected_operations}</td>
                      <td className="py-2">{sim.critical_affected}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {comparison.graph_versions_differ ? (
              <p className="mt-3 text-xs text-warning">Graph versions differ between runs; differences may reflect infrastructure edits.</p>
            ) : null}
          </Card>

          <Card title="Component state matrix" subtitle={`${comparison.differences.differing_components} components differ`}>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs uppercase tracking-wider text-muted">
                    <th className="pb-3">Component</th>
                    {comparison.simulations.map((sim: any) => (
                      <th key={sim.simulation_id} className="pb-3">{sim.name}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {comparison.component_matrix.map((row: any) => (
                    <tr key={row.id} className={row.differing ? "bg-warning/5" : ""}>
                      <td className="py-2 text-slate-100">{row.name}</td>
                      {row.states.map((state: any, index: number) => (
                        <td key={index} className="py-2">
                          <span className={`badge ${state[1] ? "border-warning/40 bg-warning/10 text-warning" : "border-border bg-elevated text-muted"}`}>
                            {state[0]}
                          </span>
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <Card title="Business operation matrix" subtitle={`${comparison.differences.differing_operations} operations differ`}>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs uppercase tracking-wider text-muted">
                    <th className="pb-3">Operation</th>
                    {comparison.simulations.map((sim: any) => (
                      <th key={sim.simulation_id} className="pb-3">{sim.name}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {comparison.operation_matrix.map((row: any) => (
                    <tr key={row.id} className={row.differing ? "bg-warning/5" : ""}>
                      <td className="py-2 text-slate-100">{row.name}</td>
                      {row.states.map((state: string, index: number) => (
                        <td key={index} className="py-2">
                          <span className={`badge ${state === "unavailable" ? "border-danger/40 bg-danger/10 text-danger" : state === "degraded" ? "border-warning/40 bg-warning/10 text-warning" : "border-success/40 bg-success/10 text-success"}`}>
                            {state}
                          </span>
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          {comparison.preserved_alternatives?.length ? (
            <Card title="Redundancies that preserved availability">
              <div className="space-y-2">
                {comparison.preserved_alternatives.map((item: any, index: number) => (
                  <div key={index} className="rounded-lg border border-border bg-surface/50 p-3 text-sm">
                    <span className="font-medium text-slate-100">{item.component_name}</span>
                    <span className="text-muted"> · group {item.group_key}</span>
                    <p className="mt-1 text-xs text-muted">{item.explanation}</p>
                  </div>
                ))}
              </div>
            </Card>
          ) : null}
        </>
      ) : runs.length < 2 ? (
        <EmptyState title="Not enough runs" description="Run at least two scenarios before comparing them." />
      ) : null}
    </div>
  );
}
