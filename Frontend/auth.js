// The API serves the dashboard itself at port 8000. A page opened from a plain file server (port 5500)
// or from disk has no data behind it and every request waits for a timeout, so go to the real address.
if (location.protocol === "file:" || location.port === "5500") {
  location.replace("http://127.0.0.1:8000/" + (location.pathname.split("/").pop() || "index.html"));
}

const SESSION_KEY = "safesight_session";
const IDLE_LIMIT_MS = 30 * 60 * 1000;

try {
  localStorage.removeItem(SESSION_KEY);
} catch (e) {}

function getSession() {
  try {
    const session = JSON.parse(sessionStorage.getItem(SESSION_KEY));
    if (!session) return null;
    if (Date.now() - (session.lastActive || 0) > IDLE_LIMIT_MS) {
      sessionStorage.removeItem(SESSION_KEY);
      return null;
    }
    return session;
  } catch (e) {
    return null;
  }
}

function saveSession(session) {
  session.lastActive = Date.now();
  try {
    sessionStorage.setItem(SESSION_KEY, JSON.stringify(session));
  } catch (e) {}
}

function touchSession() {
  const session = getSession();
  if (session && Date.now() - session.lastActive > 60 * 1000)
    saveSession(session);
}
["click", "keydown", "scroll"].forEach(function (evt) {
  window.addEventListener(evt, touchSession, { passive: true });
});

function logout() {
  const session = getSession();
  if (session && typeof USE_MOCK !== "undefined" && !USE_MOCK) {
    fetch(API_URL + "/api/auth/logout", {
      method: "POST",
      headers: { Authorization: "Bearer " + session.token, "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: session.refresh_token || "" }),
      keepalive: true,
    }).catch(function () {});
  }
  try {
    sessionStorage.removeItem(SESSION_KEY);
  } catch (e) {}
  window.location.replace("./");
}

const ROLE_PERMISSIONS = {
  project_manager: ["view_stats", "view_alerts", "view_users", "view_reports", "manage_users", "manage_alerts"],
  hse: ["view_stats", "view_alerts", "check_image", "view_reports", "manage_alerts"],
  site_engineer: ["view_stats", "view_alerts", "check_image", "manage_alerts"],
  hr_manager: ["view_stats", "view_users"],
};

function hasPermission(permission) {
  const session = getSession();
  if (!session) return false;
  const permissions =
    session.user.permissions || ROLE_PERMISSIONS[session.user.role] || [];
  return permissions.includes(permission);
}

function requireAuth() {
  const session = getSession();
  if (!session) {
    window.location.replace("./");
    return null;
  }
  saveSession(session);
  document.querySelectorAll("[data-permission]").forEach(function (el) {
    el.hidden = !hasPermission(el.dataset.permission);
  });
  return session;
}

function protectFromBackButton() {
  window.addEventListener("pageshow", function (e) {
    if (e.persisted && !getSession()) window.location.replace("./");
  });
}
