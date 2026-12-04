import { useEffect, useState } from "react";
import { api, clock, EMERGENCY, MODES, MOVES, ROADS } from "../api";
import IntersectionCanvas, { VehicleLegend } from "../components/IntersectionCanvas";
import { useAction, useSim } from "../sim";

const PRESETS = {
  "Balanced": { N: 400, E: 400, S: 400, W: 400 },
  "North-south rush": { N: 800, E: 200, S: 700, W: 150 },
  "One busy road": { N: 900, E: 100, S: 100, W: 100 },
  "Light traffic": { N: 150, E: 120, S: 150, W: 100 },
};

export function Slider({ label, value, min, max, step = 1, unit = "", onChange }) {
  return (
    <label className="field">
      <span>{label} <b>{value}{unit}</b></span>
      <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(+e.target.value)} />
    </label>
  );
}

function RoadPicker({ value, onChange }) {
  const cell = (r) => r
    ? <button type="button" className={value === r ? "on" : ""} aria-pressed={value === r} onClick={() => onChange(r)}>{ROADS[r]}</button>
    : <span />;
  return (
    <div className="compass" role="group" aria-label="Road">
      {cell()}{cell("N")}{cell()}
      {cell("W")}<span className="mid">from</span>{cell("E")}
      {cell()}{cell("S")}{cell()}
    </div>
  );
}

function ManualPanel({ frame, run }) {
  const [road, setRoad] = useState("N");
  const [moves, setMoves] = useState(["straight"]);
  const [duration, setDuration] = useState(20);
  const c = frame.mode === "manual" ? frame.controller : null;
  const toggle = (m) => setMoves((list) => (list.includes(m) ? list.filter((x) => x !== m) : [...list, m]));
  return (
    <div className="stack">
      <div className="row" style={{ alignItems: "flex-start", gap: 18 }}>
        <RoadPicker value={road} onChange={setRoad} />
        <div className="stack" style={{ gap: 8, flex: 1, minWidth: 150 }}>
          {Object.entries(MOVES).map(([m, name]) => (
            <label key={m} className="check">
              <input type="checkbox" checked={moves.includes(m)} onChange={() => toggle(m)} /> {name}
            </label>
          ))}
        </div>
      </div>
      <Slider label="Green time" value={duration} min={5} max={120} step={5} unit=" s" onChange={setDuration} />
      <div className="row">
        <button className="btn primary" disabled={!moves.length}
          onClick={() => run(() => api.post("/api/sim/manual", { approach: road, moves, duration }), `Opened ${ROADS[road]}`)}>
          Open this path
        </button>
        <button className="btn" onClick={() => run(() => api.post("/api/sim/manual/stop"), "All signals red")}>Set all red</button>
      </div>
      <div className="banner info">
        {c?.approach
          ? <>Open now: <b>{ROADS[c.approach]}</b> ({c.moves.map((m) => MOVES[m]).join(", ")}), {c.remaining}s left.</>
          : "Nothing is open. Every signal stays red until you open a path."}
      </div>
    </div>
  );
}

function FixedPanel({ frame, status, run, refresh }) {
  const [t, setT] = useState(null);
  useEffect(() => { if (status?.fixed && !t) setT(status.fixed); }, [status, t]);
  if (!t) return null;
  const c = frame.mode === "fixed" ? frame.controller : null;
  const cycle = Object.values(t).reduce((a, b) => a + b, 0) + 16;
  return (
    <div className="stack">
      <div className="grid cols-2" style={{ gap: 10 }}>
        {Object.keys(ROADS).map((r) => (
          <Slider key={r} label={`${ROADS[r]} green`} value={t[r]} min={0} max={120} step={5} unit=" s"
            onChange={(v) => setT({ ...t, [r]: v })} />
        ))}
      </div>
      <div className="row between">
        <span className="muted small">Full cycle: {cycle}s including yellow and all-red.</span>
        <button className="btn primary" onClick={() => run(() => api.post("/api/sim/fixed", { timings: t }).then(refresh), "Timings applied")}>
          Apply timings
        </button>
      </div>
      {c && <div className="banner info">Serving <b>{ROADS[c.approach]}</b>, {c.remaining}s of green left.</div>}
    </div>
  );
}

