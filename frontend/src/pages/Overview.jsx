import { Link } from "react-router-dom";
import { clock, EMERGENCY, INCIDENT_TYPES, MODES, ROADS, when } from "../api";
import IntersectionCanvas from "../components/IntersectionCanvas";
import RecordsTable from "../components/RecordsTable";
import { useSim } from "../sim";
import { ModeComparison } from "./Analytics";
import { usePolling } from "./Monitoring";

export default function Overview() {
  const { frame, connected } = useSim();
  const data = usePolling("/api/analytics/summary", 6000);
  const running = !!frame?.running;
  const t = frame?.totals;
  const incidents = Object.values(data?.incidents_by_type || {}).reduce((a, b) => a + b, 0);
  const active = frame?.emergency?.active;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Overview</h1>
          <p>{!connected ? "Connecting to the server…" : running
            ? `The junction is under ${MODES[frame.mode].name.toLowerCase()} control. Simulated time ${clock(frame.t)}.`
            : "The simulation is stopped."}</p>
        </div>
        <Link className="btn primary" style={{ textDecoration: "none" }} to="/control">Open traffic control</Link>
      </div>
      {active && <div className="banner stop emergency-live" style={{ marginBottom: 16 }} role="alert">
        <b>{EMERGENCY[active.type]}</b> has priority from {ROADS[active.approach]}.
      </div>}

      <div className="grid control-layout">
        <div className="panel">
          <h2>Junction right now</h2>
          <IntersectionCanvas view={80} />
        </div>
        <div className="stack">
          <div className="grid cols-2">
            <div className="stat"><div className="v">{t?.vehicles ?? 0}</div><div className="l">vehicles on the roads</div></div>
            <div className="stat stop"><div className="v">{t?.queue ?? 0}</div><div className="l">waiting at red</div></div>
            <div className="stat wait"><div className="v">{t?.avg_wait ?? 0}s</div><div className="l">average wait</div></div>
            <div className="stat go"><div className="v">{t?.served ?? 0}</div><div className="l">vehicles served this run</div></div>
            <div className="stat"><div className="v">{t?.co2_kg ?? 0} kg</div><div className="l">CO₂ this run ({t?.fuel_l ?? 0} L fuel)</div></div>
            <div className="stat stop"><div className="v">{data?.emergencies ?? 0}</div><div className="l">emergency vehicles prioritised</div></div>
          </div>
          <div className="panel">
            <h2>Video analysis</h2>
            <div className="grid cols-2">
              <div className="stat"><div className="v">{data?.videos_done ?? 0}</div><div className="l">videos analysed</div></div>
              <div className="stat wait"><div className="v">{incidents}</div><div className="l">incidents flagged</div></div>
              <div className="stat wait"><div className="v">{data?.incidents_by_type?.no_helmet ?? 0}</div><div className="l">helmet violations</div></div>
              <div className="stat"><div className="v">{data?.plates_read ?? 0}</div><div className="l">number plates read</div></div>
            </div>
            <div className="row" style={{ marginTop: 12 }}>
              <Link className="btn" style={{ textDecoration: "none" }} to="/videos">Upload a video</Link>
              <Link className="btn" style={{ textDecoration: "none" }} to="/incidents">Review incidents</Link>
            </div>
          </div>
        </div>
      </div>

      <div className="panel" style={{ marginTop: 16 }}>
        <h2>Control modes compared</h2>
        <ModeComparison modes={data?.modes} />
      </div>
      <div className="panel" style={{ marginTop: 16 }}>
        <h2>Latest incidents</h2>
        <RecordsTable dataset="incidents" pageSize={5} dates={false} searchHint="Search plate or type" reloadKey={incidents}
          columns={[
            { label: "Evidence", render: (r) => <img className="thumb" src={r.image} alt="" loading="lazy" /> },
            { label: "Type", render: (r) => INCIDENT_TYPES[r.type] || r.type },
            { label: "Video", render: (r) => r.video },
            { label: "Time in video", render: (r) => clock(r.timestamp) },
            { label: "Number plate", render: (r) => (r.plate_text ? <span className="plate">{r.plate_text}</span> : "") },
            { label: "Recorded", render: (r) => when(r.created_at) },
          ]} />
      </div>
    </>
  );
}
