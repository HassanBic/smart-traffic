// Small fetch helpers shared by every page.
async function request(method, url, body) {
  const opts = { method, headers: {} };
  if (body instanceof FormData) opts.body = body;
  else if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(url, opts);
  } catch {
    throw new Error("Cannot reach the server. Check that the backend is running.");
  }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (typeof data.detail === "string") msg = data.detail;
      else if (Array.isArray(data.detail)) msg = data.detail.map((d) => d.msg).join("; ");
    } catch { /* keep default */ }
    throw new Error(msg);
  }
  return res.json();
}

export const api = {
  get: (url) => request("GET", url),
  post: (url, body) => request("POST", url, body ?? {}),
  patch: (url, body) => request("PATCH", url, body),
  del: (url) => request("DELETE", url),
};

export const qs = (params) =>
  Object.entries(params)
    .filter(([, v]) => v !== "" && v !== null && v !== undefined && v !== false)
    .map(([k, v]) => `${k}=${encodeURIComponent(v)}`)
    .join("&");

export const ROADS = { N: "North", E: "East", S: "South", W: "West" };
export const ROAD_COLORS = { N: "#1f6fd0", E: "#d98e04", S: "#1f9d5c", W: "#b8457a" };
export const MOVES = { straight: "Straight", left: "Left turn", right: "Right turn" };
export const MODES = {
  manual: { name: "Manual", hint: "You open one path at a time" },
  fixed: { name: "Fixed time", hint: "Same schedule repeats" },
  adaptive: { name: "AI adaptive", hint: "PPO reacts to live traffic" },
};
export const INCIDENT_TYPES = {
  no_helmet: "No helmet",
  crowd: "Crowd",
  crowd_blockage: "Crowd blocking road",
  accident: "Possible accident",
  fight: "Possible fight",
  obstruction: "Traffic obstruction",
  priority_vehicle: "Priority vehicle",
};
export const EMERGENCY = {
  ambulance: "Ambulance",
  security: "Elite force / security",
  police: "Police",
  fire: "Fire & rescue",
};

export const clock = (s) => {
  s = Math.max(0, Math.floor(s || 0));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return `${h ? h + ":" : ""}${String(m).padStart(h ? 2 : 1, "0")}:${String(sec).padStart(2, "0")}`;
};
export const when = (iso) => (iso ? new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "");
