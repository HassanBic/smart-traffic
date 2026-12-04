import { useState } from "react";
import { api, clock, INCIDENT_TYPES, when } from "../api";
import RecordsTable from "../components/RecordsTable";
import { useAction } from "../sim";

const TONE = { no_helmet: "wait", accident: "stop", fight: "stop", crowd_blockage: "wait", obstruction: "wait", crowd: "info", priority_vehicle: "info" };

export function Modal({ title, onClose, children }) {
  return (
    <div className="modal-back" onClick={onClose}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()}>
        <div className="row between" style={{ marginBottom: 12 }}>
          <h2>{title}</h2>
          <button className="btn sm" onClick={onClose} autoFocus>Close</button>
        </div>
        {children}
      </div>
    </div>
  );
}

function IncidentModal({ row, reload, onClose }) {
  const run = useAction();
  const [showClip, setShowClip] = useState(false);
  const mark = (reviewed) => run(() => api.patch(`/api/records/incidents/${row.id}`, { reviewed }), reviewed ? "Marked as reviewed" : "Marked as not reviewed").then(() => { reload(); onClose(); });
  const remove = () => run(() => api.del(`/api/records/incidents/${row.id}`), "Record deleted").then(() => { reload(); onClose(); });
  return (
    <Modal title={`${INCIDENT_TYPES[row.type] || row.type} at ${clock(row.timestamp)}`} onClose={onClose}>
      {row.clip && <div className="seg" style={{ marginBottom: 10 }}>
        <button className={!showClip ? "on" : ""} onClick={() => setShowClip(false)}>Image</button>
        <button className={showClip ? "on" : ""} onClick={() => setShowClip(true)}>Video clip</button>
      </div>}
      {showClip ? <video src={row.clip} controls autoPlay /> : <img src={row.image} alt="Evidence frame" />}
      <dl className="kv" style={{ marginTop: 14 }}>
        <dt>Video</dt><dd>{row.video}</dd>
        <dt>Time in video</dt><dd>{clock(row.timestamp)} ({row.timestamp}s)</dd>
        <dt>Confidence</dt><dd>{Math.round(row.confidence * 100)}%</dd>
        <dt>Number plate</dt><dd>{row.plate_text ? <span className="plate">{row.plate_text}</span> : "Not readable"}</dd>
        {Object.entries(row.details).map(([k, v]) => [
          <dt key={k}>{k.replace(/_/g, " ")}</dt>, <dd key={k + "v"}>{Array.isArray(v) ? v.join(", ") : String(v)}</dd>,
        ])}
        <dt>Recorded</dt><dd>{when(row.created_at)}</dd>
      </dl>
      <div className="row" style={{ marginTop: 14 }}>
        <button className="btn primary" onClick={() => mark(!row.reviewed)}>{row.reviewed ? "Mark as not reviewed" : "Mark as reviewed"}</button>
        <a className="btn" href={row.image} download style={{ textDecoration: "none" }}>Download image</a>
        {row.clip && <a className="btn" href={row.clip} download style={{ textDecoration: "none" }}>Download clip</a>}
        <button className="btn" style={{ marginLeft: "auto" }} onClick={remove}>Delete record</button>
      </div>
    </Modal>
  );
}

function IncidentTable({ fixed, types }) {
  const [open, setOpen] = useState(null);
  return (
    <>
      <RecordsTable dataset="incidents" fixed={fixed} types={types} videoFilter searchHint="Search plate or type"
        onRow={(row, reload) => setOpen({ row, reload })}
        columns={[
          { label: "Evidence", render: (r) => <img className="thumb" src={r.image} alt="" loading="lazy" /> },
          { label: "Type", render: (r) => <span className={"pill " + (TONE[r.type] || "")}>{INCIDENT_TYPES[r.type] || r.type}</span> },
          { label: "Video", render: (r) => r.video },
          { label: "Time in video", render: (r) => clock(r.timestamp) },
          { label: "Number plate", render: (r) => (r.plate_text ? <span className="plate">{r.plate_text}</span> : <span className="muted">Not readable</span>) },
          { label: "Confidence", render: (r) => `${Math.round(r.confidence * 100)}%` },
          { label: "Status", render: (r) => (r.reviewed ? <span className="pill go">Reviewed</span> : <span className="pill">New</span>) },
          { label: "Recorded", render: (r) => when(r.created_at) },
        ]} />
      {open && <IncidentModal {...open} onClose={() => setOpen(null)} />}
    </>
  );
}

