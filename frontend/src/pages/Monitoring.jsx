import { useEffect, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, clock, MODES, MOVES, ROAD_COLORS, ROADS, when } from "../api";
import RecordsTable from "../components/RecordsTable";
import { useSim } from "../sim";

export function usePolling(url, ms, enabled = true) {
  const [data, setData] = useState(null);
  useEffect(() => {
    if (!enabled) return;
    let stop = false;
    const load = () => api.get(url).then((d) => !stop && setData(d)).catch(() => {});
    load();
    const t = setInterval(load, ms);
    return () => { stop = true; clearInterval(t); };
  }, [url, ms, enabled]);
  return data;
}

export function TimeChart({ data, lines, unit = "" }) {
  return (
    <ResponsiveContainer width="100%" height={230}>
      <LineChart data={data} margin={{ top: 5, right: 12, bottom: 0, left: -14 }}>
        <CartesianGrid stroke="#e3e9ef" vertical={false} />
        <XAxis dataKey="sim_time" tickFormatter={clock} tick={{ fontSize: 12 }} minTickGap={40} />
        <YAxis tick={{ fontSize: 12 }} allowDecimals={false} />
        <Tooltip labelFormatter={(v) => `Sim time ${clock(v)}`} formatter={(v, n) => [`${v}${unit}`, n]} />
        <Legend iconType="plainline" />
        {lines.map(([key, name, color]) => (
          <Line key={key} dataKey={key} name={name} stroke={color} dot={false} strokeWidth={2} isAnimationActive={false} />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}

export default function Monitoring() {
  const { frame } = useSim();
  const series = usePolling("/api/analytics/timeseries?limit=180", 5000);
  const running = !!frame?.running;
  const roadLines = (prefix) => Object.keys(ROADS).map((r) => [`${prefix}_${r}`, ROADS[r], ROAD_COLORS[r]]);

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Counts and queues</h1>
          <p>Live numbers for each road, and how they changed over the last 30 minutes of simulated time.</p>
        </div>
        {running && <span className="pill info">{MODES[frame.mode].name} mode, sim time {clock(frame.t)}</span>}
      </div>
      {!running && <div className="banner wait" style={{ marginBottom: 16 }}>The simulation is stopped. Start it from Traffic control.</div>}

      {running && <div className="grid cols-4" style={{ marginBottom: 16 }}>
        {Object.keys(ROADS).map((r) => {
          const a = frame.approaches[r], lights = frame.lights[r];
          const open = Object.values(lights).includes("G");
          return (
            <div key={r} className="panel" style={{ borderTop: `4px solid ${ROAD_COLORS[r]}` }}>
              <div className="row between">
                <h2>{ROADS[r]}</h2>
                <span className={"pill " + (open ? "go" : "stop")}>{open ? "Green" : "Red"}</span>
              </div>
              <dl className="kv" style={{ gridTemplateColumns: "1fr auto", marginTop: 10, marginBottom: 8 }}>
                <dt>Vehicles on road</dt><dd><b>{a.count}</b></dd>
                <dt>Queue length</dt><dd><b>{a.queue}</b></dd>
                <dt>Longest wait</dt><dd><b>{Math.round(a.wait)}s</b></dd>
                <dt>Arrivals set to</dt><dd>{frame.flows[r]} / h</dd>
              </dl>
              <div className="row small muted">
                {Object.keys(MOVES).map((m) => <span key={m}><i className={"dot " + lights[m]} /> {MOVES[m]}</span>)}
              </div>
            </div>
          );
        })}
      </div>}

      <div className="grid cols-2">
        <div className="panel"><h2>Queue length by road</h2><TimeChart data={series || []} lines={roadLines("queue")} /></div>
        <div className="panel"><h2>Vehicles on each road</h2><TimeChart data={series || []} lines={roadLines("count")} /></div>
        <div className="panel"><h2>Average waiting time</h2>
          <TimeChart data={series || []} unit="s" lines={[["avg_wait", "Average wait (s)", "#0a4a8f"]]} /></div>
        <div className="panel"><h2>Vehicles through the junction</h2>
          <TimeChart data={series || []} lines={[["throughput", "Served per 10 s", "#1f9d5c"], ["total_queue", "Total queued", "#d43a2f"]]} /></div>
      </div>

      <div className="panel" style={{ marginTop: 16 }}>
        <h2>Control log</h2>
        <RecordsTable dataset="events" searchHint="Search the log" pageSize={10} reloadKey={frame?.mode}
          columns={[
            { label: "When", render: (r) => when(r.created_at) },
            { label: "Type", render: (r) => <span className="pill">{r.kind}</span> },
            { label: "What happened", render: (r) => r.detail },
          ]} />
      </div>
    </>
  );
}
