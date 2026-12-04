import { useCallback, useEffect, useState } from "react";
import { api, qs } from "../api";
import { useToast } from "../sim";

/**
 * Searchable, filterable, paginated table with CSV export.
 *   dataset  - incidents | vehicles | emergencies | snapshots | events
 *   fixed    - filters that always apply (e.g. {type: "no_helmet"})
 *   types    - optional {value: label} for a type dropdown
 *   columns  - [{label, render(row)}]
 */
export default function RecordsTable({ dataset, columns, fixed = {}, types, searchHint = "Search", videoFilter = false,
  onRow, reloadKey = 0, pageSize = 20, dates = true }) {
  const notify = useToast();
  const [f, setF] = useState({ q: "", type: "", video_id: "", date_from: "", date_to: "" });
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [videos, setVideos] = useState([]);
  const fixedKey = JSON.stringify(fixed);
  const params = { ...f, ...JSON.parse(fixedKey) };

  const load = useCallback(() => {
    api.get(`/api/records/${dataset}?${qs({ ...f, ...JSON.parse(fixedKey), page, page_size: pageSize })}`)
      .then(setData).catch((e) => notify(e.message, true));
  }, [dataset, f, fixedKey, page, pageSize, notify]);

  useEffect(() => { const t = setTimeout(load, 200); return () => clearTimeout(t); }, [load, reloadKey]);
  useEffect(() => { if (videoFilter) api.get("/api/videos").then(setVideos).catch(() => {}); }, [videoFilter]);

  const set = (k) => (e) => { setPage(1); setF({ ...f, [k]: e.target.value }); };
  const pages = data ? Math.max(1, Math.ceil(data.total / pageSize)) : 1;
  const filtered = Object.values(f).some(Boolean);

  return (
    <>
      <div className="filters no-print">
        <label className="field">{searchHint}<input type="text" value={f.q} onChange={set("q")} placeholder="Type to search" /></label>
        {types && <label className="field">Type
          <select value={f.type} onChange={set("type")}>
            <option value="">All</option>
            {Object.entries(types).map(([k, n]) => <option key={k} value={k}>{n}</option>)}
          </select>
        </label>}
        {videoFilter && <label className="field">Video
          <select value={f.video_id} onChange={set("video_id")}>
            <option value="">All videos</option>
            {videos.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
          </select>
        </label>}
        {dates && <>
          <label className="field">From<input type="date" value={f.date_from} onChange={set("date_from")} /></label>
          <label className="field">To<input type="date" value={f.date_to} onChange={set("date_to")} /></label>
        </>}
        {filtered && <button className="btn" onClick={() => { setPage(1); setF({ q: "", type: "", video_id: "", date_from: "", date_to: "" }); }}>Clear filters</button>}
        <a className="btn" style={{ marginLeft: "auto", textDecoration: "none" }} href={`/api/export/${dataset}.csv?${qs(params)}`}>Export CSV</a>
      </div>
      <div className="table-wrap">
        <table>
          <thead><tr>{columns.map((c) => <th key={c.label}>{c.label}</th>)}</tr></thead>
          <tbody>
            {data?.items.map((row) => (
              <tr key={row.id} className={onRow ? "click" : ""} onClick={onRow ? () => onRow(row, load) : undefined}
                tabIndex={onRow ? 0 : undefined} onKeyDown={onRow ? (e) => e.key === "Enter" && onRow(row, load) : undefined}>
                {columns.map((c) => <td key={c.label}>{c.render(row)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
        {data && !data.items.length && (
          <div className="empty">{filtered ? "Nothing matches these filters." : "No records yet."}</div>
        )}
      </div>
      {data && data.total > 0 && (
        <div className="row between no-print" style={{ marginTop: 10 }}>
          <span className="muted small">{data.total} record{data.total === 1 ? "" : "s"}</span>
          <div className="row">
            <button className="btn sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
            <span className="small">Page {page} of {pages}</span>
            <button className="btn sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>
          </div>
        </div>
      )}
    </>
  );
}
