import { useEffect, useMemo, useState } from "react";
import { GitBranch, Play, Plus, ShieldAlert, Sparkles } from "lucide-react";
import { api } from "../api";
import { useToast } from "../components/Toast";
import { Badge, Button, Card, EmptyState, Field, Input, Modal, Select, Skeleton, Stat, Tabs, Textarea } from "../components/ui";
import type { SimulationRun, Workspace } from "../types";

const DEFAULT_OVERLAY = JSON.stringify(
  {
    version: 1,
    operations: [
      {
        op: "add_component",
        temp_id: "new-provider",
        name: "Independent provider",
        component: { type: "external_provider", criticality: "critical" },
      },
      {
        op: "add_dependency",
        source_id: "<source component id>",
        target_id: "new-provider",
        group_key: "<existing group>",
        policy: "ANY_REQUIRED",
      },
    ],
  },
  null,
  2
);

export default function Planning() {
  const toast = useToast();
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [risk, setRisk] = useState<any>(null);
  const [domains, setDomains] = useState<any[]>([]);
  const [plans, setPlans] = useState<any[]>([]);
  const [runs, setRuns] = useState<SimulationRun[]>([]);
  const [snapshots, setSnapshots] = useState<any[]>([]);
  const [components, setComponents] = useState<any[]>([]);
  const [selectedPlan, setSelectedPlan] = useState<string>("");
  const [runId, setRunId] = useState<string>("");
  const [impact, setImpact] = useState<any>(null);
  const [recommendations, setRecommendations] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [domainOpen, setDomainOpen] = useState(false);
  const [domainName, setDomainName] = useState("");
  const [domainKind, setDomainKind] = useState("provider");
  const [planOpen, setPlanOpen] = useState(false);
  const [planName, setPlanName] = useState("");
  const [planSnapshot, setPlanSnapshot] = useState("");
  const [planComponent, setPlanComponent] = useState("");
  const [planOverlay, setPlanOverlay] = useState(DEFAULT_OVERLAY);

  const env = workspace?.default_environment_id || "";

  async function load() {
    setLoading(true);
    try {
      const data: Workspace = await api.get("/workspace");
      setWorkspace(data);
      const envId = data.default_environment_id;
      const [riskData, domainData, planData, runData, snapshotData, componentData] = await Promise.all([
        api.get(`/environments/${envId}/risk`),
        api.get(`/failure-domains?environment_id=${envId}`),
        api.get("/change-plans"),
        api.get("/simulations"),
        api.get(`/environments/${envId}/snapshots`),
        api.get(`/components?environment_id=${envId}`),
      ]);
      setRisk(riskData);
      setDomains(domainData.items || []);
      setPlans(planData.items || []);
      setRuns(runData.items || []);
      setSnapshots(snapshotData.items || []);
      setComponents(componentData.items || []);
      if (!runId && runData.items?.length) setRunId(runData.items[0].id);
      if (!planSnapshot && snapshotData.items?.length) setPlanSnapshot(snapshotData.items[0].id);
    } catch (e: any) {
      toast.push(e.message, "error");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!runId) return;
    Promise.all([api.get(`/impact/${runId}`), api.get(`/recommendations/${runId}`)])
      .then(([impactData, recData]) => {
        setImpact(impactData);
        setRecommendations(recData);
      })
      .catch((e) => toast.push(e.message, "error"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId]);

  const plan = useMemo(() => plans.find((item) => item.id === selectedPlan), [plans, selectedPlan]);
  const comparison = plan?.comparison?.comparisons?.[0];

  async function createDomain() {
    if (!domainName.trim() || !env) return;
    setBusy(true);
    try {
      await api.post("/failure-domains", { environment_id: env, name: domainName, kind: domainKind });
      setDomainOpen(false);
      setDomainName("");
      toast.push("Failure domain created.", "success");
      await load();
    } catch (e: any) {
      toast.push(e.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function simulateDomain(id: string) {
    setBusy(true);
    try {
      await api.post(`/failure-domains/${id}/simulate`, {});
      toast.push("Domain failure simulated and stored.", "success");
      await load();
    } catch (e: any) {
      toast.push(e.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function createPlan() {
    setBusy(true);
    try {
      const overlay = JSON.parse(planOverlay);
      const component = components.find((item) => item.id === planComponent);
      if (!planComponent || !component) throw new Error("Choose a component for the test scenario.");
      const created = await api.post("/change-plans", {
        name: planName || "Untitled change plan",
        baseline_snapshot_id: planSnapshot,
        overlay,
        scenarios: [
          { name: `${component.name} outage`, initial_states: [{ component_id: component.id, state: "unavailable" }] },
        ],
      });
      await api.post(`/change-plans/${created.id}/evaluate`, {});
      setPlanOpen(false);
      setPlanName("");
      toast.push("Plan created and evaluated.", "success");
      await load();
      setSelectedPlan(created.id);
    } catch (e: any) {
      toast.push(e.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function evaluate(id: string) {
    setBusy(true);
    try {
      await api.post(`/change-plans/${id}/evaluate`, {});
      toast.push("Plan evaluated.", "success");
      await load();
      setSelectedPlan(id);
    } catch (e: any) {
      toast.push(e.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function accept(id: string) {
    setBusy(true);
    try {
      await api.post(`/change-plans/${id}/accept`);
      toast.push("Accepted as a decision record. The model was not changed.", "success");
      await load();
    } catch (e: any) {
      toast.push(e.message, "error");
    } finally {
      setBusy(false);
    }
  }

  if (loading) return <div className="space-y-2">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-20" />)}</div>;

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div>
          <div className="label">Planning</div>
          <h1 className="mt-1 text-3xl font-semibold text-ink">Counterfactual resilience planner</h1>
          <p className="mt-1 text-sm text-muted">
            Test infrastructure changes against the stored model. Nothing here changes the live graph.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => setDomainOpen(true)}><Plus className="h-4 w-4" /> Failure domain</Button>
          <Button onClick={() => setPlanOpen(true)}><GitBranch className="h-4 w-4" /> New change plan</Button>
        </div>
      </header>

      <Tabs
        tabs={[
          {
            id: "health",
            label: "Model health",
            content: (
              <div className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                  <Stat label="Dependency coverage" value={pct(risk?.model_debt?.ratios?.dependency_coverage)} note="Components with a modelled dependency" />
                  <Stat label="Provenance coverage" value={pct(risk?.model_debt?.ratios?.provenance_coverage)} note="Rows with a declared source" />
                  <Stat label="Confirmed confidence" value={pct(risk?.model_debt?.ratios?.confidence_ratio)} note="Confirmed by a person" />
                  <Stat label="Shared-fate findings" value={risk?.shared_fate?.length ?? 0} note="Correlated alternatives" tone={(risk?.shared_fate?.length ?? 0) > 0 ? "danger" : "default"} />
                </div>
                <Card title="Failure domains" subtitle="Declared shared fate. A domain failure fails every member at once.">
                  {domains.length === 0 ? (
                    <EmptyState title="No failure domains" description="Add a provider or region to model correlated failure." />
                  ) : (
                    <div className="space-y-2">
                      {domains.map((domain) => (
                        <div key={domain.id} className="flex flex-col gap-2 border-b border-border pb-2 last:border-0 sm:flex-row sm:items-center sm:justify-between">
                          <div>
                            <div className="text-sm text-ink">{domain.name} <Badge>{domain.kind}</Badge></div>
                            <div className="text-xs text-muted">{domain.members.length} member(s): {domain.members.map((m: any) => m.component_name).join(", ") || "none"}</div>
                          </div>
                          <Button size="sm" variant="secondary" disabled={busy || domain.members.length === 0} onClick={() => simulateDomain(domain.id)}>
                            <Play className="h-3.5 w-3.5" /> Simulate domain failure
                          </Button>
                        </div>
                      ))}
                    </div>
                  )}
                </Card>
                {risk?.shared_fate?.length > 0 && (
                  <Card title="Shared-fate warnings" subtitle="Alternatives that can fail together">
                    <ul className="space-y-2 text-sm text-muted">
                      {risk.shared_fate.slice(0, 8).map((finding: any) => (
                        <li key={finding.id}><span className="text-ink">{finding.title}</span> — {finding.detail.why}</li>
                      ))}
                    </ul>
                  </Card>
                )}
              </div>
            ),
          },
          {
            id: "plans",
            label: "Change plans",
            content: (
              <div className="space-y-4">
                {plans.length === 0 ? (
                  <EmptyState title="No change plans" description="Create a plan to compare the baseline model with a proposed change." />
                ) : (
                  <Card title="Plans" subtitle="Baseline and candidate use the same engine and scenarios">
                    <div className="space-y-2">
                      {plans.map((item) => (
                        <div key={item.id} className="flex flex-col gap-2 border-b border-border pb-2 last:border-0 md:flex-row md:items-center md:justify-between">
                          <button className="text-left" onClick={() => setSelectedPlan(item.id)}>
                            <div className="text-sm text-ink">{item.name} <Badge>{item.status}</Badge></div>
                            <div className="text-xs text-muted">
                              {item.comparison?.summary
                                ? `${item.comparison.summary.improved} improved · ${item.comparison.summary.regressed} regressed · ${item.comparison.summary.unchanged} unchanged`
                                : "Not evaluated"}
                            </div>
                          </button>
                          <div className="flex gap-2">
                            <Button size="sm" variant="secondary" disabled={busy} onClick={() => evaluate(item.id)}>Evaluate</Button>
                            <Button size="sm" variant="ghost" disabled={busy || !item.comparison?.comparison_hash} onClick={() => accept(item.id)}>Accept</Button>
                          </div>
                        </div>
                      ))}
                    </div>
                  </Card>
                )}
                {comparison && (
                  <Card title={`Comparison: ${plan?.name}`} subtitle="Model-implied decision support">
                    <div className="grid gap-3 sm:grid-cols-3">
                      <Stat label="Baseline affected operations" value={comparison.baseline.affected_operations} />
                      <Stat label="Candidate affected operations" value={comparison.candidate.affected_operations} tone={comparison.candidate.affected_operations < comparison.baseline.affected_operations ? "success" : "danger"} />
                      <Stat label="Verdict" value={comparison.verdict} note={`Hash ${plan?.comparison?.comparison_hash?.slice(0, 12)}`} />
                    </div>
                    <p className="mt-3 text-xs text-muted">
                      {plan?.comparison?.assumptions?.join(" ")} Accepted plans are decision records only.
                    </p>
                  </Card>
                )}
              </div>
            ),
          },
          {
            id: "impact",
            label: "Impact & recommendations",
            content: (
              <div className="space-y-4">
                <Card title="Simulation" subtitle="Business impact is reported only from stored runs">
                  <Field label="Stored simulation">
                    <Select value={runId} onChange={(e) => setRunId(e.target.value)}>
                      {runs.map((run) => (
                        <option key={run.id} value={run.id}>{run.name} · {run.impact}</option>
                      ))}
                    </Select>
                  </Field>
                </Card>
                {!impact ? (
                  <EmptyState title="Select a simulation" description="Run a scenario first to see impact and recommendations." />
                ) : (
                  <>
                    <Card title="Affected business services" subtitle="Ranges are model-implied">
                      {impact.services.length === 0 ? (
                        <p className="text-sm text-muted">No affected operation has a business service assigned. Unassigned: {impact.unassigned_operations.join(", ") || "none"}.</p>
                      ) : (
                        <div className="space-y-2">
                          {impact.services.map((row: any) => (
                            <div key={row.service.id} className="border-b border-border pb-2 last:border-0">
                              <div className="text-sm text-ink">{row.service.name} <Badge>{row.service.tier}</Badge></div>
                              <div className="text-xs text-muted">
                                {row.quantified
                                  ? `Revenue/hour ${row.revenue_per_hour_range?.join(" – ") ?? "not declared"}; users ${row.users_range?.join(" – ") ?? "not declared"}`
                                  : "Not quantified: no attributes declared."}
                              </div>
                              <div className="text-xs text-muted">{row.operations.map((op: any) => op.name).join(", ")}</div>
                            </div>
                          ))}
                        </div>
                      )}
                      {impact.temporal.rows.length > 0 && (
                        <div className="mt-3 space-y-1 text-xs text-muted">
                          {impact.temporal.rows.slice(0, 5).map((row: any) => (
                            <div key={row.operation_id}>
                              {row.operation_name}: recovery {row.modelled_recovery_minutes ?? "not quantified"} min · RTO {row.rto_minutes ?? "not declared"} · {row.verdict}
                            </div>
                          ))}
                        </div>
                      )}
                    </Card>
                    <Card title="Recommendations" subtitle="Evidence-linked and evaluated against the stored model">
                      {!recommendations?.items?.length ? (
                        <p className="text-sm text-muted">No recommendation improved the evaluated scenario. Rejected candidates: {recommendations?.rejected ?? 0}.</p>
                      ) : (
                        <div className="space-y-2">
                          {recommendations.items.map((item: any) => (
                            <div key={item.id} className="border-b border-border pb-2 last:border-0">
                              <div className="text-sm text-ink">{item.problem}</div>
                              <div className="text-xs text-muted">{item.proposed_change}</div>
                              <div className="text-xs text-muted">Effort {item.effort} · {item.confidence} · {item.expected_effect}</div>
                            </div>
                          ))}
                        </div>
                      )}
                      <p className="mt-3 text-xs text-muted">Portfolio budget: {recommendations?.portfolio?.used ?? 0}/{recommendations?.portfolio?.budget ?? 0} effort points used.</p>
                    </Card>
                  </>
                )}
              </div>
            ),
          },
        ]}
      />

      <Modal open={domainOpen} title="New failure domain" onClose={() => setDomainOpen(false)}>
        <div className="space-y-4">
          <Field label="Name"><Input value={domainName} onChange={(e) => setDomainName(e.target.value)} placeholder="Cloud provider A" /></Field>
          <Field label="Kind">
            <Select value={domainKind} onChange={(e) => setDomainKind(e.target.value)}>
              {["provider", "region", "network", "platform", "other"].map((kind) => <option key={kind} value={kind}>{kind}</option>)}
            </Select>
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setDomainOpen(false)}>Cancel</Button>
            <Button loading={busy} onClick={createDomain}>Create</Button>
          </div>
        </div>
      </Modal>

      <Modal open={planOpen} title="New change plan" onClose={() => setPlanOpen(false)}>
        <div className="space-y-4">
          <Field label="Name"><Input value={planName} onChange={(e) => setPlanName(e.target.value)} /></Field>
          <Field label="Baseline snapshot">
            <Select value={planSnapshot} onChange={(e) => setPlanSnapshot(e.target.value)}>
              {snapshots.map((snapshot) => (
                <option key={snapshot.id} value={snapshot.id}>{snapshot.reason} · {snapshot.version_hash.slice(0, 10)} · {snapshot.component_count} components</option>
              ))}
            </Select>
          </Field>
          <Field label="Test scenario component">
            <Select value={planComponent} onChange={(e) => setPlanComponent(e.target.value)}>
              <option value="">Choose a component</option>
              {components.map((component) => <option key={component.id} value={component.id}>{component.name}</option>)}
            </Select>
          </Field>
          <Field label="Overlay JSON" hint="Version 1. Supported ops: add_component, add_dependency, update_dependency, remove_dependency, set_status.">
            <Textarea className="min-h-56 font-mono text-xs" value={planOverlay} onChange={(e) => setPlanOverlay(e.target.value)} />
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setPlanOpen(false)}>Cancel</Button>
            <Button loading={busy} onClick={createPlan}><Sparkles className="h-4 w-4" /> Create and evaluate</Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}

function pct(value: number | undefined) {
  if (value === undefined || value === null) return "—";
  return `${Math.round(value * 100)}%`;
}
