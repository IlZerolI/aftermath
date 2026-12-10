import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Brain, FileText } from "lucide-react";
import { api } from "../api";
import { useToast } from "../components/Toast";
import { Badge, Button, Card, EmptyState, Skeleton, Tabs } from "../components/ui";
import SimulationResultView from "../components/SimulationResultView";
import { impactTone } from "../lib/format";
import type { SimulationRun } from "../types";

export default function SimulationDetail() {
  const { id } = useParams();
  const toast = useToast();
  const [run, setRun] = useState<SimulationRun | null>(null);
  const [loading, setLoading] = useState(true);
  const [ai, setAi] = useState<any>(null);
  const [aiLoading, setAiLoading] = useState(false);
  const [reporting, setReporting] = useState(false);

  useEffect(() => {
    if (!id) return;
    api.get(`/simulations/${id}`).then(setRun).catch((e) => toast.push(e.message, "error")).finally(() => setLoading(false));
  }, [id]);

  async function explain() {
    if (!id) return;
    setAiLoading(true);
    try {
      const result = await api.post("/ai/explain", { simulation_id: id, audience: "engineering" });
      setAi(result);
    } catch (e: any) {
      toast.push(e.message, "error");
    } finally {
      setAiLoading(false);
    }
  }

  async function createReport() {
    if (!id) return;
    setReporting(true);
    try {
      const report = await api.post("/reports", { simulation_id: id });
      toast.push("Report created.", "success");
      window.location.href = `/reports`;
      return report;
    } catch (e: any) {
      toast.push(e.message, "error");
    } finally {
      setReporting(false);
    }
  }

  if (loading) return <div className="space-y-2">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-24" />)}</div>;
  if (!run?.result) return <EmptyState title="Simulation not found" description="The requested run does not exist." />;

  const result = run.result;

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div>
          <Link to="/simulations" className="inline-flex items-center gap-1 text-xs text-muted hover:text-slate-100">
            <ArrowLeft className="h-3 w-3" /> Back to simulations
          </Link>
          <div className="label mt-3">Simulation result</div>
          <h1 className="mt-1 text-3xl font-semibold text-slate-100">{run.name}</h1>
          <p className="mt-1 text-sm text-muted">
            {result.scenario_description || run.description} · Graph version {run.graph_version} · Engine {run.engine_version}
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={explain} loading={aiLoading}>
            <Brain className="h-4 w-4" /> Explain
          </Button>
          <Button variant="secondary" onClick={createReport} loading={reporting}>
            <FileText className="h-4 w-4" /> Report
          </Button>
        </div>
      </header>

      <div className={`inline-flex rounded-full border px-3 py-1 text-xs font-semibold ${impactTone(result.impact.classification)}`}>
        {result.impact.classification} impact
      </div>

      <SimulationResultView result={result} />

      {ai ? (
        <Card title="Analysis" subtitle={`Source: ${ai.source}${ai.model ? ` (${ai.model})` : ""}`}>
          <div className="space-y-3 text-sm">
            <p className="text-slate-200">{ai.summary}</p>
            {ai.key_points?.length ? (
              <div>
                <div className="label mb-1">Key points</div>
                <ul className="list-disc space-y-1 pl-5 text-slate-300">
                  {ai.key_points.map((point: string, i: number) => <li key={i}>{point}</li>)}
                </ul>
              </div>
            ) : null}
            {ai.uncertainties?.length ? (
              <div>
                <div className="label mb-1">Uncertainties</div>
                <ul className="list-disc space-y-1 pl-5 text-muted">
                  {ai.uncertainties.map((point: string, i: number) => <li key={i}>{point}</li>)}
                </ul>
              </div>
            ) : null}
            {ai.recommendations?.length ? (
              <div>
                <div className="label mb-1">Recommendations</div>
                <ul className="list-disc space-y-1 pl-5 text-slate-300">
                  {ai.recommendations.map((point: string, i: number) => <li key={i}>{point}</li>)}
                </ul>
              </div>
            ) : null}
          </div>
        </Card>
      ) : null}
    </div>
  );
}
