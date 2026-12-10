import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Play, Plus, Trash2 } from "lucide-react";
import { api, buildQuery } from "../api";
import { useToast } from "../components/Toast";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Field,
  Input,
  Modal,
  Select,
  Skeleton,
  Textarea,
} from "../components/ui";
import { impactTone, shortDate } from "../lib/format";
import type { Component, Scenario, SimulationRun, Workspace } from "../types";

export default function Simulations() {
  const toast = useToast();
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [environmentId, setEnvironmentId] = useState("");
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  const [runs, setRuns] = useState<SimulationRun[]>([]);
  const [components, setComponents] = useState<Component[]>([]);
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [states, setStates] = useState<{ component_id: string; state: string }[]>([
    { component_id: "", state: "unavailable" },
  ]);
  const [saving, setSaving] = useState(false);

  async function loadAll(env = environmentId) {
    if (!env) return;
    setLoading(true);
    try {
      const [scenarioData, runData, componentData] = await Promise.all([
        api.get("/scenarios"),
        api.get("/simulations"),
        api.get(`/components${buildQuery({ environment_id: env })}`),
      ]);
      setScenarios(scenarioData.items);
      setRuns(runData.items);
      setComponents(componentData.items);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    api.get("/workspace").then((data: Workspace) => {
      setWorkspace(data);
      setEnvironmentId(data.default_environment_id);
    });
  }, []);

  useEffect(() => {
    if (environmentId) loadAll(environmentId);
  }, [environmentId]);

  function addState() {
    setStates([...states, { component_id: "", state: "unavailable" }]);
  }

  function updateState(index: number, patch: Partial<{ component_id: string; state: string }>) {
    setStates(states.map((entry, i) => (i === index ? { ...entry, ...patch } : entry)));
  }

  function removeState(index: number) {
    setStates(states.filter((_, i) => i !== index));
  }

  async function createScenario() {
    const valid = states.filter((entry) => entry.component_id);
    if (!name.trim() || valid.length === 0) {
      toast.push("Name and at least one failure condition are required.", "error");
      return;
    }
    setSaving(true);
    try {
      await api.post("/scenarios", {
        name,
        description,
        environment_id: environmentId,
        initial_states: valid,
      });
      toast.push("Scenario saved.", "success");
      setModalOpen(false);
      setName("");
      setDescription("");
      setStates([{ component_id: "", state: "unavailable" }]);
      await loadAll(environmentId);
    } catch (e: any) {
      toast.push(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function runScenario(id: string) {
    try {
      const run = await api.post(`/scenarios/${id}/run`);
      toast.push("Simulation complete.", "success");
      await loadAll(environmentId);
      window.location.href = `/simulations/${run.id}`;
    } catch (e: any) {
      toast.push(e.message, "error");
    }
  }

  async function deleteScenario(id: string) {
    if (!window.confirm("Delete this scenario and its runs?")) return;
    try {
      await api.delete(`/scenarios/${id}`);
      toast.push("Scenario deleted.", "success");
      await loadAll(environmentId);
    } catch (e: any) {
      toast.push(e.message, "error");
    }
  }

  async function deleteRun(id: string) {
    if (!window.confirm("Delete this simulation run?")) return;
    try {
      await api.delete(`/simulations/${id}`);
      toast.push("Run deleted.", "success");
      await loadAll(environmentId);
    } catch (e: any) {
      toast.push(e.message, "error");
    }
  }

  if (loading) {
    return <div className="space-y-2">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-20" />)}</div>;
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div>
          <div className="label">Simulations</div>
          <h1 className="mt-1 text-3xl font-semibold text-slate-100">Failure scenarios</h1>
          <p className="mt-1 text-sm text-muted">
            Model hypothetical failures, run the deterministic engine and store reproducible results.
          </p>
        </div>
        <div className="flex gap-2">
          <Select value={environmentId} onChange={(e) => setEnvironmentId(e.target.value)}>
            {(workspace?.environments || []).map((env) => (
              <option key={env.id} value={env.id}>{env.name}</option>
            ))}
          </Select>
          <Button onClick={() => setModalOpen(true)}>
            <Plus className="h-4 w-4" /> New scenario
          </Button>
        </div>
      </header>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Saved scenarios" subtitle={`${scenarios.length} scenario(s)`}>
          {scenarios.length === 0 ? (
            <EmptyState title="No scenarios yet" description="Create one from the infrastructure model." />
          ) : (
            <div className="space-y-2">
              {scenarios.map((scenario) => (
                <div key={scenario.id} className="rounded-lg border border-border bg-surface/50 p-3">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <div className="text-sm font-medium text-slate-100">{scenario.name}</div>
                      <div className="mt-1 text-xs text-muted">{scenario.description || "No description."}</div>
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {scenario.resolved_components.map((component: any) => (
                          <Badge key={component.component_id} tone="neutral">
                            {component.name} → {component.state}
                          </Badge>
                        ))}
                      </div>
                    </div>
                    <div className="flex gap-1">
                      <Button variant="ghost" size="sm" onClick={() => runScenario(scenario.id)}>
                        <Play className="h-3.5 w-3.5" />
                      </Button>
                      <Button variant="ghost" size="sm" onClick={() => deleteScenario(scenario.id)}>
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  </div>
                  {scenario.last_run ? (
                    <div className="mt-3 flex items-center justify-between border-t border-border pt-2 text-xs">
                      <span className="text-muted">Last run {shortDate(scenario.last_run.created_at)} · {scenario.last_run.affected_components} components</span>
                      <Link to={`/simulations/${scenario.last_run.id}`} className="text-accent hover:underline">
                        Open result
                      </Link>
                    </div>
                  ) : null}
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card title="Recent runs" subtitle={`${runs.length} stored run(s)`}>
          {runs.length === 0 ? (
            <EmptyState title="No runs yet" description="Run a scenario to generate a result." />
          ) : (
            <div className="space-y-2">
              {runs.map((run) => (
                <Link
                  key={run.id}
                  to={`/simulations/${run.id}`}
                  className="flex items-center justify-between rounded-lg border border-border bg-surface/50 px-3 py-2 transition hover:border-accent/40"
                >
                  <div>
                    <div className="text-sm text-slate-100">{run.name}</div>
                    <div className="text-xs text-muted">{shortDate(run.created_at)} · {run.affected_components} components · {run.affected_operations} operations</div>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge className={impactTone(run.impact)} tone="neutral">{run.impact}</Badge>
                    <button
                      onClick={(e) => { e.preventDefault(); deleteRun(run.id); }}
                      className="text-muted hover:text-danger"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </Link>
              ))}
            </div>
          )}
        </Card>
      </div>

      <Modal open={modalOpen} title="New failure scenario" onClose={() => setModalOpen(false)} width="max-w-3xl">
        <div className="space-y-4">
          <Field label="Scenario name">
            <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Primary database unavailable" />
          </Field>
          <Field label="Description">
            <Textarea value={description} onChange={(e) => setDescription(e.target.value)} />
          </Field>
          <div className="space-y-2">
            <div className="label">Initial conditions</div>
            {states.map((entry, index) => (
              <div key={index} className="flex gap-2">
                <Select
                  value={entry.component_id}
                  onChange={(e) => updateState(index, { component_id: e.target.value })}
                  className="flex-1"
                >
                  <option value="">Select component…</option>
                  {components.map((component) => (
                    <option key={component.id} value={component.id}>{component.name}</option>
                  ))}
                </Select>
                <Select
                  value={entry.state}
                  onChange={(e) => updateState(index, { state: e.target.value })}
                  className="w-40"
                >
                  <option value="unavailable">Unavailable</option>
                  <option value="degraded">Degraded</option>
                  <option value="available">Available (recovery)</option>
                </Select>
                <Button variant="ghost" size="sm" onClick={() => removeState(index)}>
                  <Trash2 className="h-3.5 w-3.5" />
                </Button>
              </div>
            ))}
            <Button variant="secondary" size="sm" onClick={addState}>
              <Plus className="h-3.5 w-3.5" /> Add condition
            </Button>
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setModalOpen(false)}>Cancel</Button>
            <Button loading={saving} onClick={createScenario}>Save scenario</Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
