import { useEffect, useState } from "react";
import { api, EMERGENCY, MODES, MOVES, ROADS, when } from "../api";
import RecordsTable from "../components/RecordsTable";
import { useAction, useSim } from "../sim";
import { Slider } from "./Control";

export default function Emergency() {
  const { status, setStatus, frame } = useSim();
  const run = useAction();
  const [cfg, setCfg] = useState(null);
  useEffect(() => { if (status?.emergency && !cfg) setCfg(status.emergency); }, [status, cfg]);
  const save = (next) => { setCfg(next); run(() => api.post("/api/sim/emergency/settings", next).then(setStatus)); };
  const handled = frame?.emergency?.handled || 0;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Emergency priority</h1>
          <p>When a priority vehicle comes within range, conflicting roads go red, its road goes green,
            and normal control resumes once it has crossed. Ambulances come first when two arrive together.</p>
        </div>
      </div>
      <div className="grid control-layout">
        <div className="panel">
          <h2>Priority log</h2>
          <RecordsTable dataset="emergencies" types={EMERGENCY} searchHint="Search vehicle or road" reloadKey={handled}
            columns={[
              { label: "When", render: (r) => when(r.created_at) },
              { label: "Vehicle", render: (r) => EMERGENCY[r.vehicle_type] || r.vehicle_type },
              { label: "Priority", render: (r) => <span className={"pill " + (r.priority === 1 ? "stop" : "wait")}>Level {r.priority}</span> },
              { label: "Route", render: (r) => `${ROADS[r.approach]}, ${MOVES[r.movement]?.toLowerCase()}` },
              { label: "Mode", render: (r) => MODES[r.mode]?.name },
              { label: "Time to clear", render: (r) => `${r.clearance_seconds}s` },
            ]} />
        </div>
        {cfg && <div className="panel">
          <h2>Settings</h2>
          <div className="stack">
            <label className="check">
              <input type="checkbox" checked={cfg.enabled} onChange={(e) => save({ ...cfg, enabled: e.target.checked })} />
              Give priority to emergency vehicles
            </label>
            <div>
              <h3 style={{ marginBottom: 6 }}>Vehicles that get priority</h3>
              <div className="stack" style={{ gap: 6 }}>
                {Object.entries(status.emergency_types).map(([k, info]) => (
                  <label key={k} className="check">
                    <input type="checkbox" checked={cfg.types[k]} disabled={!cfg.enabled}
                      onChange={(e) => save({ ...cfg, types: { ...cfg.types, [k]: e.target.checked } })} />
                    {info.label} <span className="muted small">priority level {info.priority}</span>
                  </label>
                ))}
              </div>
            </div>
            <Slider label="Detect vehicles within" value={cfg.detection_distance} min={40} max={190} step={10} unit=" m"
              onChange={(v) => save({ ...cfg, detection_distance: v })} />
            <Slider label="Random emergency vehicles" value={cfg.random_per_hour} min={0} max={60} step={2} unit=" / h"
              onChange={(v) => save({ ...cfg, random_per_hour: v })} />
            <p className="small muted">Set random vehicles above zero to test priority without dispatching by hand.
              You can also dispatch a specific vehicle from the Traffic control page.</p>
          </div>
        </div>}
      </div>
    </>
  );
}
