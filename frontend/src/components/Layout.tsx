import { NavLink, Outlet } from "react-router-dom";
import {
  Activity,
  Boxes,
  CalendarClock,
  Database,
  GitBranch,
  GitCompare,
  LayoutDashboard,
  Network,
  ScrollText,
  Settings as SettingsIcon,
  ShieldAlert,
  ShieldCheck,
  Target,
  PlayCircle,
  Webhook,
} from "lucide-react";
import { clsx } from "clsx";
import CommandPalette from "./CommandPalette";
import BackendStatus from "./BackendStatus";

const nav = [
  { to: "/", label: "Overview", icon: LayoutDashboard },
  { to: "/demo", label: "Guided demo", icon: PlayCircle },
  { to: "/infrastructure", label: "Infrastructure", icon: Boxes },
  { to: "/connect", label: "Connect DB", icon: Database },
  { to: "/topology", label: "Topology", icon: Network },
  { to: "/topology-diff", label: "Topology diff", icon: GitCompare },
  { to: "/simulations", label: "Simulations", icon: Activity },
  { to: "/blast", label: "Blast radius", icon: Target },
  { to: "/resilience", label: "Resilience", icon: ShieldAlert },
  { to: "/compare", label: "Compare", icon: GitBranch },
  { to: "/planning", label: "Planning", icon: GitBranch },
  { to: "/reports", label: "Reports", icon: ScrollText },
  { to: "/settings", label: "Settings", icon: SettingsIcon },
  { to: "/status", label: "Status page", icon: Activity },
  { to: "/maintenance", label: "Maintenance", icon: CalendarClock },
  { to: "/webhooks", label: "Webhooks", icon: Webhook },
  { to: "/audit", label: "Audit log", icon: ShieldCheck },
];

export default function Layout() {
  return (
    <div className="flex h-screen overflow-hidden bg-surface">
      <CommandPalette />
      <aside className="hidden w-60 flex-shrink-0 border-r border-border bg-panel md:flex md:flex-col">
        <div className="border-b border-border px-5 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-8 w-8 items-center justify-center border border-accent bg-accent/10 text-accent">
              <ShieldAlert className="h-4 w-4" />
            </div>
            <div>
              <div className="font-mono text-sm font-semibold tracking-wider text-ink">AFTERMATH</div>
              <div className="text-[10px] uppercase tracking-[0.2em] text-muted">Dependency intelligence</div>
            </div>
          </div>
        </div>
        <nav className="flex-1 space-y-px px-3 py-4">
          {nav.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              className={({ isActive }) =>
                clsx(
                  "flex items-center gap-3 border-l-2 px-3 py-2 text-sm transition-colors duration-150",
                  isActive
                    ? "border-accent bg-accent/5 text-ink"
                    : "border-transparent text-muted hover:bg-elevated/60 hover:text-ink"
                )
              }
            >
              <item.icon className="h-4 w-4" />
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="border-t border-border px-5 py-3 text-[10px] uppercase tracking-[0.2em] text-muted">
          <span className="mr-2 inline-block h-1.5 w-1.5 bg-success" />
          Deterministic engine
        </div>
      </aside>

      <main className="flex-1 overflow-y-auto">
        <div className="mx-auto max-w-7xl px-4 py-6 md:px-8 md:py-8">
          <BackendStatus />
          <Outlet />
        </div>
      </main>
    </div>
  );
}
