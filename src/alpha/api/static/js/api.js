// Talking to ALPHA's local API, and the state the views share.

export async function api(path, options = {}) {
  const response = await fetch(path, options);
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const e = body && body.error ? body.error : { code: String(response.status), message: "" };
    // The message is for people; the code stays on the error for the page.
    const error = new Error(e.message || e.code);
    error.code = e.code;
    throw error;
  }
  return body;
}

export const state = {
  tracks: [], // GET /tracks
  demInfo: { datasets: [], downloads_available: false }, // GET /dem/datasets
  elevation: "recorded", // the elevation series for details, compare, scenarios
  previews: new Map(), // track id -> { distance_m, elevation_m } (GET /previews)
  listeners: new Set(), // called after the track list changed
};

export const elevationQuery = () => "elevation=" + encodeURIComponent(state.elevation);

export async function loadTracks() {
  state.tracks = await api("/tracks");
  for (const listener of state.listeners) listener();
  return state.tracks;
}

export const trackItem = (id) => state.tracks.find((i) => i.record.id === id);

// Small profiles for the list; the list is drawn without them and filled in.
export async function loadPreviews() {
  try {
    const r = await api(`/previews?${elevationQuery()}`);
    state.previews = new Map(r.tracks.map((p) => [p.track_id, p]));
  } catch { state.previews = new Map(); /* the list works without them */ }
  return state.previews;
}

export async function loadDemInfo() {
  try { state.demInfo = await api("/dem/datasets"); } catch { /* no DEM info: recorded only */ }
  return state.demInfo;
}

export async function patchTrack(id, body) {
  return api(`/tracks/${id}`, {
    method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
}
