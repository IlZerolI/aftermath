export function prettyType(type: string): string {
  return type.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function severityTone(severity: string): string {
  switch (severity) {
    case "critical":
      return "border-danger/40 bg-danger/10 text-danger";
    case "high":
      return "border-warning/40 bg-warning/10 text-warning";
    case "medium":
      return "border-cyan/40 bg-cyan/10 text-cyan";
    default:
      return "border-border bg-elevated text-muted";
  }
}

export function statusTone(status: string): string {
  switch (status) {
    case "healthy":
      return "border-success/40 bg-success/10 text-success";
    case "degraded":
      return "border-warning/40 bg-warning/10 text-warning";
    case "unavailable":
      return "border-danger/40 bg-danger/10 text-danger";
    case "maintenance":
      return "border-accent/40 bg-accent/10 text-accent";
    default:
      return "border-border bg-elevated text-muted";
  }
}

export function impactTone(classification: string): string {
  switch (classification) {
    case "SEVERE":
      return "border-danger/50 bg-danger/15 text-danger";
    case "HIGH":
      return "border-warning/50 bg-warning/15 text-warning";
    case "MODERATE":
      return "border-cyan/50 bg-cyan/15 text-cyan";
    default:
      return "border-success/50 bg-success/15 text-success";
  }
}

export function shortDate(value?: string): string {
  if (!value) return "—";
  try {
    return new Date(value).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return value;
  }
}

export function componentIcon(type: string): string {
  const map: Record<string, string> = {
    application: "App",
    api_service: "API",
    database: "DB",
    auth_provider: "Auth",
    network: "Net",
    dns: "DNS",
    storage: "Obj",
    cloud: "Cloud",
    external_provider: "Ext",
    message_queue: "Queue",
    monitoring: "Mon",
    business_operation: "Op",
    custom: "C",
  };
  return map[type] || "C";
}
