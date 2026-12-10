import { useState } from "react";
import { PlayCircle } from "lucide-react";
import { Link } from "react-router-dom";
import { Card, Button } from "../components/ui";

const STEPS = [
  { title: "1. Inspect the estate", body: "Open Infrastructure to review components, owners, criticality, and dependencies.", link: "/infrastructure" },
  { title: "2. Run a failure simulation", body: "Go to Simulations, select a scenario, and inspect the blast radius.", link: "/simulations" },
  { title: "3. Review resilience findings", body: "Open Resilience to see single points of failure and recommendations.", link: "/resilience" },
  { title: "4. Compare topologies", body: "Use Topology diff to compare two simulation snapshots.", link: "/topology-diff" },
  { title: "5. Connect your own data", body: "Use Connect DB to import components and dependencies from an existing database.", link: "/connect" },
];

export default function Demo() {
  const [step, setStep] = useState(0);
  const current = STEPS[step];
  return (
    <div className="space-y-6">
      <header>
        <div className="label">Guided demo</div>
        <h1 className="mt-1 text-3xl font-semibold text-slate-100">AFTERMATH walkthrough</h1>
        <p className="mt-1 text-sm text-muted">A short guided tour for judges and new users.</p>
      </header>
      <Card title={current.title} subtitle={`Step ${step + 1} of ${STEPS.length}`}>
        <p className="text-sm text-slate-300">{current.body}</p>
        <div className="mt-4 flex gap-2">
          <Link to={current.link}><Button>Open step</Button></Link>
          <Button variant="secondary" onClick={() => setStep((value) => Math.max(0, value - 1))} disabled={step === 0}>Back</Button>
          <Button variant="secondary" onClick={() => setStep((value) => Math.min(STEPS.length - 1, value + 1))} disabled={step === STEPS.length - 1}>Next</Button>
        </div>
      </Card>
      <Card title="Demo limitations" subtitle="What this static deployment can and cannot do">
        <ul className="space-y-2 text-sm text-slate-300">
          <li>This GitHub Pages deployment contains the frontend only. The FastAPI backend is not hosted here, so data-backed screens need a separately running backend.</li>
          <li>No operational data is fabricated. Empty and error states are shown when the backend is unavailable.</li>
          <li>Full functionality requires cloning the repository and starting the backend as documented in the README.</li>
        </ul>
        <div className="mt-3">
          <a href="https://github.com/IlZerolI/aftermath" target="_blank" rel="noreferrer" className="text-xs text-accent hover:underline">
            Open the repository and setup instructions
          </a>
        </div>
      </Card>
    </div>
  );
}
