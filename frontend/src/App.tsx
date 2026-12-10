import { Routes, Route } from "react-router-dom";
import { ToastProvider } from "./components/Toast";
import Layout from "./components/Layout";
import Overview from "./pages/Overview";
import Infrastructure from "./pages/Infrastructure";
import Maintenance from "./pages/Maintenance";
import Topology from "./pages/Topology";
import TopologyDiff from "./pages/TopologyDiff";
import Webhooks from "./pages/Webhooks";
import Simulations from "./pages/Simulations";
import StatusPage from "./pages/StatusPage";
import SimulationDetail from "./pages/SimulationDetail";
import AuditLog from "./pages/AuditLog";
import BlastRadius from "./pages/BlastRadius";
import Demo from "./pages/Demo";
import ConnectDatabase from "./pages/ConnectDatabase";
import Resilience from "./pages/Resilience";
import Compare from "./pages/Compare";
import Reports from "./pages/Reports";
import Planning from "./pages/Planning";
import Settings from "./pages/Settings";

export default function App() {
  return (
    <ToastProvider>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<Overview />} />
          <Route path="/infrastructure" element={<Infrastructure />} />
          <Route path="/topology" element={<Topology />} />
          <Route path="/topology-diff" element={<TopologyDiff />} />
          <Route path="/simulations" element={<Simulations />} />
          <Route path="/simulations/:id" element={<SimulationDetail />} />
          <Route path="/audit" element={<AuditLog />} />
          <Route path="/blast" element={<BlastRadius />} />
          <Route path="/demo" element={<Demo />} />
          <Route path="/connect" element={<ConnectDatabase />} />
          <Route path="/resilience" element={<Resilience />} />
          <Route path="/compare" element={<Compare />} />
          <Route path="/reports" element={<Reports />} />
          <Route path="/planning" element={<Planning />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/webhooks" element={<Webhooks />} />
          <Route path="/status" element={<StatusPage />} />
          <Route path="/maintenance" element={<Maintenance />} />
        </Route>
      </Routes>
    </ToastProvider>
  );
}
