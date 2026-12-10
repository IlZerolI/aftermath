import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Play, X } from "lucide-react";
import { api, buildQuery } from "../api";
import { useToast } from "../components/Toast";
import { Badge, Button, Card, EmptyState, Field, Input, Modal, Select } from "../components/ui";
import TopologyGraph from "../components/TopologyGraph";
import { impactTone, prettyType, statusTone } from "../lib/format";
import type { Component, Environment, SimulationResult, Workspace } from "../types";

export default function Topology() {
  const toast = useToast();
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [environmentId, setEnvironmentId] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [components, setComponents] = useState<Component[]>([]);
  const [selectedComponent, setSelectedComponent] = useState<Component | null>(null);
  const [highlight, setHighlight] = useState<Set<string>>(new Set());
  const [failures, setFailures] = useState<Set<string>>(new Set());
  const [simulation, setSimulation] = useState<SimulationResult | null>(null);
  const [runModal, setRunModal] = useState(false);
  const [running, setRunning] = useState(false);
  const [failurePick, setFailurePick] = useState("");

  useEffect(() => {
    api.get("/workspace").then((data: Workspace) => {
      setWorkspace(data);
      setEnvironmentId(data.default_environment_id);
    }).catch((e) => toast.push(e.message, "error"));
  }, []);

  useEffect(() => {
    if (!environmentId) return;
    api.get(`/components${buildQuery({ environment_id: environmentId })}`).then((d) => setComponents(d.items));
  }, [environmentId]);

  useEffect(() => {
    if (!selectedId) {
      setSelectedComponent(null);
      return;
    }
    const component = components.find((c) => c.id === selectedId);
    setSelectedComponent(component || null);
  }, [selectedId, components]);

  const environments = workspace?.environments || [];

  async function runFailure() {
    if (!failurePick) return;
    setRunning(true);
    try {
      const result = await api.post("/simulations", {
        environment_id: environmentId,
        name: `Topology failure: ${components.find((c) => c.id === failurePick)?.name}`,
        persist: true,
        initial_states: [{ component_id: failurePick, state: "unavailable" }],
      });
      setSimulation(result.result);
      setFailures(new Set([failurePick]));
      setHighlight(new Set(result.result.affected_components.map((c: any) => c.id)));
      toast.push("Simulation complete. Affected nodes are highlighted.", "success");
      setRunModal(false);
    } catch (e: any) {
      toast.push(e.message, "error");
    } finally {
      setRunning(false);
    }
  }

  function clearHighlight() {
    setHighlight(new Set());
    setFailures(new Set());
    setSimulation(null);
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div>
          <div className="label">Topology explorer</div>
          <h1 className="mt-1 text-3xl font-semibold text-slate-100">Infrastructure graph</h1>
          <p className="mt-1 text-sm text-muted">
            Zoom, pan, filter and select components. Run a failure simulation to highlight blast radius.
          </p>
        </div>
        <div className="flex gap-2">
          <Select value={environmentId} onChange={(e) => { setEnvironmentId(e.target.value); clearHighlight(); }}>
            {environments.map((env: Environment) => (
              <option key={env.id} value={env.id}>{env.name}</option>
            ))}
          </Select>
          <Button onClick={() => setRunModal(true)}>
            <Play className="h-4 w-4" /> Simulate failure
          </Button>
          {highlight.size > 0 ? <Button variant="ghost" onClick={clearHighlight}>Clear</Button> : null}
        </div>
      </header>

      <div className="grid gap-6 xl:grid-cols-[1fr_360px]">
        <Card className="p-3">
          <TopologyGraph
            environmentId={environmentId}
            selectedId={selectedId}
            onSelect={setSelectedId}
            highlightIds={highlight}
            failureIds={failures}
            height={620}
          />
        </Card>

        <div className="space-y-4">
          {selectedComponent ? (
            <Card title={selectedComponent.name} subtitle={prettyType(selectedComponent.type)} action={<Button variant="ghost" size="sm" onClick={() => setSelectedId(null)}><X className="h-4 w-4" /></Button>}>
              <div className="space-y-3 text-sm">
                <div className="flex items-center gap-2">
                  <Badge className={statusTone(selectedComponent.status)} tone="neutral">{selectedComponent.status}</Badge>
                  <Badge tone={selectedComponent.criticality === "critical" ? "danger" : "neutral"}>{selectedComponent.criticality}</Badge>
                </div>
                <p className="text-muted">{selectedComponent.description || "No description."}</p>
                <div className="text-xs text-muted">Owner: {selectedComponent.owner || "Unassigned"}</div>
                <div className="flex flex-wrap gap-1.5">
                  {selectedComponent.tags.map((tag) => <Badge key={tag} tone="neutral">{tag}</Badge>)}
                </div>
                <div className="flex gap-2 pt-2">
                  <Link to={`/infrastructure`} className="text-xs text-accent hover:underline">Edit in infrastructure</Link>
                </div>
              </div>
            </Card>
          ) : (
            <Card title="Selection" subtitle="Click a node to inspect it">
              <p className="text-sm text-muted">Selecting a node reveals its dependencies, dependents and reachable business operations.</p>
            </Card>
          )}

          {simulation ? (
            <Card title="Last simulation" subtitle={simulation.scenario_name}>
              <div className="space-y-3 text-sm">
                <div className={`inline-flex rounded-full border px-3 py-1 text-xs font-semibold ${impactTone(simulation.impact.classification)}`}>
                  {simulation.impact.classification}
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <div className="rounded-lg border border-border bg-surface/50 p-2">
                    <div className="label">Affected</div>
                    <div className="text-lg font-semibold">{simulation.counts.affected_components}</div>
                  </div>
                  <div className="rounded-lg border border-border bg-surface/50 p-2">
                    <div className="label">Operations</div>
                    <div className="text-lg font-semibold">{simulation.counts.affected_operations}</div>
                  </div>
                </div>
                <Link to={`/simulations/${simulation.simulation_id}`} className="text-xs text-accent hover:underline">
                  Open full result →
                </Link>
              </div>
            </Card>
          ) : null}
        </div>
      </div>

      <Modal open={runModal} title="Simulate a component failure" onClose={() => setRunModal(false)}>
        <div className="space-y-4">
          <Field label="Component to fail">
            <Select value={failurePick} onChange={(e) => setFailurePick(e.target.value)}>
              <option value="">Select a component…</option>
              {components.map((component) => (
                <option key={component.id} value={component.id}>{component.name}</option>
              ))}
            </Select>
          </Field>
          <p className="text-xs text-muted">
            The selected component is marked unavailable. The deterministic engine then propagates consequences through mandatory and redundant dependencies.
          </p>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setRunModal(false)}>Cancel</Button>
            <Button loading={running} onClick={runFailure} disabled={!failurePick}>Run simulation</Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
