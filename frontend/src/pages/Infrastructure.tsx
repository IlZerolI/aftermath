import { useEffect, useMemo, useState } from "react";
import { Boxes, Pencil, Plus, Trash2, X } from "lucide-react";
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
import { statusTone, prettyType } from "../lib/format";
import type { Component, Environment, Workspace } from "../types";

const COMPONENT_TYPES = [
  "application", "api_service", "database", "auth_provider", "network", "dns",
  "storage", "cloud", "external_provider", "message_queue", "monitoring",
  "business_operation", "custom",
];

const CRITICALITIES = ["low", "medium", "high", "critical"];
const STATUSES = ["healthy", "degraded", "unavailable", "maintenance", "unknown"];

export default function Infrastructure() {
  const toast = useToast();
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [environmentId, setEnvironmentId] = useState("");
  const [components, setComponents] = useState<Component[]>([]);
  const [loading, setLoading] = useState(true);
  const [filters, setFilters] = useState({ type: "", criticality: "", status: "", q: "" });
  const [selected, setSelected] = useState<Component | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Component | null>(null);
  const [form, setForm] = useState<any>({
    name: "", description: "", type: "application", status: "healthy",
    criticality: "medium", owner: "", tags: "", cost_per_month: 0, on_call_team: "", escalation: "", business_impact: "", slo_target: 99.9, environment_id: "",
  });
  const [saving, setSaving] = useState(false);

  async function loadWorkspace() {
    const data = await api.get("/workspace");
    setWorkspace(data);
    if (!environmentId) setEnvironmentId(data.default_environment_id);
  }

  async function loadComponents(env = environmentId) {
    if (!env) return;
    setLoading(true);
    try {
      const data = await api.get(`/components${buildQuery({ environment_id: env, ...filters })}`);
      setComponents(data.items);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadWorkspace().catch((e) => toast.push(e.message, "error"));
  }, []);

  useEffect(() => {
    if (environmentId) loadComponents(environmentId);
  }, [environmentId, filters]);

  function openCreate() {
    setEditing(null);
    setForm({
      name: "", description: "", type: "application", status: "healthy",
      criticality: "medium", owner: "", tags: "", environment_id: environmentId,
    });
    setModalOpen(true);
  }

  function openEdit(component: Component) {
    setEditing(component);
    setForm({
      name: component.name,
      description: component.description,
      type: component.type,
      status: component.status,
      criticality: component.criticality,
      owner: component.owner,
      tags: component.tags.join(", "),
      cost_per_month: component.cost_per_month || 0,
      on_call_team: component.on_call_team || "",
      escalation: component.escalation || "",
      business_impact: component.business_impact || "",
      slo_target: component.slo_target || 99.9,
      environment_id: component.environment_id,
    });
    setModalOpen(true);
  }

  async function save() {
    setSaving(true);
    try {
      const payload = {
        ...form,
        tags: form.tags.split(",").map((t: string) => t.trim()).filter(Boolean),
      };
      if (editing) {
        await api.patch(`/components/${editing.id}`, payload);
        toast.push("Component updated.", "success");
      } else {
        await api.post("/components", payload);
        toast.push("Component created.", "success");
      }
      setModalOpen(false);
      await loadComponents(environmentId);
    } catch (e: any) {
      toast.push(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function remove(component: Component) {
    if (!window.confirm(`Delete ${component.name}? Dependencies attached to it will be removed.`)) return;
    try {
      await api.delete(`/components/${component.id}`);
      toast.push("Component deleted.", "success");
      if (selected?.id === component.id) setSelected(null);
      await loadComponents(environmentId);
    } catch (e: any) {
      toast.push(e.message, "error");
    }
  }

  const environments = workspace?.environments || [];

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div>
          <div className="label">Infrastructure</div>
          <h1 className="mt-1 text-3xl font-semibold text-slate-100">Components</h1>
          <p className="mt-1 text-sm text-muted">
            Create, edit and inspect the services and operations that make up this environment.
          </p>
        </div>
        <div className="flex gap-2">
          <Select value={environmentId} onChange={(e) => setEnvironmentId(e.target.value)}>
            {environments.map((env: Environment) => (
              <option key={env.id} value={env.id}>{env.name}</option>
            ))}
          </Select>
          <Button onClick={openCreate}>
            <Plus className="h-4 w-4" /> New component
          </Button>
        </div>
      </header>

      <Card>
        <div className="mb-4 grid gap-3 md:grid-cols-4">
          <Input
            placeholder="Search by name"
            value={filters.q}
            onChange={(e) => setFilters({ ...filters, q: e.target.value })}
          />
          <Select value={filters.type} onChange={(e) => setFilters({ ...filters, type: e.target.value })}>
            <option value="">All types</option>
            {COMPONENT_TYPES.map((type) => (
              <option key={type} value={type}>{prettyType(type)}</option>
            ))}
          </Select>
          <Select value={filters.criticality} onChange={(e) => setFilters({ ...filters, criticality: e.target.value })}>
            <option value="">All criticality</option>
            {CRITICALITIES.map((value) => <option key={value} value={value}>{value}</option>)}
          </Select>
          <Select value={filters.status} onChange={(e) => setFilters({ ...filters, status: e.target.value })}>
            <option value="">All status</option>
            {STATUSES.map((value) => <option key={value} value={value}>{value}</option>)}
          </Select>
        </div>

        {loading ? (
          <div className="space-y-2">
            {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-12" />)}
          </div>
        ) : components.length === 0 ? (
          <EmptyState title="No components match" description="Adjust the filters or create a component." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-xs uppercase tracking-wider text-muted">
                  <th className="pb-3">Component</th>
                  <th className="pb-3">Type</th>
                  <th className="pb-3">Criticality</th>
                  <th className="pb-3">Status</th>
                  <th className="pb-3">Owner</th>
                  <th className="pb-3">Dependencies</th>
                  <th className="pb-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {components.map((component) => (
                  <tr key={component.id} className="hover:bg-elevated/40">
                    <td className="py-3">
                      <button onClick={() => setSelected(component)} className="text-left">
                        <div className="font-medium text-slate-100 hover:text-accent">{component.name}</div>
                        <div className="text-xs text-muted">{component.description || "No description"}</div>
                      </button>
                    </td>
                    <td className="py-3 text-muted">{prettyType(component.type)}</td>
                    <td className="py-3">
                      <Badge tone={component.criticality === "critical" ? "danger" : component.criticality === "high" ? "warning" : "neutral"}>
                        {component.criticality}
                      </Badge>
                    </td>
                    <td className="py-3">
                      <span className={`badge ${statusTone(component.status)}`}>{component.status}</span>
                    </td>
                    <td className="py-3 text-muted">{component.owner || "—"}</td>
                    <td className="py-3 text-muted">
                      {component.depends_on_count ?? 0} out · {component.depended_on_by_count ?? 0} in
                    </td>
                    <td className="py-3">
                      <div className="flex justify-end gap-1">
                        <Button variant="ghost" size="sm" onClick={() => openEdit(component)}>
                          <Pencil className="h-3.5 w-3.5" />
                        </Button>
                        <Button variant="ghost" size="sm" onClick={() => remove(component)}>
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {selected ? (
        <Card title={selected.name} subtitle={prettyType(selected.type)} action={<Button variant="ghost" size="sm" onClick={() => setSelected(null)}><X className="h-4 w-4" /></Button>}>
          <ComponentDetail componentId={selected.id} environmentId={environmentId} />
        </Card>
      ) : null}

      <Modal
        open={modalOpen}
        title={editing ? "Edit component" : "New component"}
        onClose={() => setModalOpen(false)}
        width="max-w-[720px]"
        footer={
          <div className="flex items-center justify-end gap-3">
            <Button variant="secondary" onClick={() => setModalOpen(false)}>Cancel</Button>
            <Button loading={saving} onClick={save}>{editing ? "Save changes" : "Create"}</Button>
          </div>
        }
      >
        <div className="space-y-5">
          <Field label="Name">
            <Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </Field>
          <Field label="Description">
            <Textarea
              value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })}
              className="min-h-[96px]"
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Type">
              <Select value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value })}>
                {COMPONENT_TYPES.map((type) => <option key={type} value={type}>{prettyType(type)}</option>)}
              </Select>
            </Field>
            <Field label="Status">
              <Select value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                {STATUSES.map((value) => <option key={value} value={value}>{value}</option>)}
              </Select>
            </Field>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Criticality">
              <Select value={form.criticality} onChange={(e) => setForm({ ...form, criticality: e.target.value })}>
                {CRITICALITIES.map((value) => <option key={value} value={value}>{value}</option>)}
              </Select>
            </Field>
            <Field label="Owner">
              <Input value={form.owner} onChange={(e) => setForm({ ...form, owner: e.target.value })} />
            </Field>
          </div>
          <Field label="Monthly cost (USD)" hint="Optional cost overlay">
            <Input type="number" min="0" step="0.01" value={form.cost_per_month} onChange={(e) => setForm({ ...form, cost_per_month: Number(e.target.value) })} />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="On-call team"><Input value={form.on_call_team} onChange={(e) => setForm({ ...form, on_call_team: e.target.value })} /></Field>
            <Field label="Business impact"><Input value={form.business_impact} onChange={(e) => setForm({ ...form, business_impact: e.target.value })} /></Field>
          </div>
          <Field label="Escalation path"><Input value={form.escalation} onChange={(e) => setForm({ ...form, escalation: e.target.value })} /></Field>
          <Field label="SLO target (%)"><Input type="number" min="0" max="100" step="0.1" value={form.slo_target} onChange={(e) => setForm({ ...form, slo_target: Number(e.target.value) })} /></Field>
          <Field label="Tags" hint="Comma separated">
            <Input value={form.tags} onChange={(e) => setForm({ ...form, tags: e.target.value })} />
          </Field>
        </div>
      </Modal>
    </div>
  );
}

