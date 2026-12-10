import { useEffect, useState } from "react";
import { GitCompare } from "lucide-react";
import { api } from "../api";
import { useToast } from "../components/Toast";
import { Button, Card, EmptyState, Select, Skeleton } from "../components/ui";
import type { SimulationRun } from "../types";

export default function TopologyDiff() {
  const toast = useToast();
  const [runs, setRuns] = useState<SimulationRun[]>([]);
  const [left, setLeft] = useState("");
  const [right, setRight] = useState("");
  const [diff, setDiff] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get("/simulations").then((data: any) => {
      setRuns(data.items || []);
      if (data.items?.length >= 2) {
        setLeft(data.items[0].id);
        setRight(data.items[1].id);
      }
    }).catch((e) => toast.push(e.message, "error")).finally(() => setLoading(false));
  }, []);

  async function compare() {
    if (!left || !right || left === right) {
      toast.push("Select two different runs.", "error");
      return;
    }
    try {
      const data = await api.get(`/simulations/${left}/diff/${right}`);
      setDiff(data);
    } catch (e: any) {
      toast.push(e.message, "error");
    }
  }

  if (loading) return <div className="space-y-2">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-16" />)}</div>;

  return (
    <div className="space-y-6">
      <header>
        <div className="label">Topology diff</div>
        <h1 className="mt-1 text-3xl font-semibold text-slate-100">Compare graph snapshots</h1>
        <p className="mt-1 text-sm text-muted">See which components and dependencies changed between two simulation runs.</p>
      </header>
      <Card title="Select runs">
        <div className="grid gap-4 md:grid-cols-3">
          <Select value={left} onChange={(e) => setLeft(e.target.value)}>
            {runs.map((run) => <option key={run.id} value={run.id}>{run.name}</option>)}
          </Select>
          <Select value={right} onChange={(e) => setRight(e.target.value)}>
            {runs.map((run) => <option key={run.id} value={run.id}>{run.name}</option>)}
          </Select>
          <Button onClick={compare}><GitCompare className="h-4 w-4" /> Compare</Button>
        </div>
      </Card>
      {diff ? (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card title="Components" subtitle={`${diff.nodes.added.length} added · ${diff.nodes.removed.length} removed`}>
            <div className="space-y-2 text-sm">
              {diff.nodes.added.map((node: any) => <div key={node.id} className="text-success">+ {node.name}</div>)}
              {diff.nodes.removed.map((node: any) => <div key={node.id} className="text-danger">- {node.name}</div>)}
              {diff.nodes.added.length === 0 && diff.nodes.removed.length === 0 ? <p className="text-muted">No component changes.</p> : null}
            </div>
          </Card>
          <Card title="Dependencies" subtitle={`${diff.dependencies.added.length} added · ${diff.dependencies.removed.length} removed`}>
            <div className="space-y-2 text-sm">
              {diff.dependencies.added.map((edge: any) => <div key={edge.id} className="text-success">+ {edge.source_name} → {edge.target_name}</div>)}
              {diff.dependencies.removed.map((edge: any) => <div key={edge.id} className="text-danger">- {edge.source_name} → {edge.target_name}</div>)}
              {diff.dependencies.added.length === 0 && diff.dependencies.removed.length === 0 ? <p className="text-muted">No dependency changes.</p> : null}
            </div>
          </Card>
        </div>
      ) : (
        <EmptyState title="No comparison yet" description="Select two runs and compare their graph snapshots." />
      )}
    </div>
  );
}
