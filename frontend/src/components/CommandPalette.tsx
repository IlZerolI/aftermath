import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Search } from "lucide-react";

const COMMANDS = [
  { label: "Overview", path: "/" },
  { label: "Infrastructure", path: "/infrastructure" },
  { label: "Connect database", path: "/connect" },
  { label: "Topology", path: "/topology" },
  { label: "Simulations", path: "/simulations" },
  { label: "Blast radius", path: "/blast" },
  { label: "Resilience", path: "/resilience" },
  { label: "Compare", path: "/compare" },
  { label: "Reports", path: "/reports" },
  { label: "Audit log", path: "/audit" },
  { label: "Settings", path: "/settings" },
];

export default function CommandPalette() {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setOpen((value) => !value);
      }
      if (event.key === "Escape") setOpen(false);
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const filtered = useMemo(() => {
    const term = query.trim().toLowerCase();
    if (!term) return COMMANDS;
    return COMMANDS.filter((command) => command.label.toLowerCase().includes(term));
  }, [query]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/60 p-4 pt-24" onClick={() => setOpen(false)}>
      <div className="w-full max-w-xl rounded-md border border-border bg-panel shadow-xl" onClick={(event) => event.stopPropagation()}>
        <div className="flex items-center gap-2 border-b border-border px-3 py-2">
          <Search className="h-4 w-4 text-muted" />
          <input
            autoFocus
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Jump to page…"
            className="w-full bg-transparent text-sm text-ink outline-none placeholder:text-muted"
          />
        </div>
        <div className="max-h-80 overflow-y-auto p-2">
          {filtered.map((command) => (
            <button
              key={command.path}
              onClick={() => {
                navigate(command.path);
                setOpen(false);
                setQuery("");
              }}
              className="flex w-full items-center rounded-sm px-3 py-2 text-left text-sm text-slate-200 hover:bg-elevated"
            >
              {command.label}
            </button>
          ))}
          {filtered.length === 0 ? <div className="px-3 py-2 text-sm text-muted">No matches.</div> : null}
        </div>
      </div>
    </div>
  );
}