function ComponentDetail({ componentId, environmentId }: { componentId: string; environmentId: string }) {
  const toast = useToast();
  const [detail, setDetail] = useState<any>(null);
  const [notes, setNotes] = useState<any[]>([]);
  const [statusHistory, setStatusHistory] = useState<any[]>([]);
  const [noteBody, setNoteBody] = useState("");
  const [savingNote, setSavingNote] = useState(false);
  useEffect(() => {
    api.get(`/components/${componentId}`).then(setDetail).catch(() => {});
    api.get(`/components/${componentId}/notes`).then((data: any) => setNotes(data.items || [])).catch(() => {});
    api.get(`/components/${componentId}/status-history`).then((data: any) => setStatusHistory(data.items || [])).catch(() => {});
  }, [componentId]);
  async function addNote() {
    if (!noteBody.trim()) return;
    setSavingNote(true);
    try {
      const note = await api.post(`/components/${componentId}/notes`, { body: noteBody, author: "operator" });
      setNotes((current) => [note, ...current]);
      setNoteBody("");
      toast.push("Note added.", "success");
    } catch (e: any) {
      toast.push(e.message, "error");
    } finally {
      setSavingNote(false);
    }
  }
  if (!detail) return <div className="text-muted">Loading…</div>;
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <div>
        <div className="label mb-2">Depends on</div>
        {detail.depends_on.length === 0 ? (
          <p className="text-sm text-muted">No upstream dependencies.</p>
        ) : (
          <ul className="space-y-2">
            {detail.depends_on.map((entry: any) => (
              <li key={entry.dependency_id} className="rounded-lg border border-border bg-surface/50 p-3">
                <div className="flex items-center justify-between">
                  <span className="text-sm text-slate-100">{entry.component.name}</span>
                  <Badge tone="neutral">{entry.policy}</Badge>
                </div>
                <div className="mt-1 text-xs text-muted">Group: {entry.group_key} · {entry.description || "No note"}</div>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div>
        <div className="label mb-2">Depended on by</div>
        {detail.depended_on_by.length === 0 ? (
          <p className="text-sm text-muted">No downstream dependents.</p>
        ) : (
          <ul className="space-y-2">
            {detail.depended_on_by.map((entry: any) => (
              <li key={entry.dependency_id} className="rounded-lg border border-border bg-surface/50 p-3">
                <div className="flex items-center justify-between">
                  <span className="text-sm text-slate-100">{entry.component.name}</span>
                  <Badge tone="neutral">{entry.policy}</Badge>
                </div>
                <div className="mt-1 text-xs text-muted">Group: {entry.group_key}</div>
              </li>
            ))}
          </ul>
        )}
      </div>
      {detail.reachable_operations.length > 0 ? (
        <div className="md:col-span-2">
          <div className="label mb-2">Reachable business operations</div>
          <div className="flex flex-wrap gap-2">
            {detail.reachable_operations.map((op: any) => (
              <Badge key={op.id} tone="accent">{op.name}</Badge>
            ))}
          </div>
        </div>
      ) : null}
      <div className="md:col-span-2">
        <div className="label mb-2">Import provenance</div>
        <p className="text-sm text-slate-300">{detail.metadata && Object.keys(detail.metadata).length ? JSON.stringify(detail.metadata) : "No import metadata recorded."}</p>
      </div>
      <div className="md:col-span-2">
        <div className="label mb-2">Status history</div>
        {statusHistory.length === 0 ? (
          <p className="text-sm text-muted">No status changes recorded.</p>
        ) : (
          <ul className="space-y-1 text-xs text-slate-300">
            {statusHistory.map((item) => (
              <li key={item.id} className="flex items-center justify-between rounded border border-border bg-surface/50 px-2 py-1">
                <span>{item.status}</span>
                <span className="text-muted">{new Date(item.recorded_at).toLocaleString()}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="md:col-span-2">
        <div className="label mb-2">Cost overlay</div>
        <p className="text-sm text-slate-300">Estimated monthly cost: <span className="font-mono text-accent">${Number(detail.cost_per_month || 0).toFixed(2)}</span></p>
      </div>
      <div className="md:col-span-2">
        <div className="label mb-2">Notes</div>
        <div className="space-y-2">
          <Textarea value={noteBody} onChange={(e) => setNoteBody(e.target.value)} placeholder="Add an annotation…" />
          <div className="flex justify-end">
            <Button size="sm" loading={savingNote} onClick={addNote}>Add note</Button>
          </div>
          {notes.length === 0 ? (
            <p className="text-sm text-muted">No notes yet.</p>
          ) : (
            <ul className="space-y-2">
              {notes.map((note) => (
                <li key={note.id} className="rounded-lg border border-border bg-surface/50 p-3">
                  <div className="flex items-center justify-between text-xs text-muted">
                    <span>{note.author}</span>
                    <span>{new Date(note.created_at).toLocaleString()}</span>
                  </div>
                  <p className="mt-1 text-sm text-slate-300 whitespace-pre-wrap">{note.body}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
