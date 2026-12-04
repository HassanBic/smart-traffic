import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, clock, INCIDENT_TYPES, when } from "../api";
import { useAction } from "../sim";
import { usePolling } from "./Monitoring";
import { Modal } from "./Records";

const STATUS = { queued: ["Waiting", ""], processing: ["Analysing", "info"], done: ["Done", "go"], failed: ["Failed", "stop"] };

export default function Videos() {
  const run = useAction();
  const caps = usePolling("/api/videos/capabilities", 60000);
  const [videos, setVideos] = useState(null);
  const [location, setLocation] = useState("");
  const [over, setOver] = useState(false);
  const [uploading, setUploading] = useState(0);
  const [open, setOpen] = useState(null);
  const input = useRef(null);

  const load = () => api.get("/api/videos").then(setVideos).catch(() => {});
  const busy = videos?.some((v) => v.status === "queued" || v.status === "processing");
  useEffect(() => { load(); }, []);
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(load, 1500);
    return () => clearInterval(t);
  }, [busy]);

  const upload = async (files) => {
    for (const file of files) {
      const body = new FormData();
      body.append("file", file);
      body.append("location", location);
      setUploading((n) => n + 1);
      await run(() => api.post("/api/videos", body), `${file.name} uploaded. Analysis started.`);
      setUploading((n) => n - 1);
      load();
    }
  };

  return (
    <>
      <div className="page-head"><div>
        <h1>Upload and analyse video</h1>
        <p>Upload recorded road footage. Each video is checked for helmet violations, crowds, blockages, accidents,
          fights, obstructions and number plates. This module works on its own and never changes the simulation signals.</p>
      </div></div>

      <div className="grid control-layout">
        <div className="panel">
          <h2>Add a video</h2>
          <label className="field" style={{ marginBottom: 10 }}>Camera location (optional)
            <input type="text" value={location} onChange={(e) => setLocation(e.target.value)} placeholder="For example: Mall Road, camera 2" />
          </label>
          <label className={"drop" + (over ? " over" : "")}
            onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); upload([...e.dataTransfer.files]); }}>
            <input ref={input} type="file" accept="video/*,.mkv,.avi" multiple onChange={(e) => { upload([...e.target.files]); e.target.value = ""; }} />
            <b>{uploading ? "Uploading…" : "Drop video files here, or click to choose"}</b>
            <div className="small muted">MP4, AVI, MOV, MKV or WebM</div>
          </label>
        </div>
        <div className="panel">
          <h2>What the AI is using</h2>
          {!caps ? <p className="muted">Checking…</p> : !caps.ready ? <div className="banner stop">{caps.message}</div> : (
            <dl className="kv">
              <dt>Vehicle detection</dt><dd>YOLO11 ({caps.detector})</dd>
              <dt>Tracking</dt><dd>{caps.tracker}</dd>
              <dt>Helmet detection</dt><dd>{caps.helmet}</dd>
              <dt>Plate detection</dt><dd>{caps.plate}</dd>
              <dt>Plate reading</dt><dd>{caps.ocr}</dd>
              <dt>Priority vehicles</dt><dd>{caps.priority}</dd>
              <dt>Processor</dt><dd>{caps.gpu ? "GPU" : "CPU (slower; a GPU is used automatically if present)"}</dd>
            </dl>
          )}
          {caps?.ready && (caps.helmet.startsWith("zero") || caps.plate.startsWith("zero")) && (
            <p className="small muted" style={{ marginTop: 10 }}>
              For best accuracy, add your own trained models as <code>backend/models/helmet.pt</code> and <code>plate.pt</code>. See the README.
            </p>
          )}
        </div>
      </div>

      <div className="panel" style={{ marginTop: 16 }}>
        <h2>Videos</h2>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Video</th><th>Location</th><th>Length</th><th>Status</th><th>Vehicles</th><th>Incidents</th><th>Plates read</th><th>Uploaded</th><th /></tr></thead>
            <tbody>
              {videos?.map((v) => {
                const s = v.summary || {}, [label, tone] = STATUS[v.status] || [v.status, ""];
                const n = (o) => Object.values(o || {}).reduce((a, b) => a + b, 0);
                return (
                  <tr key={v.id}>
                    <td><b>{v.name}</b></td>
                    <td>{v.location}</td>
                    <td>{v.duration ? clock(v.duration) : ""}</td>
                    <td>
                      <span className={"pill " + tone}>{label}</span>
                      {v.status === "processing" && <div className="progress" style={{ marginTop: 6 }}><i style={{ width: `${v.progress * 100}%` }} /></div>}
                      {v.status === "failed" && <div className="small" style={{ color: "var(--stop)", maxWidth: 260 }}>{v.error}</div>}
                    </td>
                    <td>{v.status === "done" ? n(s.vehicles) : ""}</td>
                    <td>{v.status === "done" ? n(s.incidents) : ""}</td>
                    <td>{v.status === "done" ? s.plates_read : ""}</td>
                    <td>{when(v.created_at)}</td>
                    <td>
                      <div className="row" style={{ flexWrap: "nowrap" }}>
                        <button className="btn sm" disabled={v.status !== "done"} onClick={() => setOpen(v)}>Results</button>
                        <button className="btn sm" disabled={v.status === "queued" || v.status === "processing"}
                          onClick={() => run(() => api.post(`/api/videos/${v.id}/reanalyze`), "Analysis restarted").then(load)}>Analyse again</button>
                        <button className="btn sm" disabled={v.status === "processing"}
                          onClick={() => window.confirm(`Delete ${v.name} and all its records?`) && run(() => api.del(`/api/videos/${v.id}`), "Video deleted").then(load)}>Delete</button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {videos && !videos.length && <div className="empty">No videos yet. Upload one above to start.</div>}
        </div>
      </div>

      {open && (
        <Modal title={open.name} onClose={() => setOpen(null)}>
          <video src={open.url} controls />
          <dl className="kv" style={{ marginTop: 14 }}>
            <dt>Vehicles tracked</dt>
            <dd>{Object.entries(open.summary.vehicles || {}).map(([k, v]) => `${v} ${k}`).join(", ") || "None"}</dd>
            <dt>Incidents</dt>
            <dd>{Object.entries(open.summary.incidents || {}).map(([k, v]) => `${v} ${INCIDENT_TYPES[k] || k}`).join(", ") || "None found"}</dd>
            <dt>Plates read</dt><dd>{open.summary.plates_read}</dd>
            <dt>Most people in view</dt><dd>{open.summary.peak_people}</dd>
            <dt>Frames analysed</dt><dd>{open.summary.frames_analysed} in {open.summary.processing_seconds}s</dd>
            <dt>Helmet check</dt><dd>{open.summary.helmet_method}</dd>
            <dt>Priority vehicle check</dt><dd>{open.summary.priority_method || "not run"}</dd>
          </dl>
          <div className="row" style={{ marginTop: 14 }}>
            <Link className="btn primary" style={{ textDecoration: "none" }} to="/incidents">See incidents</Link>
            <Link className="btn" style={{ textDecoration: "none" }} to="/plates">See number plates</Link>
          </div>
        </Modal>
      )}
    </>
  );
}
