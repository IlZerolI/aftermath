import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, ArrowRight, Boxes, Cpu, Network, Play } from "lucide-react";
import { api } from "../api";
import { Badge, Button, Card, EmptyState, Skeleton, Stat } from "../components/ui";
import { impactTone, prettyType, severityTone, shortDate } from "../lib/format";
import type { Workspace } from "../types";

export default function Overview() {
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.get("/workspace").then(setWorkspace).catch((e) => setError(e.message));
  }, []);

  if (error) return <div className="text-danger">{error}</div>;
  if (!workspace) {
    return (
      <div className="grid gap-4 md:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <Skeleton key={i} className="h-24" />
        ))}
      </div>
    );
  }

  const totals = workspace.totals;
  const env = workspace.environments.find((e) => e.kind === "production") || workspace.environments[0];

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div>
          <div className="label">Workspace</div>
          <h1 className="mt-1 text-3xl font-bold tracking-tight text-ink">{workspace.workspace.name}</h1>
          <p className="mt-1 max-w-2xl text-sm text-muted">
            {workspace.workspace.description} Modelled estate: {totals.components} components, {totals.dependencies} dependencies, {totals.operations} business operations.
          </p>
        </div>
        <div className="flex gap-2">
          <Link to="/topology">
            <Button variant="secondary">Open topology</Button>
          </Link>
          <Link to="/simulations">
            <Button>
              <Play className="h-4 w-4" /> Run simulation
            </Button>
          </Link>
        </div>
      </header>

      <div className="grid gap-4 md:grid-cols-4">
        <Stat label="Components" value={totals.components} note={`${totals.operations} business operations`} />
        <Stat label="Dependencies" value={totals.dependencies} note="Directed requirement edges" />
        <Stat label="Scenarios" value={totals.scenarios} note="Saved hypothetical failures" />
        <Stat label="Simulations" value={totals.simulations} note="Stored reproducible runs" />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="Critical components" subtitle="Production components marked critical" className="lg:col-span-1">
          <div className="space-y-2">
            {workspace.critical_components.slice(0, 8).map((component) => (
              <div key={component.id} className="flex items-center justify-between rounded-lg border border-border bg-surface/50 px-3 py-2">
                <div>
                  <div className="text-sm text-slate-100">{component.name}</div>
                  <div className="text-xs text-muted">{prettyType(component.type)} · {component.owner || "Unowned"}</div>
                </div>
                <Badge tone="danger">critical</Badge>
              </div>
            ))}
            {workspace.critical_components.length === 0 ? (
              <EmptyState title="No critical components" description="Mark infrastructure as critical to track it here." />
            ) : null}
          </div>
        </Card>

        <Card title="Recent simulations" subtitle="Latest stored runs" className="lg:col-span-2" action={<Link to="/simulations"><Button variant="ghost" size="sm">View all</Button></Link>}>
          <div className="space-y-2">
            {workspace.recent_simulations.length === 0 ? (
              <EmptyState title="No simulations yet" description="Create a scenario and run the deterministic engine." />
            ) : (
              workspace.recent_simulations.map((run: any) => (
                <Link
                  key={run.id}
                  to={`/simulations/${run.id}`}
                  className="flex items-center justify-between rounded-lg border border-border bg-surface/50 px-3 py-2 transition hover:border-accent/40"
                >
                  <div>
                    <div className="text-sm text-slate-100">{run.name}</div>
                    <div className="text-xs text-muted">{shortDate(run.created_at)} · {run.affected_components} components · {run.affected_operations} operations</div>
                  </div>
                  <Badge className={impactTone(run.impact)} tone="neutral">{run.impact}</Badge>
                </Link>
              ))
            )}
          </div>
        </Card>
      </div>

      <Card title="Single points of failure" subtitle="Components whose loss breaks a business operation without a usable alternative" action={<Link to="/resilience"><Button variant="ghost" size="sm">Full analysis</Button></Link>}>
        <SinglePointsPreview environmentId={env.id} />
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="How AFTERMATH works" subtitle="The deterministic pipeline">
          <ol className="space-y-3 text-sm text-slate-300">
            <li className="flex gap-3"><span className="mt-0.5 flex h-6 w-6 items-center justify-center rounded-full bg-accent/20 text-xs text-accent">1</span>Model infrastructure components and directed dependencies with explicit requirement policies.</li>
            <li className="flex gap-3"><span className="mt-0.5 flex h-6 w-6 items-center justify-center rounded-full bg-accent/20 text-xs text-accent">2</span>Introduce a hypothetical failure and run the deterministic propagation engine.</li>
            <li className="flex gap-3"><span className="mt-0.5 flex h-6 w-6 items-center justify-center rounded-full bg-accent/20 text-xs text-accent">3</span>Inspect affected services, operations, propagation paths and preserved redundancies.</li>
            <li className="flex gap-3"><span className="mt-0.5 flex h-6 w-6 items-center justify-center rounded-full bg-accent/20 text-xs text-accent">4</span>Compare scenarios and generate an investigation report.</li>
          </ol>
        </Card>
        <Card title="Environment" subtitle="Active modelled estate">
          <div className="space-y-3 text-sm">
            <div className="flex items-center justify-between rounded-lg border border-border bg-surface/50 px-3 py-2">
              <span className="text-slate-100">{env.name}</span>
              <Badge tone="accent">{env.kind}</Badge>
            </div>
            <p className="text-muted">
              {env.component_count} components · {env.operation_count} operations. Switch environments from the topology or infrastructure pages.
            </p>
            <div className="flex items-center gap-2 rounded-lg border border-warning/30 bg-warning/5 px-3 py-2 text-xs text-warning">
              <AlertTriangle className="h-4 w-4" />
              Demonstration data. Hypothetical scenarios are not live incidents.
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}

function SinglePointsPreview({ environmentId }: { environmentId: string }) {
  const [items, setItems] = useState<any[]>([]);
  useEffect(() => {
    api.get(`/analysis/spof?environment_id=${environmentId}`).then((d) => setItems(d.findings.slice(0, 5))).catch(() => {});
  }, [environmentId]);
  if (items.length === 0) return <EmptyState title="No single points of failure detected" description="The current model has usable alternatives for every critical path." />;
  return (
    <div className="space-y-2">
      {items.map((item) => (
        <div key={item.id} className="flex items-center justify-between rounded-lg border border-border bg-surface/50 px-3 py-2">
          <div>
            <div className="text-sm text-slate-100">{item.component_name}</div>
            <div className="text-xs text-muted">{item.affected_operations.join(", ")}</div>
          </div>
          <Badge className={severityTone(item.severity)} tone="neutral">{item.severity}</Badge>
        </div>
      ))}
      <Link to="/resilience" className="inline-flex items-center gap-1 text-xs text-accent hover:underline">
        View full resilience analysis <ArrowRight className="h-3 w-3" />
      </Link>
    </div>
  );
}
