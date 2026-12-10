import { useEffect, useState } from "react";

/**
 * GitHub Pages hosts only the static frontend. When the FastAPI backend is not
 * reachable, every data-backed screen will fail. This banner makes that state
 * explicit instead of letting requests fail silently.
 */
export default function BackendStatus() {
  const [available, setAvailable] = useState<boolean | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 4000);
    fetch("/api/health", { signal: controller.signal })
      .then((response) => setAvailable(response.ok))
      .catch(() => setAvailable(false))
      .finally(() => window.clearTimeout(timer));
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, []);

  if (available !== false) return null;

  return (
    <div className="mb-6 rounded-lg border border-warning/40 bg-warning/10 px-4 py-3 text-sm text-warning">
      <div className="font-semibold">Backend unavailable</div>
      <p className="mt-1 text-xs text-warning/90">
        This deployment is the static frontend only. The FastAPI backend is not
        reachable, so data-backed screens cannot load. Run the backend locally
        (see the README) or point the frontend at a deployed backend. The
        topology and documentation on this page remain readable.
      </p>
      <p className="mt-1 text-xs text-warning/90">
        Repository and setup instructions:{" "}
        <a
          href="https://github.com/IlZerolI/aftermath"
          className="underline"
          target="_blank"
          rel="noreferrer"
        >
          github.com/IlZerolI/aftermath
        </a>
      </p>
    </div>
  );
}
