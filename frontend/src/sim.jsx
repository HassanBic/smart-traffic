import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api } from "./api";

// ------------------------------------------------------------------ toasts
const ToastCtx = createContext(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }) {
  const [items, setItems] = useState([]);
  const notify = useCallback((text, err = false) => {
    const id = Math.random();
    setItems((list) => [...list.slice(-3), { id, text, err }]);
    setTimeout(() => setItems((list) => list.filter((t) => t.id !== id)), err ? 6000 : 3000);
  }, []);
  return (
    <ToastCtx.Provider value={notify}>
      {children}
      <div className="toasts" role="status">
        {items.map((t) => <div key={t.id} className={"toast" + (t.err ? " err" : "")}>{t.text}</div>)}
      </div>
    </ToastCtx.Provider>
  );
}

/** Runs an API call, shows a confirmation or the error message. */
export function useAction() {
  const notify = useToast();
  return useCallback(async (fn, done) => {
    try {
      const out = await fn();
      if (done) notify(done);
      return out;
    } catch (e) {
      notify(e.message, true);
      return null;
    }
  }, [notify]);
}

// ------------------------------------------------------- live simulation
const SimCtx = createContext(null);
export const useSim = () => useContext(SimCtx);

export function SimProvider({ children }) {
  const frames = useRef({ prev: null, cur: null, tPrev: 0, tCur: 0 });   // read by the canvas every animation frame
  const [frame, setFrame] = useState(null);                               // throttled copy for panels
  const [geometry, setGeometry] = useState(null);
  const [status, setStatus] = useState(null);
  const [connected, setConnected] = useState(false);

  const refresh = useCallback(async () => {
    try { setStatus(await api.get("/api/sim/status")); } catch { /* shown via connection state */ }
  }, []);

  useEffect(() => {
    let ws, timer, closed = false, lastPaint = 0;
    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/ws/sim`);
      ws.onopen = () => { setConnected(true); refresh(); };
      ws.onmessage = (ev) => {
        const data = JSON.parse(ev.data);
        const now = performance.now();
        const f = frames.current;
        if (data.running) frames.current = { prev: f.cur, cur: data, tPrev: f.tCur, tCur: now };
        if (now - lastPaint > 240 || !data.running) { lastPaint = now; setFrame(data); }
      };
      ws.onclose = () => { setConnected(false); if (!closed) timer = setTimeout(connect, 2000); };
    };
    connect();
    return () => { closed = true; clearTimeout(timer); ws && ws.close(); };
  }, [refresh]);

  const running = !!frame?.running;
  useEffect(() => {
    if (!running || geometry) return;
    let stop = false;
    const load = () => api.get("/api/sim/network").then((g) => !stop && setGeometry(g)).catch(() => !stop && setTimeout(load, 1500));
    load();
    return () => { stop = true; };
  }, [running, geometry]);

  return (
    <SimCtx.Provider value={{ frames, frame, geometry, status, connected, refresh, setStatus }}>
      {children}
    </SimCtx.Provider>
  );
}
