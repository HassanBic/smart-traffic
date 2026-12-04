import { useEffect, useRef } from "react";
import { ROADS } from "../api";
import { useSim } from "../sim";

const LIGHT = { G: "#25c26e", y: "#f2b20a", r: "#e2463a" };
const VEHICLE = {
  car: { len: 4.5, w: 1.8, color: "#f1f4f7" },
  motorcycle: { len: 2.2, w: 0.9, color: "#ffd23f" },
  truck: { len: 8, w: 2.3, color: "#b98b5e" },
  bus: { len: 12, w: 2.5, color: "#49a0f0" },
  ambulance: { len: 6, w: 2.1, color: "#ffffff", flash: "#e2463a" },
  security: { len: 5.5, w: 2, color: "#20242b", flash: "#f2b20a" },
  police: { len: 4.8, w: 1.9, color: "#17408b", flash: "#49a0f0" },
  fire: { len: 8, w: 2.4, color: "#d5281b", flash: "#ffd23f" },
};

function heatColor(v) {            // 0..1 -> yellow to red, more opaque when hotter
  const hue = 55 - 55 * v;
  return `hsla(${hue}, 95%, 50%, ${0.4 + 0.55 * v})`;
}

/**
 * Draws the junction from SUMO's own lane shapes, so what you see is exactly
 * what the simulator is doing. Vehicles glide between simulation steps.
 *   view  - metres from the centre to the edge of the picture
 *   heat  - optional heatmap {cells, cell, size}; hides vehicles when given
 */
