import { useEffect, useState } from "react";
import { AlertTriangle, Palette, RotateCcw } from "lucide-react";
import { applyTheme, getSavedTheme, THEME_PRESETS } from "../lib/theme";
import { api } from "../api";
import { useToast } from "../components/Toast";
import { Badge, Button, Card, EmptyState, Skeleton } from "../components/ui";
import type { Workspace } from "../types";

export default function Settings() {
  const toast = useToast();
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [settings, setSettings] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [resetting, setResetting] = useState(false);
  const [theme, setTheme] = useState(getSavedTheme());

  useEffect(() => {
    Promise.all([api.get("/workspace"), api.get("/settings")])
      .then(([workspaceData, settingsData]) => {
        setWorkspace(workspaceData);
        setSettings(settingsData);
      })
      .catch((e) => toast.push(e.message, "error"))
      .finally(() => setLoading(false));
  }, []);

  async function resetDemo() {
    if (!window.confirm("Reset all demonstration data? Local edits will be removed.")) return;
    setResetting(true);
    try {
      await api.post("/demo/reset");
      toast.push("Demonstration data restored.", "success");
      const [workspaceData] = await Promise.all([api.get("/workspace")]);
      setWorkspace(workspaceData);
    } catch (e: any) {
      toast.push(e.message, "error");
    } finally {
      setResetting(false);
    }
  }

  if (loading) return <div className="space-y-2">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-20" />)}</div>;

  return (
    <div className="space-y-6">
      <header>
        <div className="label">Settings</div>
        <h1 className="mt-1 text-3xl font-semibold text-slate-100">Workspace and runtime</h1>
        <p className="mt-1 text-sm text-muted">Configuration, demo data and optional AI assistance.</p>
      </header>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Workspace" subtitle={workspace?.workspace.name}>
          <div className="space-y-2 text-sm">
            <div className="flex items-center justify-between">
              <span className="text-muted">Slug</span>
              <span className="text-slate-100">{workspace?.workspace.slug}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-muted">Demo data</span>
              <Badge tone={workspace?.workspace.is_demo ? "accent" : "neutral"}>{workspace?.workspace.is_demo ? "Yes" : "No"}</Badge>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-muted">Created</span>
              <span className="text-slate-100">{workspace?.workspace.created_at}</span>
            </div>
          </div>
        </Card>

        <Card title="Runtime" subtitle="Backend configuration">
          <div className="space-y-2 text-sm">
            <div className="flex items-center justify-between">
              <span className="text-muted">Engine version</span>
              <span className="text-slate-100">{settings?.engine_version || "—"}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-muted">Authentication</span>
              <span className="text-slate-100">{settings?.auth_mode}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-muted">Rate limit</span>
              <span className="text-slate-100">{settings?.rate_limit_per_minute} req/min</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-muted">AI assistance</span>
              <Badge tone={settings?.ai_enabled ? "success" : "neutral"}>{settings?.ai_enabled ? settings?.ai_model : "Disabled"}</Badge>
            </div>
          </div>
        </Card>
      </div>

      <Card title="AI assistance" subtitle="Optional, never the source of truth">
        <div className="space-y-3 text-sm text-slate-300">
          <p>
            AI explains simulation results, summarises dependencies and proposes model drafts. It cannot modify simulation output or apply changes without confirmation.
          </p>
          <p className="text-muted">
            Enable it by setting <code className="rounded bg-elevated px-1.5 py-0.5 text-xs">AFTERMATH_AI_API_KEY</code> (and optionally <code className="rounded bg-elevated px-1.5 py-0.5 text-xs">AFTERMATH_AI_BASE_URL</code>, <code className="rounded bg-elevated px-1.5 py-0.5 text-xs">AFTERMATH_AI_MODEL</code>) before starting the backend. The product is fully functional without it.
          </p>
          <div className="rounded-lg border border-warning/30 bg-warning/5 px-3 py-2 text-xs text-warning">
            <AlertTriangle className="mr-1 inline h-3.5 w-3.5" />
            AI proposals start components with status "unknown"; review before use.
          </div>
        </div>
      </Card>

      <Card title="Environments" subtitle="Modelled environments in this workspace">
        {workspace?.environments.length ? (
          <div className="space-y-2">
            {workspace.environments.map((env) => (
              <div key={env.id} className="flex items-center justify-between rounded-lg border border-border bg-surface/50 px-3 py-2 text-sm">
                <div>
                  <div className="font-medium text-slate-100">{env.name}</div>
                  <div className="text-xs text-muted">{env.description}</div>
                </div>
                <Badge tone="neutral">{env.kind}</Badge>
              </div>
            ))}
          </div>
        ) : (
          <EmptyState title="No environments" description="Environments are created with the workspace." />
        )}
      </Card>

      <Card title="Theme" subtitle="Accent color and control-room tone">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {THEME_PRESETS.map((preset) => (
            <button
              key={preset.id}
              onClick={() => {
                applyTheme(preset.id);
                setTheme(preset.id);
                toast.push(`${preset.name} applied.`, "success");
              }}
              className={`rounded-md border p-3 text-left transition-colors ${
                theme === preset.id ? "border-accent bg-accent/10" : "border-border bg-surface/50 hover:border-borderStrong"
              }`}
            >
              <div className="flex items-center gap-2">
                <span className="h-3 w-3 rounded-full" style={{ backgroundColor: `rgb(${preset.rgb})` }} />
                <span className="text-sm font-medium text-slate-100">{preset.name}</span>
              </div>
              <p className="mt-1 text-xs text-muted">{preset.description}</p>
            </button>
          ))}
        </div>
      </Card>

      <Card title="Demonstration data" subtitle="Reset to the seeded university estate">
        <div className="space-y-3 text-sm text-slate-300">
          <p>
            Resetting restores the Northfield University demonstration model and removes local edits, scenarios and runs.
          </p>
          <Button variant="danger" onClick={resetDemo} loading={resetting}>
            <RotateCcw className="h-4 w-4" /> Reset demonstration data
          </Button>
        </div>
      </Card>
    </div>
  );
}
