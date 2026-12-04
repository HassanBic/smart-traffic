import { useEffect, useState } from "react";
import { api, EMERGENCY, INCIDENT_TYPES, MODES, qs } from "../api";
import { useToast } from "../sim";
import { ModeComparison } from "./Analytics";

const EXPORTS = [
  ["incidents", "Incidents", "Every flagged incident with time, type, plate and evidence links"],
  ["vehicles", "Vehicles and plates", "Every tracked vehicle with its plate reading"],
  ["emergencies", "Emergency priority log", "Each emergency vehicle and how long clearance took"],
  ["snapshots", "Traffic history", "Counts, queues, waits and emissions every 10 simulated seconds"],
  ["events", "Control log", "Mode changes, manual commands and settings changes"],
];

export default function Reports() {
  const notify = useToast();
  const [range, setRange] = useState({ date_from: "", date_to: "" });
  const [data, setData] = useState(null);
  useEffect(() => {
    api.get(`/api/analytics/summary?${qs(range)}`).then(setData).catch((e) => notify(e.message, true));
  }, [range, notify]);
  const total = (o) => Object.values(o || {}).reduce((a, b) => a + b, 0);
  const period = range.date_from || range.date_to ? `${range.date_from || "start"} to ${range.date_to || "today"}` : "All time";

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Reports and export</h1>
          <p>Pick a period, then print the summary or download the underlying records as CSV for Excel.</p>
        </div>
        <div className="row no-print" style={{ alignItems: "flex-end" }}>
          <label className="field">From<input type="date" value={range.date_from} onChange={(e) => setRange({ ...range, date_from: e.target.value })} /></label>
          <label className="field">To<input type="date" value={range.date_to} onChange={(e) => setRange({ ...range, date_to: e.target.value })} /></label>
          <button className="btn primary" onClick={() => window.print()}>Print report</button>
        </div>
      </div>
      {data && <div className="stack">
        <div className="panel">
          <h2>Summary for {period.toLowerCase()}</h2>
          <div className="grid cols-4">
            <div className="stat"><div className="v">{data.videos_done} of {data.videos}</div><div className="l">videos analysed</div></div>
            <div className="stat wait"><div className="v">{total(data.incidents_by_type)}</div><div className="l">incidents flagged</div></div>
            <div className="stat"><div className="v">{data.plates_read}</div><div className="l">plates read from {data.vehicles_captured} vehicles</div></div>
            <div className="stat stop"><div className="v">{data.emergencies}</div><div className="l">emergency vehicles prioritised</div></div>
          </div>
        </div>
        <div className="panel"><h2>Signal control performance</h2><ModeComparison modes={data.modes} />
          {data.modes.length > 0 && <table style={{ marginTop: 8 }}>
            <thead><tr><th>Mode</th><th>Simulated time</th><th>Average wait</th><th>Average queue</th><th>Vehicles per hour</th><th>CO₂ per vehicle</th><th>Fuel per vehicle</th></tr></thead>
            <tbody>{data.modes.map((m) => (
              <tr key={m.mode}><td>{MODES[m.mode]?.name}</td><td>{m.sim_minutes} min</td><td>{m.avg_wait}s</td><td>{m.avg_queue}</td>
                <td>{m.throughput_per_hour}</td><td>{m.co2_g_per_vehicle} g</td><td>{m.fuel_ml_per_vehicle} ml</td></tr>
            ))}</tbody>
          </table>}
        </div>
        <div className="grid cols-2">
          <div className="panel"><h2>Incidents</h2>
            <table><tbody>
              {Object.entries(INCIDENT_TYPES).map(([k, n]) => <tr key={k}><td>{n}</td><td style={{ textAlign: "right" }}><b>{data.incidents_by_type[k] || 0}</b></td></tr>)}
            </tbody></table>
          </div>
          <div className="panel"><h2>Emergency priority</h2>
            <table><tbody>
              {Object.entries(EMERGENCY).map(([k, n]) => <tr key={k}><td>{n}</td><td style={{ textAlign: "right" }}><b>{data.emergencies_by_type[k] || 0}</b></td></tr>)}
              <tr><td>Average time to clear</td><td style={{ textAlign: "right" }}><b>{data.avg_clearance}s</b></td></tr>
            </tbody></table>
          </div>
        </div>
        <div className="panel no-print">
          <h2>Download records</h2>
          <table><tbody>
            {EXPORTS.map(([key, name, hint]) => (
              <tr key={key}><td><b>{name}</b><div className="small muted">{hint}</div></td>
                <td style={{ textAlign: "right" }}><a className="btn" style={{ textDecoration: "none" }} href={`/api/export/${key}.csv?${qs(range)}`}>Download CSV</a></td></tr>
            ))}
          </tbody></table>
        </div>
      </div>}
    </>
  );
}