export default function IntersectionCanvas({ view = 80, heat = null, showTags = true }) {
  const { frames, frame, geometry } = useSim();
  const ref = useRef(null);
  const props = useRef({});
  props.current = { view, heat, geometry };

  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas.getContext("2d");
    let raf;
    const draw = () => {
      raf = requestAnimationFrame(draw);
      const { view, heat, geometry } = props.current;
      const size = canvas.clientWidth;
      if (!size) return;
      const dpr = window.devicePixelRatio || 1;
      if (canvas.width !== Math.round(size * dpr)) canvas.width = canvas.height = Math.round(size * dpr);
      const k = (size * dpr) / (2 * view);
      const X = (x) => (x + view) * k, Y = (y) => (view - y) * k;
      ctx.fillStyle = "#cfd8cf";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      if (!geometry) return;

      const path = (shape) => {
        ctx.beginPath();
        shape.forEach(([x, y], i) => (i ? ctx.lineTo(X(x), Y(y)) : ctx.moveTo(X(x), Y(y))));
      };
      // road surface, then individual lanes so the gaps read as lane markings
      for (const pass of [0, 1]) {
        for (const lane of geometry.lanes) {
          path(lane.shape);
          ctx.lineCap = lane.internal ? "round" : "butt";
          ctx.lineWidth = lane.width * k * (pass ? (lane.internal ? 1.3 : 0.93) : 1.25);
          ctx.strokeStyle = pass ? "#454c56" : lane.internal ? "#454c56" : "#e9edf0";
          if (pass || !lane.internal) ctx.stroke();
        }
      }
      const { prev, cur, tPrev, tCur } = frames.current;
      const lights = cur?.lights;

      if (heat) {
        const c = heat.cell * k;
        for (const [i, j, v] of heat.cells) {
          ctx.fillStyle = heatColor(v);
          ctx.fillRect(X(i * heat.cell - heat.size), Y((j + 1) * heat.cell - heat.size), c + 0.5, c + 0.5);
        }
      }
      // stop-line signals: one coloured bar per lane (= per movement)
      if (lights && !heat) {
        for (const lane of geometry.lanes) {
          if (!lane.approach) continue;
          const [x, y] = lane.shape[lane.shape.length - 1];
          const [px, py] = lane.shape[lane.shape.length - 2];
          const d = Math.hypot(x - px, y - py) || 1;
          const ux = (x - px) / d, uy = (y - py) / d, half = lane.width * 0.42;
          ctx.beginPath();
          ctx.moveTo(X(x + ux * 0.6 - uy * half), Y(y + uy * 0.6 + ux * half));
          ctx.lineTo(X(x + ux * 0.6 + uy * half), Y(y + uy * 0.6 - ux * half));
          ctx.lineCap = "butt";
          ctx.lineWidth = Math.max(1.1 * k, 3 * dpr);
          ctx.strokeStyle = LIGHT[lights[lane.approach][lane.move]] || "#888";
          ctx.stroke();
        }
      }
      if (heat || !cur) return;

      // vehicles, interpolated between the last two frames
      const span = tCur - tPrev;
      const a = prev && span > 0 ? Math.min((performance.now() - tCur) / span, 1) : 1;
      const before = new Map();
      if (prev) for (const v of prev.vehicles) before.set(v[0], v);
      const blink = Math.floor(performance.now() / 250) % 2;
      for (const v of cur.vehicles) {
        const p = before.get(v[0]);
        let x = v[1], y = v[2], ang = v[3];
        if (p) {
          x = p[1] + (v[1] - p[1]) * a;
          y = p[2] + (v[2] - p[2]) * a;
          const turn = ((v[3] - p[3] + 540) % 360) - 180;
          ang = p[3] + turn * a;
        }
        const s = VEHICLE[v[4]] || VEHICLE.car;
        ctx.save();
        ctx.translate(X(x), Y(y));
        ctx.rotate((ang * Math.PI) / 180);
        if (s.flash) {
          ctx.beginPath();
          ctx.arc(0, (s.len / 2) * k, (s.len * 0.9) * k, 0, Math.PI * 2);
          ctx.fillStyle = blink ? "rgba(226,70,58,.35)" : "rgba(73,160,240,.35)";
          ctx.fill();
        }
        ctx.fillStyle = s.color;
        ctx.strokeStyle = "#11161d";
        ctx.lineWidth = Math.max(0.6 * dpr, 0.12 * k);
        const w = Math.max(s.w * k, 2.5 * dpr), len = Math.max(s.len * k, 4 * dpr);
        ctx.beginPath();
        ctx.roundRect(-w / 2, 0, w, len, Math.min(w / 3, 0.5 * k));
        ctx.fill();
        ctx.stroke();
        if (s.flash) {
          ctx.fillStyle = blink ? s.flash : "#ffffff";
          ctx.fillRect(-w / 2, len * 0.3, w, len * 0.16);
        } else {
          ctx.fillStyle = "rgba(17,22,29,.45)";            // windscreen shows which way it faces
          ctx.fillRect(-w / 2 + w * 0.15, len * 0.12, w * 0.7, len * 0.14);
        }
        ctx.restore();
      }
    };
    draw();
    return () => cancelAnimationFrame(raf);
  }, [frames]);

  return (
    <div className="canvas-wrap">
      <canvas ref={ref} aria-label="Live view of the four-way intersection" />
      {showTags && frame?.approaches && Object.keys(ROADS).map((r) => (
        <div key={r} className={"road-tag " + r}>
          <b>{ROADS[r]}</b><br />
          {frame.approaches[r].count} vehicles, {frame.approaches[r].queue} queued
        </div>
      ))}
      {!geometry && <div className="empty" style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center" }}>
        {frame?.error || "Waiting for the simulation…"}
      </div>}
    </div>
  );
}

export function VehicleLegend() {
  const names = { car: "Car", motorcycle: "Motorcycle", truck: "Truck", bus: "Bus", ambulance: "Ambulance", security: "Security", police: "Police", fire: "Fire" };
  return (
    <div className="legend">
      {Object.entries(names).map(([k, n]) => (
        <span key={k}><i style={{ background: VEHICLE[k].color, border: "1px solid #11161d" }} />{n}</span>
      ))}
    </div>
  );
}
