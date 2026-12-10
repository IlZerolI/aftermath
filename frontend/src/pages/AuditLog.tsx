import { useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";
import { api } from "../api";
import { useToast } from "../components/Toast";
import { Badge, Card, EmptyState, Skeleton } from "../components/ui";
import { shortDate } from "../lib/format";

export default function AuditLog() {
  const toast = useToast();
  const [items, setItems] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get("/audit?limit=100")
      .then((data: any) => setItems(data.items || []))
      .catch((e) => toast.push(e.message, "error"))
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <div className="space-y-2">{Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-14" />)}</div>;

  return (
    <div className="space-y-6">
      <header>
        <div className="label">Audit log</div>
        <h1 className="mt-1 text-3xl font-semibold text-slate-100">Workspace activity</h1>
        <p className="mt-1 text-sm text-muted">Immutable record of model, simulation, report and import actions.</p>
      </header>
      {items.length === 0 ? (
        <EmptyState title="No audit events" description="Actions will appear here as you edit the model." />
      ) : (
        <Card title="Recent events" subtitle={`${items.length} event(s)`}>
          <div className="space-y-2">
            {items.map((item) => (
              <div key={item.id} className="rounded-lg border border-border bg-surface/50 px-3 py-2">
                <div className="flex flex-col gap-1 md:flex-row md:items-center md:justify-between">
                  <div className="flex items-center gap-2">
                    <Badge tone="neutral">{item.action}</Badge>
                    <span className="text-xs text-muted">{item.entity_type} {item.entity_id ? `· ${item.entity_id.slice(0, 8)}` : ""}</span>
                  </div>
                  <span className="text-xs text-muted">{shortDate(item.created_at)}</span>
                </div>
                {item.detail && Object.keys(item.detail).length > 0 ? (
                  <pre className="mt-2 overflow-x-auto text-xs text-slate-300">{JSON.stringify(item.detail, null, 2)}</pre>
                ) : null}
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