function AdaptivePanel({ frame, status, run, refresh, setStatus }) {
  const c = frame.mode === "adaptive" ? frame.controller : null;
  const a = status?.adaptive;
  if (!a) return null;
  return (
    <div className="stack">
      <div className="row">
        <span className={"pill " + (a.policy === "PPO" ? "go" : "wait")}>
          {a.policy === "PPO" ? "Trained PPO model loaded" : "Built-in heuristic in use"}
        </span>
        <button className="btn sm" onClick={() => run(() => api.post("/api/sim/adaptive/reload").then(setStatus), "Model reloaded")}>Reload model</button>
      </div>
      {a.message && <p className="small muted">{a.message}</p>}
      <Slider label="Longest green for one road" value={a.max_green} min={20} max={120} step={5} unit=" s"
        onChange={(v) => run(() => api.post("/api/sim/adaptive", { max_green: v }).then(setStatus))} />
      <div className="banner info">
        {c ? <>Decision {c.decisions}: {c.reason}.</> : "Switch to AI adaptive to let the agent choose which road goes next."}
      </div>
      <p className="small muted">
        Every 5 seconds the agent reads vehicle counts, queues and waiting times on all four roads, then
        extends the current green or switches. Empty roads are skipped.
      </p>
    </div>
  );
}