export function Incidents() {
  return (
    <>
      <div className="page-head"><div>
        <h1>Incidents</h1>
        <p>Everything the video analysis flagged. Open a row to see the image and clip, then mark it reviewed.
          Accidents and fights are flagged as possible and need a person to confirm.</p>
      </div></div>
      <div className="panel"><IncidentTable types={INCIDENT_TYPES} /></div>
    </>
  );
}

export function Helmets() {
  return (
    <>
      <div className="page-head"><div>
        <h1>Helmet violations</h1>
        <p>Motorcycle riders detected without a helmet, with the plate when it could be read.</p>
      </div></div>
      <div className="panel"><IncidentTable fixed={{ type: "no_helmet" }} /></div>
    </>
  );
}

const VEHICLE_TYPES = { car: "Car", motorcycle: "Motorcycle", bus: "Bus", truck: "Truck", bicycle: "Bicycle" };

export function Plates() {
  const [open, setOpen] = useState(null);
  const [all, setAll] = useState(false);
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Number plates</h1>
          <p>One row per vehicle tracked in a video, with its captured image and the plate text read by OCR.</p>
        </div>
        <label className="check no-print">
          <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> Include vehicles with unreadable plates
        </label>
      </div>
      <div className="panel">
        <RecordsTable dataset="vehicles" fixed={all ? {} : { has_plate: true }} types={VEHICLE_TYPES} videoFilter
          searchHint="Search plate number" onRow={(row) => setOpen(row)}
          columns={[
            { label: "Vehicle", render: (r) => <img className="thumb" src={r.image} alt="" loading="lazy" /> },
            { label: "Plate image", render: (r) => (r.plate_image ? <img className="thumb" src={r.plate_image} alt="" loading="lazy" style={{ objectFit: "contain" }} /> : "") },
            { label: "Number plate", render: (r) => (r.plate_text ? <span className="plate">{r.plate_text}</span> : <span className="muted">Not readable</span>) },
            { label: "OCR confidence", render: (r) => (r.plate_text ? `${Math.round(r.plate_confidence * 100)}%` : "") },
            { label: "Type", render: (r) => VEHICLE_TYPES[r.vehicle_type] || r.vehicle_type },
            { label: "Video", render: (r) => r.video },
            { label: "Seen", render: (r) => `${clock(r.first_seen)} to ${clock(r.last_seen)}` },
            { label: "Recorded", render: (r) => when(r.created_at) },
          ]} />
      </div>
      {open && (
        <Modal title={open.plate_text || `${VEHICLE_TYPES[open.vehicle_type] || "Vehicle"} #${open.track_id}`} onClose={() => setOpen(null)}>
          <img src={open.image} alt="Captured vehicle" />
          {open.plate_image && <img src={open.plate_image} alt="Plate crop" style={{ maxHeight: 120, marginTop: 10 }} />}
          <dl className="kv" style={{ marginTop: 14 }}>
            <dt>Number plate</dt><dd>{open.plate_text ? <span className="plate">{open.plate_text}</span> : "Not readable"}</dd>
            <dt>Vehicle type</dt><dd>{VEHICLE_TYPES[open.vehicle_type] || open.vehicle_type}</dd>
            <dt>Video</dt><dd>{open.video}</dd>
            <dt>Seen</dt><dd>{clock(open.first_seen)} to {clock(open.last_seen)}</dd>
          </dl>
        </Modal>
      )}
    </>
  );
}
