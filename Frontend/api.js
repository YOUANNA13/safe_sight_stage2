const USE_MOCK = false;
const API_URL = location.protocol === "file:" || location.port === "5500"
  ? "http://127.0.0.1:8000"
  : location.origin;
const API_BASE = API_URL + "/api";

const VIOLATION_CLASSES = ["no_helmet", "no_vest", "no_helmet_no_vest", "chain_open", "restricted_zone", "danger_zone"];

// The access token lasts 15 minutes. When it has expired, the refresh token gets a new pair, once for all requests
// that are waiting (a refresh token works only once). Resolves to true when the session goes on.
let refreshing = null;
function refreshSession() {
  if (refreshing) return refreshing;
  const session = getSession();
  if (!session || !session.refresh_token) return Promise.resolve(false);
  refreshing = fetch(API_BASE + "/auth/refresh", sendJson("POST", { refresh_token: session.refresh_token }))
    .then(async function (res) {
      if (res.status === 401) return false;
      if (!res.ok) throw new Error("HTTP " + res.status);
      const next = await res.json();
      if (!getSession()) return false; // signed out in the meantime
      saveSession(next);
      return true;
    })
    .finally(function () { refreshing = null; });
  return refreshing;
}

// fetch() with the signed-in account's token.
async function authFetch(url, options) {
  function send() {
    const session = typeof getSession === "function" ? getSession() : null;
    const headers = Object.assign({}, (options || {}).headers);
    if (session) headers.Authorization = "Bearer " + session.token;
    return fetch(url, Object.assign({}, options, { headers: headers }));
  }
  const res = await send();
  const signingIn = url.indexOf("/auth/login") >= 0;
  return res.status === 401 && !signingIn && (await refreshSession()) ? send() : res;
}

async function getJson(path, options) {
  const res = await authFetch(API_BASE + path, options);
  if (!res.ok) {
    const err = new Error("HTTP " + res.status);
    err.status = res.status;
    try {
      err.detail = (await res.json()).detail; // the server's reason, e.g. "The current password is wrong"
    } catch (e) {}
    throw err;
  }
  if (res.status === 204) return null;
  return res.json();
}

function wait(ms) {
  return new Promise(function (r) {
    setTimeout(r, ms);
  });
}

// Demo mode (USE_MOCK) has no real accounts: any email and password signs in as a project manager.
// No passwords live in this file: it is sent to everyone who opens the site.
const MOCK_PEOPLE = [
  { name: "Ziad", email: "ziad@safesight.test", role: "project_manager" },
  { name: "Anna HSE", email: "anna@safesight.test", role: "hse" },
  { name: "George", email: "supervisor@safesight.test", role: "site_engineer" },
  { name: "Omar HR", email: "hr@safesight.test", role: "hr_manager" },
];

async function login(email, password) {
  if (USE_MOCK) {
    await wait(500);
    return {
      token: "mock-project_manager",
      user: { name: "Demo", email: email.trim().toLowerCase(), role: "project_manager" },
    };
  }
  try {
    return await getJson("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: email, password: password }),
    });
  } catch (e) {
    if (e.status === 401) e.code = "invalidCredentials";
    if (e.status === 403) e.code = "accountDisabled";
    if (e.status === 429) e.code = "tooManyAttempts";
    throw e;
  }
}

async function requestPasswordReset(email) {
  if (USE_MOCK) {
    await wait(700);
    return { ok: true };
  }
  return getJson("/auth/forgot-password", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email: email }),
  });
}

async function resetPassword(token, password) {
  if (USE_MOCK) {
    await wait(500);
    return { ok: true };
  }
  return getJson("/auth/reset-password", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token: token, password: password }),
  });
}

async function getUsers() {
  if (USE_MOCK) {
    return MOCK_PEOPLE;
  }
  return getJson("/users");
}

