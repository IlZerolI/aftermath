import { useEffect, useState } from "react";
import { FileText, Trash2 } from "lucide-react";
import { api } from "../api";
import { useToast } from "../components/Toast";
import { Badge, Button, Card, EmptyState, Field, Input, Modal, Select, Skeleton } from "../components/ui";
import { shortDate } from "../lib/format";
import type { Report, SimulationRun, Workspace } from "../types";

export default function Reports() {
  const toast = useToast();
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [environmentId, setEnvironmentId] = useState("");
  const [reports, setReports] = useState<Report[]>([]);
  const [runs, setRuns] = useState<SimulationRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [selectedRun, setSelectedRun] = useState("");
  const [title, setTitle] = useState("");
  const [saving, setSaving] = useState(false);
  const [viewing, setViewing] = useState<Report | null>(null);

  async function load() {
    setLoading(true);
    try {
      const [reportData, runData] = await Promise.all([api.get("/reports"), api.get("/simulations")]);
      setReports(reportData.items);
      setRuns(runData.items);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    api.get("/workspace").then((d: Workspace) => {
      setWorkspace(d);
      setEnvironmentId(d.default_environment_id);
    });
    load();
  }, []);

  async function createReport() {
    if (!selectedRun) {
      toast.push("Select a simulation run.", "error");
      return;
    }
    setSaving(true);
    try {
      await api.post("/reports", { simulation_id: selectedRun, title: title || undefined });
      toast.push("Report created.", "success");
      setModalOpen(false);
      setTitle("");
      setSelectedRun("");
      await load();
    } catch (e: any) {
      toast.push(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function viewReport(id: string) {
    try {
      const report = await api.get(`/reports/${id}`);
      setViewing(report);
    } catch (e: any) {
      toast.push(e.message, "error");
    }
  }

  async function deleteReport(id: string) {
    if (!window.confirm("Delete this report?")) return;
    try {
      await api.delete(`/reports/${id}`);
      toast.push("Report deleted.", "success");
      await load();
    } catch (e: any) {
      toast.push(e.message, "error");
    }
  }

  if (loading) return <div className="space-y-2">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-20" />)}</div>;

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div>
          <div className="label">Reports</div>
          <h1 className="mt-1 text-3xl font-semibold text-slate-100">Investigation reports</h1>
          <p className="mt-1 text-sm text-muted">
            Portable, printable reports generated from stored simulation output. They do not change when the infrastructure model is edited later.
          </p>
        </div>
        <Button onClick={() => setModalOpen(true)}>
          <FileText className="h-4 w-4" /> New report
        </Button>
      </header>

      {reports.length === 0 ? (
        <EmptyState title="No reports yet" description="Generate one from a stored simulation run." />
      ) : (
        <div className="space-y-3">
          {reports.map((report) => (
            <Card key={report.id}>
              <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
                <div>
                  <div className="text-sm font-semibold text-slate-100">{report.title}</div>
                  <div className="mt-1 text-xs text-muted">{report.summary}</div>
                  <div className="mt-2 flex gap-2">
                    <Badge tone="neutral">{report.report_type}</Badge>
                    {report.impact ? <Badge className="border-warning/40 bg-warning/10 text-warning" tone="neutral">{report.impact}</Badge> : null}
                    <span className="text-xs text-muted">{shortDate(report.created_at)}</span>
                  </div>
                </div>
                <div className="flex gap-2">
                  <Button variant="secondary" size="sm" onClick={() => viewReport(report.id)}>View</Button>
                  <a href={`/api/reports/${report.id}/export`} target="_blank" rel="noreferrer">
                    <Button variant="ghost" size="sm">Export HTML</Button>
                  </a>
                  <Button variant="ghost" size="sm" onClick={() => deleteReport(report.id)}>
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}

      {viewing ? (
        <Card title={viewing.title} subtitle="Stored report content">
          <div className="space-y-4">
            {viewing.content?.sections?.map((section: any, index: number) => (
              <div key={index} className="border-t border-border pt-4 first:border-0 first:pt-0">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">{section.heading}</h3>
                <p className="mt-2 whitespace-pre-wrap text-sm text-slate-300">{section.body}</p>
              </div>
            ))}
          </div>
          <div className="mt-4 flex justify-end">
            <Button variant="secondary" onClick={() => setViewing(null)}>Close</Button>
          </div>
        </Card>
      ) : null}

      <Modal open={modalOpen} title="Generate report" onClose={() => setModalOpen(false)}>
        <div className="space-y-4">
          <Field label="Simulation run">
            <Select value={selectedRun} onChange={(e) => setSelectedRun(e.target.value)}>
              <option value="">Select a run…</option>
              {runs.map((run) => (
                <option key={run.id} value={run.id}>{run.name} ({run.impact})</option>
              ))}
            </Select>
          </Field>
          <Field label="Title (optional)">
            <Input value={title} onChange={(e) => setTitle(e.target.value)} />
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setModalOpen(false)}>Cancel</Button>
            <Button loading={saving} onClick={createReport}>Generate</Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}

