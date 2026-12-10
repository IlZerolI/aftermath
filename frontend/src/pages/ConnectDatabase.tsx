import { useEffect, useState } from "react";
import { Database, Play, Upload } from "lucide-react";
import { api, buildQuery } from "../api";
import { useToast } from "../components/Toast";
import { Badge, Button, Card, EmptyState, Field, Input, Select, Skeleton, Textarea } from "../components/ui";
import type { Workspace } from "../types";

const DEFAULT_COMPONENTS_QUERY =
  "SELECT name, description, type, status, criticality, owner, tags FROM components";
const DEFAULT_DEPENDENCIES_QUERY =
  "SELECT source, target, policy, group_key, threshold, importance, description, fallback_exists FROM dependencies";

export default function ConnectDatabase() {
  const toast = useToast();
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [environmentId, setEnvironmentId] = useState("");
  const [databaseUrl, setDatabaseUrl] = useState("");
  const [componentsQuery, setComponentsQuery] = useState(DEFAULT_COMPONENTS_QUERY);
  const [dependenciesQuery, setDependenciesQuery] = useState(DEFAULT_DEPENDENCIES_QUERY);
  const [testing, setTesting] = useState(false);
  const [importing, setImporting] = useState(false);
  const [preview, setPreview] = useState<any>(null);

  useEffect(() => {
    api.get("/workspace").then((data: Workspace) => {
      setWorkspace(data);
      setEnvironmentId(data.default_environment_id);
    });
  }, []);

  async function testConnection() {
    setTesting(true);
    setPreview(null);
    try {
      const result = await api.post("/integrations/database/test", {
        database_url: databaseUrl,
        components_query: componentsQuery,
        dependencies_query: dependenciesQuery,
      });
      setPreview(result);
      toast.push("Connection successful.", "success");
    } catch (e: any) {
      toast.push(e.message, "error");
    } finally {
      setTesting(false);
    }
  }

  async function importData() {
    setImporting(true);
    try {
      const result = await api.post("/integrations/database/import", {
        database_url: databaseUrl,
        environment_id: environmentId,
        components_query: componentsQuery,
        dependencies_query: dependenciesQuery,
      });
      toast.push(
        `Imported ${result.components_created} new and updated ${result.components_updated} components; ${result.dependencies_created} dependencies created.`,
        "success"
      );
      if (result.warnings?.length) {
        result.warnings.slice(0, 5).forEach((warning: string) => toast.push(warning, "info"));
      }
      setPreview(null);
    } catch (e: any) {
      toast.push(e.message, "error");
    } finally {
      setImporting(false);
    }
  }

  return (
    <div className="space-y-6">
      <header>
        <div className="label">Database connector</div>
        <h1 className="mt-1 text-3xl font-semibold text-ink">Connect an existing database</h1>
        <p className="mt-1 text-sm text-muted">
          Paste a read-only connection string and provide SELECT queries that return components and dependencies. AFTERMATH imports the results into the selected environment without modifying the source database.
        </p>
      </header>

      <Card title="Connection" subtitle="Read-only access only">
        <div className="space-y-4">
          <Field label="Environment">
            <Select value={environmentId} onChange={(e) => setEnvironmentId(e.target.value)}>
              {(workspace?.environments || []).map((env) => (
                <option key={env.id} value={env.id}>{env.name}</option>
              ))}
            </Select>
          </Field>
          <Field label="Database URL" hint="Example: postgresql://user:password@host:5432/dbname">
            <Input
              type="password"
              value={databaseUrl}
              onChange={(e) => setDatabaseUrl(e.target.value)}
              placeholder="postgresql://readonly:secret@db.example.com:5432/production"
            />
          </Field>
          <Field label="Components query" hint="Must return a name column. Optional columns: description, type, status, criticality, owner, tags.">
            <Textarea value={componentsQuery} onChange={(e) => setComponentsQuery(e.target.value)} />
          </Field>
          <Field label="Dependencies query" hint="Must return source and target component names. Optional columns: policy, group_key, threshold, importance, description, fallback_exists.">
            <Textarea value={dependenciesQuery} onChange={(e) => setDependenciesQuery(e.target.value)} />
          </Field>
          <div className="flex gap-2">
            <Button onClick={testConnection} loading={testing} disabled={!databaseUrl.trim()}>
              <Play className="h-4 w-4" /> Test and preview
            </Button>
            <Button
              variant="secondary"
              onClick={importData}
              loading={importing}
              disabled={!databaseUrl.trim() || !preview}
            >
              <Upload className="h-4 w-4" /> Import into workspace
            </Button>
          </div>
        </div>
      </Card>

      {preview ? (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card title="Components preview" subtitle={`${preview.component_rows} row(s)`}>
            {preview.component_sample.length === 0 ? (
              <EmptyState title="No component rows" description="The query returned no data." />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="text-left text-muted">
                      {preview.component_columns.map((column: string) => (
                        <th key={column} className="pb-2 pr-3">{column}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {preview.component_sample.map((row: any, index: number) => (
                      <tr key={index}>
                        {preview.component_columns.map((column: string) => (
                          <td key={column} className="py-2 pr-3 text-ink">{String(row[column] ?? "")}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
          <Card title="Dependencies preview" subtitle={`${preview.dependency_rows} row(s)`}>
            {preview.dependency_sample.length === 0 ? (
              <EmptyState title="No dependency rows" description="The query returned no data." />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="text-left text-muted">
                      {preview.dependency_columns.map((column: string) => (
                        <th key={column} className="pb-2 pr-3">{column}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {preview.dependency_sample.map((row: any, index: number) => (
                      <tr key={index}>
                        {preview.dependency_columns.map((column: string) => (
                          <td key={column} className="py-2 pr-3 text-ink">{String(row[column] ?? "")}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      ) : (
        <EmptyState title="No preview yet" description="Test a connection to inspect the returned columns and rows." />
      )}

      <Card title="Security notes" subtitle="Read-only by design">
        <ul className="list-disc space-y-1 pl-5 text-sm text-muted">
          <li>Use a database user with SELECT-only permissions.</li>
          <li>Only SELECT statements are accepted; multiple statements are rejected.</li>
          <li>The source database is never modified by AFTERMATH.</li>
          <li>For production use, store credentials in a secret manager rather than pasting them into the browser.</li>
        </ul>
      </Card>
    </div>
  );
}
