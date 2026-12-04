import { NavLink, Route, Routes } from "react-router-dom";
import { MODES } from "./api";
import { useSim } from "./sim";
import Overview from "./pages/Overview";
import Control from "./pages/Control";
import Emergency from "./pages/Emergency";
import Monitoring from "./pages/Monitoring";
import Heatmaps from "./pages/Heatmaps";
import Videos from "./pages/Videos";
import { Helmets, Incidents, Plates } from "./pages/Records";
import Analytics from "./pages/Analytics";
import Reports from "./pages/Reports";

const NAV = [
  ["", [["/", "Overview"]]],
  ["Traffic simulation", [["/control", "Traffic control"], ["/emergency", "Emergency priority"], ["/monitoring", "Counts and queues"], ["/heatmaps", "Heatmaps"]]],
  ["Video analysis", [["/videos", "Upload and analyse"], ["/incidents", "Incidents"], ["/helmets", "Helmet violations"], ["/plates", "Number plates"]]],
  ["Insights", [["/analytics", "Analytics"], ["/reports", "Reports and export"]]],
];

export default function App() {
  const { frame, connected } = useSim();
  return (
    <div className="app">
      <nav className="side" aria-label="Main">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">
            <i style={{ background: "#e2463a" }} /><i style={{ background: "#f2b20a" }} /><i style={{ background: "#25c26e" }} />
          </div>
          <div><b>Smart Traffic</b><small>Adaptive signal control</small></div>
        </div>
        {NAV.map(([group, links]) => (
          <div key={group} style={{ display: "contents" }}>
            {group && <div className="group">{group}</div>}
            {links.map(([to, label]) => <NavLink key={to} to={to} end={to === "/"}>{label}</NavLink>)}
          </div>
        ))}
        <div className="foot">
          {!connected ? "Server offline" : frame?.running
            ? `Simulation running, ${MODES[frame.mode]?.name} mode` : "Simulation stopped"}
        </div>
      </nav>
      <main className="main">
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/control" element={<Control />} />
          <Route path="/emergency" element={<Emergency />} />
          <Route path="/monitoring" element={<Monitoring />} />
          <Route path="/heatmaps" element={<Heatmaps />} />
          <Route path="/videos" element={<Videos />} />
          <Route path="/incidents" element={<Incidents />} />
          <Route path="/helmets" element={<Helmets />} />
          <Route path="/plates" element={<Plates />} />
          <Route path="/analytics" element={<Analytics />} />
          <Route path="/reports" element={<Reports />} />
          <Route path="*" element={<Overview />} />
        </Routes>
      </main>
    </div>
  );
}
