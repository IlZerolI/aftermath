import { createContext, useCallback, useContext, useMemo, useState } from "react";

type Tone = "info" | "success" | "error";
type ToastItem = { id: number; message: string; tone: Tone };

type ToastContextValue = {
  push: (message: string, tone?: Tone) => void;
};

const ToastContext = createContext<ToastContextValue>({ push: () => {} });

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);

  const push = useCallback((message: string, tone: Tone = "info") => {
    const id = Date.now() + Math.random();
    setItems((current) => [...current, { id, message, tone }]);
    window.setTimeout(() => {
      setItems((current) => current.filter((item) => item.id !== id));
    }, 4500);
  }, []);

  const value = useMemo(() => ({ push }), [push]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="pointer-events-none fixed right-4 top-4 z-50 flex w-80 flex-col gap-2">
        {items.map((item) => (
          <div
            key={item.id}
            className={`pointer-events-auto rounded-lg border px-4 py-3 text-sm shadow-glow ${
              item.tone === "error"
                ? "border-danger/40 bg-danger/10 text-danger"
                : item.tone === "success"
                ? "border-success/40 bg-success/10 text-success"
                : "border-border bg-panel text-slate-100"
            }`}
          >
            {item.message}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  return useContext(ToastContext);
}