export default function Control() {
  const { frame, status, refresh, setStatus, connected } = useSim();
  const run = useAction();
  const [view, setView] = useState(80);
  const [tab, setTab] = useState(null);
  const [em, setEm] = useState({ type: "ambulance", approach: "W", move: "straight" });
  const [flows, setFlows] = useState(null);

  const running = !!frame?.running;
  useEffect(() => { if (running && frame.flows && !flows) setFlows(frame.flows); }, [running, frame, flows]);
  const shown = tab || frame?.mode || "fixed";
  const control = (action, msg) => run(() => api.post("/api/sim/control", { action }).then(setStatus), msg);
  const setMode = (mode) => { setTab(mode); run(() => api.post("/api/sim/mode", { mode }).then(setStatus), `${MODES[mode].name} mode is now in control`); };
  const sendFlows = (next) => { setFlows(next); run(() => api.post("/api/sim/flows", { flows: next })); };
  const active = frame?.emergency?.active;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Traffic control</h1>
          <p>Pick who controls the signals. The picture shows the SUMO simulation as it runs.</p>
        </div>
        <div className="row no-print">
          {running && <span className="pill info">Sim time {clock(frame.t)}</span>}
          {running
            ? <button className="btn" onClick={() => control(frame.paused ? "resume" : "pause")}>{frame.paused ? "Resume" : "Pause"}</button>
            : <button className="btn primary" disabled={!connected} onClick={() => control("start", "Simulation started")}>Start simulation</button>}
          <button className="btn" disabled={!running} onClick={() => control("reset", "Simulation reset")}>Reset</button>
          <div className="seg" role="group" aria-label="Speed">
            {[1, 2, 5, 10].map((s) => (
              <button key={s} className={frame?.speed === s ? "on" : ""} disabled={!running}
                onClick={() => run(() => api.post("/api/sim/speed", { speed: s }))}>{s}×</button>
            ))}
          </div>
        </div>
      </div>

      {!running && frame?.error && <div className="banner stop" style={{ marginBottom: 16 }}>{frame.error}</div>}
      {active && (
        <div className="banner stop emergency-live" style={{ marginBottom: 16 }} role="alert">
          <b>{EMERGENCY[active.type]}</b> approaching from {ROADS[active.approach]}, going {MOVES[active.move].toLowerCase()},
          {" "}{Math.round(active.distance)} m away. Other roads are held on red until it passes.
        </div>
      )}

      <div className="grid control-layout">
        <div className="panel">
          <div className="row between" style={{ marginBottom: 10 }}>
            <div className="row">
              {running && Object.keys(ROADS).map((r) => (
                <span key={r} className="pill">
                  {ROADS[r]} {["left", "straight", "right"].map((m) => <i key={m} className={"dot " + frame.lights[r][m]} title={MOVES[m]} />)}
                </span>
              ))}
            </div>
            <div className="seg">
              <button className={view === 80 ? "on" : ""} onClick={() => setView(80)}>Junction</button>
              <button className={view === 200 ? "on" : ""} onClick={() => setView(200)}>Whole road</button>
            </div>
          </div>
          <IntersectionCanvas view={view} />
          <VehicleLegend />
        </div>

        <div className="stack">
          <div className="panel">
            <h2>Who controls the signals</h2>
            <div className="modes" role="group" aria-label="Control mode">
              {Object.entries(MODES).map(([m, info]) => (
                <button key={m} className={"mode" + (frame?.mode === m ? " on" : "")} disabled={!running}
                  aria-pressed={frame?.mode === m} onClick={() => setMode(m)}>
                  <b>{info.name}</b><span>{info.hint}</span>
                </button>
              ))}
            </div>
            {running && <div style={{ marginTop: 16 }}>
              {shown === "manual" && <ManualPanel frame={frame} run={run} />}
              {shown === "fixed" && <FixedPanel frame={frame} status={status} run={run} refresh={refresh} />}
              {shown === "adaptive" && <AdaptivePanel frame={frame} status={status} run={run} refresh={refresh} setStatus={setStatus} />}
            </div>}
          </div>

          <div className="panel">
            <h2>Send an emergency vehicle</h2>
            <div className="row" style={{ alignItems: "flex-end" }}>
              <label className="field">Vehicle
                <select value={em.type} onChange={(e) => setEm({ ...em, type: e.target.value })}>
                  {Object.entries(EMERGENCY).map(([k, n]) => <option key={k} value={k}>{n}</option>)}
                </select>
              </label>
              <label className="field">From
                <select value={em.approach} onChange={(e) => setEm({ ...em, approach: e.target.value })}>
                  {Object.entries(ROADS).map(([k, n]) => <option key={k} value={k}>{n}</option>)}
                </select>
              </label>
              <label className="field">Going
                <select value={em.move} onChange={(e) => setEm({ ...em, move: e.target.value })}>
                  {Object.entries(MOVES).map(([k, n]) => <option key={k} value={k}>{n}</option>)}
                </select>
              </label>
              <button className="btn danger" disabled={!running}
                onClick={() => run(() => api.post("/api/sim/emergency/dispatch", em), `${EMERGENCY[em.type]} dispatched from ${ROADS[em.approach]}`)}>
                Dispatch
              </button>
            </div>
            <p className="small muted" style={{ marginTop: 8 }}>
              Priority works in every mode. {frame?.emergency?.handled || 0} handled this session.
            </p>
          </div>

          {flows && <div className="panel">
            <h2>Traffic volume</h2>
            <div className="row" style={{ marginBottom: 10 }}>
              {Object.entries(PRESETS).map(([name, p]) => (
                <button key={name} className="btn sm" onClick={() => sendFlows(p)}>{name}</button>
              ))}
            </div>
            <div className="grid cols-2" style={{ gap: 10 }}>
              {Object.keys(ROADS).map((r) => (
                <Slider key={r} label={`From ${ROADS[r]}`} value={flows[r]} min={0} max={1200} step={50} unit=" / h"
                  onChange={(v) => sendFlows({ ...flows, [r]: v })} />
              ))}
            </div>
          </div>}
        </div>
      </div>
    </>
  );
}
