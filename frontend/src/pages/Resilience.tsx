import { useEffect, useState } from "react";
import { ShieldAlert } from "lucide-react";
import { api, buildQuery } from "../api";
import { useToast } from "../components/Toast";
import { Badge, Button, Card, EmptyState, Select, Skeleton } from "../components/ui";
import { severityTone } from "../lib/format";
import type { Finding, Workspace } from "../types";

export default function Resilience() {
  const toast = useToast();
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [environmentId, setEnvironmentId] = useState("");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  useEffect(() => {
    api.get("/workspace").then((d: Workspace) => {
      setWorkspace(d);
      setEnvironmentId(d.default_environment_id);
    });
  }, []);

  async function load(env: string) {
    if (!env) return;
    setLoading(true);
    try {
      setData(await api.get(`/analysis/resilience${buildQuery({ environment_id: env })}`));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (environmentId) load(environmentId);
  }, [environmentId]);

  async function refresh() {
    setRefreshing(true);
    try {
      const result = await api.post(`/analysis/resilience/refresh${buildQuery({ environment_id: environmentId })}`);
      setData(result);
      toast.push("Resilience findings refreshed and persisted.", "success");
    } catch (e: any) {
      toast.push(e.message, "error");
    } finally {
      setRefreshing(false);
    }
  }

  const findings: Finding[] = data?.findings || [];

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div>
          <div className="label">Resilience analysis</div>
          <h1 className="mt-1 text-3xl font-semibold text-slate-100">Weaknesses and single points of failure</h1>
          <p className="mt-1 text-sm text-muted">
            Derived from the dependency graph and simulated single-component failures. Recommendations reference actual components.
          </p>
        </div>
        <div className="flex gap-2">
          <Select value={environmentId} onChange={(e) => setEnvironmentId(e.target.value)}>
            {(workspace?.environments || []).map((env) => (
              <option key={env.id} value={env.id}>{env.name}</option>
            ))}
          </Select>
          <Button variant="secondary" onClick={refresh} loading={refreshing}>Refresh findings</Button>
        </div>
      </header>

      {loading ? (
        <div className="space-y-2">{Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-20" />)}</div>
      ) : (
        <>
          <div className="grid gap-3 md:grid-cols-4">
            <div className="rounded-xl border border-border bg-panel p-4">
              <div className="label">Findings</div>
              <div className="mt-2 text-2xl font-semibold">{findings.length}</div>
            </div>
            <div className="rounded-xl border border-border bg-panel p-4">
              <div className="label">Critical</div>
              <div className="mt-2 text-2xl font-semibold text-danger">{data?.summary?.by_severity?.critical || 0}</div>
            </div>
            <div className="rounded-xl border border-border bg-panel p-4">
              <div className="label">High</div>
              <div className="mt-2 text-2xl font-semibold text-warning">{data?.summary?.by_severity?.high || 0}</div>
            </div>
            <div className="rounded-xl border border-border bg-panel p-4">
              <div className="label">Max chain depth</div>
              <div className="mt-2 text-2xl font-semibold">{data?.summary?.max_dependency_depth || 0}</div>
            </div>
          </div>

          {findings.length === 0 ? (
            <EmptyState title="No resilience findings" description="The current model has no detected weaknesses." />
          ) : (
            <div className="space-y-3">
              {findings.map((finding) => (
                <Card key={finding.id}>
                  <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
                    <div className="flex-1">
                      <div className="flex items-center gap-2">
                        <Badge className={severityTone(finding.severity)} tone="neutral">{finding.severity}</Badge>
                        <Badge tone="neutral">{finding.kind.replace(/_/g, " ")}</Badge>
                      </div>
                      <h3 className="mt-2 text-sm font-semibold text-slate-100">{finding.title}</h3>
                      {finding.component_name ? (
                        <p className="mt-1 text-xs text-muted">Component: {finding.component_name}</p>
                      ) : null}
                      {finding.detail?.why ? <p className="mt-2 text-sm text-slate-300">{finding.detail.why}</p> : null}
                      {finding.detail?.affected_operations?.length ? (
                        <p className="mt-2 text-xs text-muted">
                          Affected operations: {finding.detail.affected_operations.join(", ")}
                        </p>
                      ) : null}
                      {finding.detail?.dependents?.length ? (
                        <p className="mt-1 text-xs text-muted">
                          Direct dependents: {finding.detail.dependents.join(", ")}
                        </p>
                      ) : null}
                      {finding.detail?.cycle ? (
                        <p className="mt-1 text-xs text-muted">Cycle: {finding.detail.cycle.join(" → ")}</p>
                      ) : null}
                    </div>
                    <div className="max-w-md rounded-lg border border-border bg-surface/50 p-3 text-xs text-slate-300">
                      <div className="label mb-1">Recommendation</div>
                      {finding.detail?.recommendation}
                    </div>
                  </div>
                </Card>
              ))}
            </div>
          )}
          <Card title="Methodology" subtitle="How these findings are produced">
            <p className="text-xs text-muted">{data?.methodology}</p>
          </Card>
        </>
      )}
    </div>
  );
}
