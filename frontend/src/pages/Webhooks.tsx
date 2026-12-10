import { useEffect, useState } from "react";
import { Webhook as WebhookIcon, Plus, Trash2 } from "lucide-react";
import { api } from "../api";
import { useToast } from "../components/Toast";
import { Button, Card, EmptyState, Field, Input, Modal, Select, Skeleton } from "../components/ui";

export default function Webhooks() {
  const toast = useToast();
  const [items, setItems] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [event, setEvent] = useState("simulation.completed");
  const [saving, setSaving] = useState(false);

  async function load() {
    setLoading(true);
    try {
      const data = await api.get("/webhooks");
      setItems(data.items || []);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { load().catch((e) => toast.push(e.message, "error")); }, []);

  async function create() {
    setSaving(true);
    try {
      await api.post("/webhooks", { name, url, event, enabled: true });
      toast.push("Webhook created.", "success");
      setOpen(false);
      setName(""); setUrl("");
      await load();
    } catch (e: any) {
      toast.push(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function remove(id: string) {
    try {
      await api.delete(`/webhooks/${id}`);
      toast.push("Webhook removed.", "success");
      await load();
    } catch (e: any) {
      toast.push(e.message, "error");
    }
  }

  if (loading) return <div className="space-y-2">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-16" />)}</div>;

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div>
          <div className="label">Webhooks</div>
          <h1 className="mt-1 text-3xl font-semibold text-slate-100">Webhook configuration</h1>
          <p className="mt-1 text-sm text-muted">
            Configuration only. AFTERMATH stores these endpoints but does not send events yet.
          </p>
        </div>
        <Button onClick={() => setOpen(true)}><Plus className="h-4 w-4" /> New webhook</Button>
      </header>
      {items.length === 0 ? (
        <EmptyState title="No webhooks" description="Register a planned endpoint. No deliveries are sent in this version." />
      ) : (
        <div className="space-y-3">
          {items.map((item) => (
            <Card key={item.id}>
              <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
                <div>
                  <div className="text-sm font-semibold text-slate-100">{item.name}</div>
                  <div className="mt-1 text-xs text-muted">{item.event} · {item.url}</div>
                </div>
                <Button variant="ghost" size="sm" onClick={() => remove(item.id)}><Trash2 className="h-3.5 w-3.5" /></Button>
              </div>
            </Card>
          ))}
        </div>
      )}
      <Modal open={open} title="New webhook" onClose={() => setOpen(false)}>
        <div className="space-y-4">
          <Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
          <Field label="URL"><Input value={url} onChange={(e) => setUrl(e.target.value)} /></Field>
          <Field label="Event">
            <Select value={event} onChange={(e) => setEvent(e.target.value)}>
              <option value="simulation.completed">simulation.completed</option>
              <option value="component.degraded">component.degraded</option>
              <option value="maintenance.created">maintenance.created</option>
            </Select>
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setOpen(false)}>Cancel</Button>
            <Button loading={saving} onClick={create}>Create</Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
