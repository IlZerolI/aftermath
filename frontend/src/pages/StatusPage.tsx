import { useEffect, useState } from "react";
import { Activity } from "lucide-react";
import { api, buildQuery } from "../api";
import { useToast } from "../components/Toast";
import { Badge, Card, EmptyState, Skeleton } from "../components/ui";

export default function StatusPage() {
  const toast = useToast();
  const [components, setComponents] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get("/components")
      .then((data: any) => setComponents(data.items || []))
      .catch((e) => toast.push(e.message, "error"))
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <div className="space-y-2">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-16" />)}</div>;

  const counts = components.reduce((acc: Record<string, number>, component) => {
    acc[component.status] = (acc[component.status] || 0) + 1;
    return acc;
  }, {});

  return (
    <div className="space-y-6">
      <header>
        <div className="label">Public status</div>
        <h1 className="mt-1 text-3xl font-semibold text-slate-100">Service health</h1>
        <p className="mt-1 text-sm text-muted">Read-only view of component availability for stakeholders.</p>
      </header>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {Object.entries(counts).map(([status, count]) => (
          <Card key={status} title={status} subtitle={`${count} component(s)`}>
            <div className="text-2xl font-semibold text-ink">{count}</div>
          </Card>
        ))}
      </div>
      {components.length === 0 ? (
        <EmptyState title="No components" description="Add components to publish a status view." />
      ) : (
        <Card title="Components" subtitle={`${components.length} total`}>
          <div className="space-y-2">
            {components.map((component) => (
              <div key={component.id} className="flex items-center justify-between rounded-lg border border-border bg-surface/50 px-3 py-2">
                <div>
                  <div className="text-sm font-medium text-slate-100">{component.name}</div>
                  <div className="text-xs text-muted">{component.type} · {component.owner || "unassigned"}</div>
                </div>
                <Badge tone={component.status === "healthy" ? "success" : component.status === "degraded" ? "warning" : "danger"}>{component.status}</Badge>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
