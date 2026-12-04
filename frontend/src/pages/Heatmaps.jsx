import { useMemo } from "react";
import { api, clock, ROADS } from "../api";
import IntersectionCanvas from "../components/IntersectionCanvas";
import { useAction, useSim } from "../sim";
import { usePolling } from "./Monitoring";

function TimeGrid({ series, field, color }) {
  // Squash the history into 30 time buckets per road.
  const { rows, peak, labels } = useMemo(() => {
    const n = Math.min(30, series.length), size = Math.ceil(series.length / Math.max(n, 1));
    const rows = {}, labels = [];
    let peak = 1;
    Object.keys(ROADS).forEach((r) => (rows[r] = []));
    for (let b = 0; b < n; b++) {
      const chunk = series.slice(b * size, (b + 1) * size);
      if (!chunk.length) continue;
      labels.push(clock(chunk[0].sim_time));
      Object.keys(ROADS).forEach((r) => {
        const v = chunk.reduce((s, x) => s + x[`${field}_${r}`], 0) / chunk.length;
        rows[r].push(v);
        peak = Math.max(peak, v);
      });
    }
    return { rows, peak, labels };
  }, [series, field]);
  if (!labels.length) return <div className="empty">Collecting data. The first cells appear after a few seconds.</div>;
  return (
    <>
      <div className="timegrid" style={{ gridTemplateColumns: `56px repeat(${labels.length}, 1fr)` }}>
        {Object.keys(ROADS).map((r) => [
          <span key={r}>{ROADS[r]}</span>,
          ...rows[r].map((v, i) => (
            <div key={r + i} className="cell" title={`${ROADS[r]} at ${labels[i]}: ${v.toFixed(1)}`}
              style={{ background: color, opacity: 0.08 + 0.92 * (v / peak) }} />
          )),
        ])}
      </div>
      <div className="row between small muted" style={{ marginTop: 6, paddingLeft: 56 }}>
        <span>{labels[0]}</span><span>darker = more (peak {peak.toFixed(1)})</span><span>{labels[labels.length - 1]}</span>
      </div>
    </>
  );
}

export default function Heatmaps() {
  const { frame } = useSim();
  const run = useAction();
  const running = !!frame?.running;
  const density = usePolling("/api/sim/heatmap?kind=density", 3000, running);
  const congestion = usePolling("/api/sim/heatmap?kind=congestion", 3000, running);
  const series = usePolling("/api/analytics/timeseries?limit=360", 6000) || [];

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Heatmaps</h1>
          <p>Where vehicles spend their time. Density counts every vehicle; congestion counts only the ones standing still.</p>
        </div>
        <button className="btn no-print" disabled={!running} onClick={() => run(() => api.post("/api/sim/heatmap/reset"), "Heatmaps cleared")}>
          Clear and start again
        </button>
      </div>
      {!running && <div className="banner wait" style={{ marginBottom: 16 }}>The simulation is stopped. Start it from Traffic control.</div>}
      <div className="grid cols-2">
        <div className="panel">
          <h2>Traffic density</h2>
          <p className="sub">All vehicles. Hottest spot: {density?.peak_vehicle_seconds ?? 0} vehicle-seconds.</p>
          <IntersectionCanvas view={120} heat={density} showTags={false} />
        </div>
        <div className="panel">
          <h2>Congestion</h2>
          <p className="sub">Stopped vehicles only. Hottest spot: {congestion?.peak_vehicle_seconds ?? 0} vehicle-seconds.</p>
          <IntersectionCanvas view={120} heat={congestion} showTags={false} />
        </div>
        <div className="panel"><h2>Density over time, by road</h2><p className="sub">Average vehicles on each road.</p>
          <TimeGrid series={series} field="count" color="#0a4a8f" /></div>
        <div className="panel"><h2>Congestion over time, by road</h2><p className="sub">Average queue on each road.</p>
          <TimeGrid series={series} field="queue" color="#d43a2f" /></div>
      </div>
    </>
  );
}
