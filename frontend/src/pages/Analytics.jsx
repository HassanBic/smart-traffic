import { Bar, BarChart, CartesianGrid, Cell, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { EMERGENCY, INCIDENT_TYPES, MODES } from "../api";
import { usePolling } from "./Monitoring";

export const MODE_COLORS = { manual: "#7b8794", fixed: "#d98e04", adaptive: "#0a4a8f" };
const TYPE_COLORS = ["#0a4a8f", "#d98e04", "#1f9d5c", "#b8457a", "#6b5fc7", "#c0562a"];

export function ModeBars({ modes, field, unit }) {
  const data = modes.map((m) => ({ name: MODES[m.mode]?.name || m.mode, value: m[field], mode: m.mode }));
  return (
    <ResponsiveContainer width="100%" height={200}>
      <BarChart data={data} margin={{ top: 16, right: 8, bottom: 0, left: -14 }}>
        <CartesianGrid stroke="#e3e9ef" vertical={false} />
        <XAxis dataKey="name" tick={{ fontSize: 13 }} />
        <YAxis tick={{ fontSize: 12 }} />
        <Tooltip formatter={(v) => [`${v} ${unit}`, ""]} separator="" />
        <Bar dataKey="value" isAnimationActive={false} maxBarSize={64} label={{ position: "top", fontSize: 13, fill: "#14253a" }}>
          {data.map((d) => <Cell key={d.mode} fill={MODE_COLORS[d.mode] || "#888"} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

export function CountBars({ counts, names = {}, height = 220 }) {
  const data = Object.entries(counts || {}).map(([k, v]) => ({ name: names[k] || k, value: v })).sort((a, b) => b.value - a.value);
  if (!data.length) return <div className="empty">No data yet.</div>;
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} layout="vertical" margin={{ top: 0, right: 30, bottom: 0, left: 10 }}>
        <XAxis type="number" hide allowDecimals={false} />
        <YAxis type="category" dataKey="name" width={140} tick={{ fontSize: 13 }} />
        <Tooltip />
        <Bar dataKey="value" name="Count" fill="#0a4a8f" isAnimationActive={false} maxBarSize={22} label={{ position: "right", fontSize: 13, fill: "#14253a" }} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function ModeComparison({ modes }) {
  if (!modes?.length) return <div className="empty">Run the simulation for a minute in each mode to compare them.</div>;
  return (
    <div className="grid cols-4">
      <div><h3>Average wait (s)</h3><ModeBars modes={modes} field="avg_wait" unit="s" /></div>
      <div><h3>Average queue (vehicles)</h3><ModeBars modes={modes} field="avg_queue" unit="vehicles" /></div>
      <div><h3>Vehicles served per hour</h3><ModeBars modes={modes} field="throughput_per_hour" unit="/ h" /></div>
      <div><h3>CO₂ per vehicle (g)</h3><ModeBars modes={modes} field="co2_g_per_vehicle" unit="g" /></div>
    </div>
  );
}

export default function Analytics() {
  const data = usePolling("/api/analytics/summary", 8000);
  if (!data) return <div className="empty">Loading…</div>;
  const kinds = Object.keys(INCIDENT_TYPES);
  return (
    <>
      <div className="page-head"><div>
        <h1>Analytics</h1>
        <p>How the three control modes compare, and what the video analysis has found so far.
          Lower wait, queue and CO₂ are better; the comparison is fair when each mode ran with similar traffic volume.</p>
      </div></div>
      <div className="panel">
        <h2>Control modes compared</h2>
        <ModeComparison modes={data.modes} />
        {data.modes.length > 0 && <div className="table-wrap" style={{ marginTop: 10 }}>
          <table>
            <thead><tr><th>Mode</th><th>Simulated time</th><th>Avg wait</th><th>Avg queue</th><th>Served</th><th>Per hour</th><th>CO₂ / vehicle</th><th>Fuel / vehicle</th></tr></thead>
            <tbody>{data.modes.map((m) => (
              <tr key={m.mode}><td><b>{MODES[m.mode]?.name}</b></td><td>{m.sim_minutes} min</td><td>{m.avg_wait}s</td><td>{m.avg_queue}</td>
                <td>{m.served}</td><td>{m.throughput_per_hour}</td><td>{m.co2_g_per_vehicle} g</td><td>{m.fuel_ml_per_vehicle} ml</td></tr>
            ))}</tbody>
          </table>
        </div>}
      </div>
      <div className="grid cols-3" style={{ marginTop: 16 }}>
        <div className="panel"><h2>Incidents by type</h2><CountBars counts={data.incidents_by_type} names={INCIDENT_TYPES} /></div>
        <div className="panel"><h2>Vehicles seen in videos</h2><CountBars counts={data.vehicles_by_type} /></div>
        <div className="panel"><h2>Emergency vehicles given priority</h2>
          <CountBars counts={data.emergencies_by_type} names={EMERGENCY} />
          {data.emergencies > 0 && <p className="small muted">Average time to clear the junction: {data.avg_clearance}s.</p>}
        </div>
      </div>
      <div className="panel" style={{ marginTop: 16 }}>
        <h2>Incidents per day</h2>
        {data.incidents_by_day.length ? (
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={data.incidents_by_day} margin={{ top: 5, right: 8, bottom: 0, left: -14 }}>
              <CartesianGrid stroke="#e3e9ef" vertical={false} />
              <XAxis dataKey="day" tick={{ fontSize: 12 }} /><YAxis tick={{ fontSize: 12 }} allowDecimals={false} />
              <Tooltip /><Legend />
              {kinds.map((k, i) => <Bar key={k} dataKey={k} name={INCIDENT_TYPES[k]} stackId="a" fill={TYPE_COLORS[i]} isAnimationActive={false} maxBarSize={48} />)}
            </BarChart>
          </ResponsiveContainer>
        ) : <div className="empty">No incidents recorded yet. Upload a video to begin.</div>}
      </div>
    </>
  );
}