function sendJson(method, body) {
  return { method: method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

// Project managers: accounts. Adding one or a new temporary password returns that password once.
async function addUser(user) {
  return getJson("/users", sendJson("POST", user));
}

async function editUser(id, changes) {
  return getJson("/users/" + id, sendJson("PATCH", changes));
}

async function newTempPassword(id) {
  return getJson("/users/" + id + "/temporary-password", { method: "POST" });
}

async function deleteUser(id) {
  return getJson("/users/" + id, { method: "DELETE" });
}

async function changePassword(current, next) {
  return getJson("/auth/change-password", sendJson("POST", { current_password: current, new_password: next }));
}

async function getAnalytics(days) {
  if (USE_MOCK) {
    const dayList = [];
    for (let i = days - 1; i >= 0; i--) {
      const d = new Date(Date.now() - i * 86400000);
      dayList.push(d.toISOString().slice(0, 10));
    }
    return {
      hours: Array.from({ length: 24 }, function (_, h) { return h; }),
      violationsByHour: [0, 0, 0, 0, 0, 0, 1, 4, 7, 9, 6, 5, 3, 4, 6, 5, 3, 1, 0, 0, 0, 0, 0, 0],
      days: dayList,
      violationsByDay: dayList.map(function (_, i) { return 8 + ((i * 7) % 11); }),
      complianceByDay: dayList.map(function (_, i) { return 70 + ((i * 5) % 20); }),
      violationsByType: { no_helmet: 26, no_vest: 18, no_helmet_no_vest: 3 },
    };
  }
  return getJson("/analytics?days=" + days);
}

async function getStatistics(from, to) {
  if (USE_MOCK) {
    return { persons_seen: 40, helmet_compliance: 0.85, vest_compliance: 0.9, safety_index: 0.8625, violations: 12,
             by_violation: { no_helmet: 6, no_vest: 4, no_helmet_no_vest: 2 }, active_alerts: 3, alerts_sent: 12 };
  }
  const q = [];
  if (from) q.push("from=" + encodeURIComponent(from));
  if (to) q.push("to=" + encodeURIComponent(to));
  return getJson("/statistics" + (q.length ? "?" + q.join("&") : ""));
}

async function getCameras() {
  if (USE_MOCK) {
    return [1, 2, 3, 4].map(function (n) {
      return { id: "cam" + n, name: "Camera " + n, location: null, active: true, last_seen: null, online: n < 4,
               last_snapshot_url: null };
    });
  }
  return getJson("/cameras");
}

async function getAlerts(acknowledged) {
  if (USE_MOCK) {
    const now = Date.now();
    return [
      { alert_id: "a1", camera_id: "cam1", violation: "no_helmet", severity: "high", ts: new Date(now - 6e5).toISOString(),
        end_ts: null, acknowledged: false, snapshot_url: null },
      { alert_id: "a2", camera_id: "cam3", violation: "no_vest", severity: "medium", ts: new Date(now - 2e6).toISOString(),
        end_ts: new Date(now - 1.9e6).toISOString(), acknowledged: true, snapshot_url: null },
    ];
  }
  return getJson("/alerts?limit=50" + (acknowledged === undefined ? "" : "&acknowledged=" + acknowledged));
}

async function ackAlert(alertId) {
  if (USE_MOCK) return { alert_id: alertId, acknowledged: true };
  return getJson("/alerts/" + encodeURIComponent(alertId) + "/ack", { method: "POST" });
}

// status: new, acknowledged, investigating or resolved
async function setAlertStatus(alertId, status) {
  return getJson("/alerts/" + encodeURIComponent(alertId), sendJson("PATCH", { status: status }));
}

async function getIncidents() {
  if (USE_MOCK) {
    return [
      { id: 2, date: "2026-11-22", time: "10:32", camera: 1, severity: "medium", violations: 1, types: { no_vest: 1 } },
      { id: 1, date: "2026-11-22", time: "09:41", camera: 1, severity: "high", violations: 2, types: { no_helmet: 1, no_vest: 1 } },
    ];
  }
  return getJson("/incidents");
}

async function openIncidentReport(id, lang) {
  if (USE_MOCK) {
    alert("PDF reports need the real API (USE_MOCK = false)");
    return;
  }
  const res = await authFetch(API_BASE + "/incidents/" + id + "/report.pdf?lang=" + lang);
  if (!res.ok) {
    const err = new Error("HTTP " + res.status);
    err.status = res.status;
    throw err;
  }
  const url = URL.createObjectURL(await res.blob());
  window.open(url, "_blank");
  setTimeout(function () { URL.revokeObjectURL(url); }, 60000);
}

async function getHealth() {
  if (USE_MOCK) return { weights: "mock", ppe_model: true };
  return getJson("/health");
}

async function detectImage(file) {
  if (USE_MOCK) {
    await new Promise(function (r) {
      setTimeout(r, 800);
    });
    return {
      detections: [
        { label: "person", confidence: 0.95, box: [40, 40, 220, 400] },
        { label: "no_helmet", confidence: 0.91, box: [90, 70, 170, 130] },
        { label: "vest", confidence: 0.88, box: [60, 120, 200, 260] },
      ],
    };
  }
  const form = new FormData();
  form.append("file", file);
  return getJson("/detect", { method: "POST", body: form });
}

// The server refused the access token: get a new one and connect again, or go to the sign-in page.
function reconnectSignedIn(open, onExpired) {
  refreshSession().then(function (ok) { ok ? open() : onExpired(); })
    .catch(function () { setTimeout(open, 5000); }); // no connection right now
}

function connectAlerts(onMessage, onExpired, onStatus) {
  onStatus = onStatus || function () {};
  if (USE_MOCK) return onStatus(true);
  if (!getSession()) return;
  const url = API_URL.replace(/^http/, "ws") + "/ws/alerts";
  let retry = 1000;
  function open() {
    const ws = new WebSocket(url);
    ws.onopen = function () {
      ws.send(JSON.stringify({ token: (getSession() || {}).token }));
    };
    ws.onmessage = function (e) {
      const msg = JSON.parse(e.data);
      if (msg.type === "ready") {
        retry = 1000;
        onStatus(true);
      } else onMessage(msg);
    };
    ws.onclose = function (e) {
      onStatus(false);
      if (e.code === 4401) return reconnectSignedIn(open, onExpired);
      if (e.code === 4403) return;
      setTimeout(open, retry);
      retry = Math.min(retry * 2, 30000);
    };
  }
  open();
}

// Live annotated camera video over /ws/live: each binary message is one JPEG frame (the newest one).
// onFrame(objectUrl) gets a blob URL for an <img>; the previous URL is freed once the next frame is shown.
function connectLiveVideo(camera, onFrame, onExpired) {
  if (USE_MOCK) return { setCamera: function () {} };
  if (!getSession()) return { setCamera: function () {} };
  const url = API_URL.replace(/^http/, "ws") + "/ws/live";
  let ws = null, retry = 1000, prevUrl = null;
  function open() {
    ws = new WebSocket(url);
    ws.binaryType = "blob";
    ws.onopen = function () {
      ws.send(JSON.stringify({ token: (getSession() || {}).token, camera: camera }));
    };
    ws.onmessage = function (e) {
      if (typeof e.data === "string") { retry = 1000; return; } // {"type": "ready"}
      const objectUrl = URL.createObjectURL(e.data);
      onFrame(objectUrl);
      if (prevUrl) URL.revokeObjectURL(prevUrl);
      prevUrl = objectUrl;
    };
    ws.onclose = function (e) {
      if (e.code === 4401) return reconnectSignedIn(open, onExpired);
      if (e.code === 4403) return;
      setTimeout(open, retry);
      retry = Math.min(retry * 2, 30000);
    };
  }
  open();
  return {
    setCamera: function (cam) {
      if (!cam || cam === camera) return;
      camera = cam;
      if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ camera: cam }));
    },
  };
}

const snapshotCache = new Map();
function getSnapshotUrl(snapshotUrl, width) {
  // width: ask the API for a small thumbnail (tables, cards) instead of the full camera frame
  const src = width ? snapshotUrl + (snapshotUrl.indexOf("?") < 0 ? "?" : "&") + "w=" + width : snapshotUrl;
  // cache the promise, so the same picture shown in several places is downloaded once
  if (snapshotCache.has(src)) return snapshotCache.get(src);
  snapshotUrl = src;
  const pending = authFetch(API_URL + snapshotUrl).then(async function (res) {
    if (!res.ok) {
      const err = new Error("HTTP " + res.status);
      err.status = res.status;
      throw err;
    }
    return URL.createObjectURL(await res.blob());
  });
  snapshotCache.set(snapshotUrl, pending);
  pending.catch(function () { snapshotCache.delete(snapshotUrl); });
  return pending;
}
