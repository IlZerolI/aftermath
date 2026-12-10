import { useEffect, useState } from "react";
import { CalendarClock, Plus } from "lucide-react";
import { api } from "../api";
import { useToast } from "../components/Toast";
import { Badge, Button, Card, EmptyState, Field, Input, Modal, Select, Skeleton, Textarea } from "../components/ui";
import type { Component } from "../types";

export default function Maintenance() {
  const toast = useToast();
  const [components, setComponents] = useState<Component[]>([]);
  const [windows, setWindows] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [open, setOpen] = useState(false);
  const [componentId, setComponentId] = useState("");
  const [startAt, setStartAt] = useState("");
  const [endAt, setEndAt] = useState("");
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);

  async function load() {
    setLoading(true);
    try {
      const [componentData, windowData] = await Promise.all([
        api.get("/components"),
        api.get("/maintenance-windows"),
      ]);
      setComponents(componentData.items || []);
      setWindows(windowData.items || []);
      if (!componentId && componentData.items?.length) setComponentId(componentData.items[0].id);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { load().catch((e) => toast.push(e.message, "error")); }, []);

  async function createWindow() {
    setSaving(true);
    try {
      await api.post("/maintenance-windows", { component_id: componentId, start_at: startAt, end_at: endAt, reason });
      toast.push("Maintenance window created.", "success");
      setOpen(false);
      setReason("");
      await load();
    } catch (e: any) {
      toast.push(e.message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function removeWindow(id: string) {
    try {
      await api.delete(`/maintenance-windows/${id}`);
      toast.push("Maintenance window removed.", "success");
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
          <div className="label">Maintenance</div>
          <h1 className="mt-1 text-3xl font-semibold text-slate-100">Scheduled windows</h1>
          <p className="mt-1 text-sm text-muted">Plan downtime and suppress expected failures.</p>
        </div>
        <Button onClick={() => setOpen(true)}><Plus className="h-4 w-4" /> New window</Button>
      </header>
      {windows.length === 0 ? (
        <EmptyState title="No maintenance windows" description="Schedule one to coordinate planned changes." />
      ) : (
        <div className="space-y-3">
          {windows.map((window) => {
            const component = components.find((item) => item.id === window.component_id);
            return (
              <Card key={window.id}>
                <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
                  <div>
                    <div className="text-sm font-semibold text-slate-100">{component?.name || window.component_id}</div>
                    <div className="mt-1 text-xs text-muted">{new Date(window.start_at).toLocaleString()} → {new Date(window.end_at).toLocaleString()}</div>
                    {window.reason ? <div className="mt-1 text-xs text-slate-300">{window.reason}</div> : null}
                  </div>
                  <Button variant="ghost" size="sm" onClick={() => removeWindow(window.id)}>Remove</Button>
                </div>
              </Card>
            );
          })}
        </div>
      )}
      <Modal open={open} title="Schedule maintenance" onClose={() => setOpen(false)}>
        <div className="space-y-4">
          <Field label="Component">
            <Select value={componentId} onChange={(e) => setComponentId(e.target.value)}>
              {components.map((component) => <option key={component.id} value={component.id}>{component.name}</option>)}
            </Select>
          </Field>
          <Field label="Start (ISO)"><Input value={startAt} onChange={(e) => setStartAt(e.target.value)} placeholder="2026-12-08T02:00:00Z" /></Field>
          <Field label="End (ISO)"><Input value={endAt} onChange={(e) => setEndAt(e.target.value)} placeholder="2026-12-08T04:00:00Z" /></Field>
          <Field label="Reason"><Textarea value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setOpen(false)}>Cancel</Button>
            <Button loading={saving} onClick={createWindow}>Schedule</Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
