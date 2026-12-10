import { useEffect, useState } from "react";
import { Target } from "lucide-react";
import { api, buildQuery } from "../api";
import { Badge, Card, EmptyState, Select, Skeleton } from "../components/ui";
import { impactTone, prettyType } from "../lib/format";
import type { Workspace } from "../types";

export default function BlastRadius() {
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [environmentId, setEnvironmentId] = useState("");
  const [data, setData] = useState<any>(null);
  const [selected, setSelected] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get("/workspace").then((d: Workspace) => {
      setWorkspace(d);
      setEnvironmentId(d.default_environment_id);
    });
  }, []);

  useEffect(() => {
    if (!environmentId) return;
    setLoading(true);
    api.get(`/analysis/blast-radius${buildQuery({ environment_id: environmentId })}`)
      .then(setData)
      .finally(() => setLoading(false));
  }, [environmentId]);

  const rows = data?.ranking || [];

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div>
          <div className="label">Blast radius</div>
          <h1 className="mt-1 text-3xl font-semibold text-slate-100">Component impact ranking</h1>
          <p className="mt-1 text-sm text-muted">
            Each infrastructure component is failed independently in the deterministic engine. Ranking uses transparent, documented factors — not an objective risk score.
          </p>
        </div>
        <Select value={environmentId} onChange={(e) => setEnvironmentId(e.target.value)}>
          {(workspace?.environments || []).map((env) => (
            <option key={env.id} value={env.id}>{env.name}</option>
          ))}
        </Select>
      </header>

      {loading ? (
        <div className="space-y-2">{Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-12" />)}</div>
      ) : (
        <div className="grid gap-6 xl:grid-cols-[1fr_360px]">
          <Card className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs uppercase tracking-wider text-muted">
                    <th className="px-4 py-3">Rank</th>
                    <th className="px-4 py-3">Component</th>
                    <th className="px-4 py-3">Type</th>
                    <th className="px-4 py-3">Affected</th>
                    <th className="px-4 py-3">Operations</th>
                    <th className="px-4 py-3">Depth</th>
                    <th className="px-4 py-3">Impact</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {rows.map((row: any) => (
                    <tr
                      key={row.component_id}
                      onClick={() => setSelected(row)}
                      className={`cursor-pointer hover:bg-elevated/40 ${selected?.component_id === row.component_id ? "bg-elevated/60" : ""}`}
                    >
                      <td className="px-4 py-3 font-mono text-muted">{row.rank}</td>
                      <td className="px-4 py-3">
                        <div className="font-medium text-slate-100">{row.name}</div>
                        <div className="text-xs text-muted">{row.direct_dependents.length} direct dependents</div>
                      </td>
                      <td className="px-4 py-3 text-muted">{prettyType(row.type)}</td>
                      <td className="px-4 py-3 text-slate-100">{row.affected_components}</td>
                      <td className="px-4 py-3 text-slate-100">{row.operations_affected}</td>
                      <td className="px-4 py-3 text-muted">{row.max_depth}</td>
                      <td className="px-4 py-3">
                        <Badge className={impactTone(row.impact_classification)} tone="neutral">{row.impact_classification}</Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <div className="space-y-4">
            {selected ? (
              <Card title={selected.name} subtitle={prettyType(selected.type)}>
                <div className="space-y-3 text-sm">
                  <div className="flex items-center gap-2">
                    <Badge tone={selected.criticality === "critical" ? "danger" : "neutral"}>{selected.criticality}</Badge>
                    <span className="text-muted">{selected.owner || "Unowned"}</span>
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div className="rounded-lg border border-border bg-surface/50 p-2">
                      <div className="label">Affected</div>
                      <div className="text-lg font-semibold">{selected.affected_components}</div>
                    </div>
                    <div className="rounded-lg border border-border bg-surface/50 p-2">
                      <div className="label">Critical affected</div>
                      <div className="text-lg font-semibold">{selected.critical_affected}</div>
                    </div>
                    <div className="rounded-lg border border-border bg-surface/50 p-2">
                      <div className="label">Operations</div>
                      <div className="text-lg font-semibold">{selected.operations_affected}</div>
                    </div>
                    <div className="rounded-lg border border-border bg-surface/50 p-2">
                      <div className="label">Preserved</div>
                      <div className="text-lg font-semibold">{selected.preserved_alternatives}</div>
                    </div>
                  </div>
                  {selected.affected_operations.length > 0 ? (
                    <div>
                      <div className="label mb-1">Affected operations</div>
                      <div className="flex flex-wrap gap-1.5">
                        {selected.affected_operations.map((op: any) => (
                          <Badge key={op.id} tone={op.criticality === "critical" ? "danger" : "neutral"}>{op.name}</Badge>
                        ))}
                      </div>
                    </div>
                  ) : null}
                  {selected.critical_components_affected?.length ? (
                    <div>
                      <div className="label mb-1">Critical components affected</div>
                      <div className="text-xs text-muted">{selected.critical_components_affected.join(", ")}</div>
                    </div>
                  ) : null}
                  <div>
                    <div className="label mb-1">Ranking factors</div>
                    <div className="text-xs text-muted">{selected.exposure_factors.formula}</div>
                    <div className="mt-1 text-xs text-muted">{selected.exposure_factors.note}</div>
                  </div>
                </div>
              </Card>
            ) : (
              <EmptyState title="Select a component" description="Click a row to inspect its blast radius." />
            )}
            <Card title="Methodology" subtitle="How this ranking is produced">
              <p className="text-xs text-muted">{data?.methodology}</p>
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}
