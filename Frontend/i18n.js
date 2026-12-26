const translations = {
  en: {
    langBtn: "العربية",
    tagline: "See risks. Ensure safety.",
    loginTitle: "Sign in to continue",
    email: "Email",
    emailPlaceholder: "name@company.com",
    password: "Password",
    login: "Sign in",
    signingIn: "Signing in...",
    emailRequired: "Please enter your email",
    emailInvalid: "That email doesn't look right",
    passwordRequired: "Please enter your password",
    invalidCredentials: "Wrong email or password",
    show: "Show",
    hide: "Hide",
    forgotPassword: "Forgot password?",
    demoHint: "Demo mode: any email and password signs in",
    resetTitle: "Reset your password",
    resetIntro: "Enter your email and we'll send you a link to set a new password.",
    sendResetLink: "Send link",
    sending: "Sending...",
    resetSent: "If an account exists for that email, a reset link will arrive in a few minutes.",
    backToLogin: "Back to sign in",
    newPasswordTitle: "Set a new password",
    newPassword: "New password",
    confirmPassword: "Repeat the password",
    savePassword: "Save password",
    passwordChanged: "Your password was changed. Sign in with the new one.",
    passwordTooShort: "The password must be at least 8 characters",
    passwordsDontMatch: "The passwords don't match",
    resetLinkInvalid: "This link is invalid or expired. Request a new one.",
    navDashboard: "Dashboard",
    navAlerts: "Alerts",
    navReports: "Reports",
    safetyOverview: "Safety overview",
    overviewSubtitle: "Live PPE monitoring on site",
    systemOnline: "System online",
    systemOffline: "Disconnected",
    alertsToday: "Alerts today",
    safetyScore: "Safety score",
    camerasTitle: "Cameras",
    viewAll: "View all",
    latestFrame: "Latest violation frame",
    noFrameYet: "No violation frames yet",
    liveVideo: "Live video",
    darkMode: "Dark mode",
    navHome: "Home",
    ackShort: "Done",
    settings: "Settings",
    language: "Language",
    more: "More",
    tapCamera: "Tap a camera to watch it live",
    openViolations: "Open violations",
    siteSafe: "Site is safe · no open violations",
    tapToView: "Tap to view",
    today: "Today",
    now: "Now",
    camerasLive: "Cameras live",
    noWorkersToday: "No workers seen yet today",
    yesterday: "Yesterday",
    all: "All",
    openAlerts: "Open",
    alertSound: "Alert sound",
    vibration: "Vibration",
    alertsPaused: "Alerts paused",
    noServer: "No connection to the server",
    noInternet: "No internet connection",
    reconnecting: "Reconnecting…",
    connectionRestored: "Connection restored",
    connecting: "Connecting…",
    textSize: "Text size",
    sizeSmall: "Small",
    sizeNormal: "Normal",
    sizeLarge: "Large",
    sizeLargest: "Largest",
    noAlertsTitle: "No violations",
    noAlertsSub: "The site is safe. New violations show up here right away.",
    allAcknowledged: "All alerts have been reviewed",
    noHighAlerts: "No high-risk alerts",
    noMediumAlerts: "No medium-risk alerts",
    noCamerasSub: "Cameras show up here once the system on site starts sending.",
    noFrameSub: "The latest violation snapshot will show here.",
    safetyAnalytics: "Safety analytics",
    violationsLabel: "Violations",
    topViolations: "Top violations",
    siteStatistics: "Site statistics",
    totalViolations: "Total violations",
    avgCompliance: "Average compliance",
    peakHour: "Peak hour today",
    mostCommon: "Most common",
    noCameras: "No cameras yet",
    cameraOnline: "Live",
    cameraIdle: "No signal",
    lastSeen: "Last frame",
    never: "never",
    activeAlerts: "Active alerts",
    no_helmet_no_vest: "No helmet and no vest",
    ack: "Mark as seen",
    acknowledged: "Seen",
    ongoing: "Ongoing",
    status: "Status",
    users: "Users",
    analytics: "Analytics",
    last7Days: "Last 7 days",
    last14Days: "Last 14 days",
    last30Days: "Last 30 days",
    chartByHour: "Violations by hour (today)",
    chartByDay: "Violations per day",
    chartByType: "Violations by type",
    chartCompliance: "PPE compliance per day",
    noChartData: "No violations recorded in this period yet. The charts fill in as the camera and model detect violations.",
    reports: "Violation reports",
    reportsIntro: "A report is created automatically for every image with a violation. Click PDF to open it in the current language.",
    reportNo: "Report No.",
    dateTime: "Date & time",
    downloadPdf: "PDF",
    noReports: "No reports yet",
    name: "Name",
    role: "Role",
    addUser: "Add user",
    editUser: "Edit user",
    usersIntro: "Add the people who use the dashboard and choose what each one can see.",
    usersReadOnly: "Only a project manager can add or change accounts.",
    you: "You",
    mainAccount: "Main account",
    mainAccountHint: "Set in the server settings on Render",
    accountOff: "Turned off",
    needsNewPassword: "Has not set a password yet",
    edit: "Edit",
    tempPassword: "Temporary password",
    turnOff: "Turn off",
    turnOn: "Turn on",
    deleteUser: "Delete",
    confirmDeleteUser: "Delete this account? This cannot be undone.",
    confirmTurnOff: "Turn off this account? They will be signed out and cannot sign in until you turn it on again.",
    confirmTempPassword: "Make a new temporary password? Their current password will stop working.",
    roleHint_project_manager: "Sees everything and manages accounts",
    roleHint_hse: "Alerts, cameras, analytics, reports and image check",
    roleHint_site_engineer: "Alerts, cameras, analytics and image check",
    roleHint_hr_manager: "Camera status, analytics and users, no live video",
    save: "Save",
    cancel: "Cancel",
    giveTempPassword: "Give this password to the person",
    tempPasswordNote: "They will choose their own password the first time they sign in. It will not be shown again.",
    copy: "Copy",
    copied: "Copied",
    done: "Done",
    emailTaken: "This email already has an account",
    nameRequired: "Please enter the name",
    changePassword: "Change password",
    currentPassword: "Current password",
    mustChangeTitle: "Choose your own password",
    mustChangeSub: "You signed in with a temporary password. Choose a new one to continue.",
    passwordUpdated: "Your password was changed",
    wrongCurrentPassword: "The current password is wrong",
    samePassword: "Choose a password different from the current one",
    accountDisabled: "This account is turned off. Ask your manager.",
    role_project_manager: "Project Manager",
    role_hse: "HSE Officer",
    role_site_engineer: "Site Engineer",
    role_hr_manager: "HR Manager",
    logout: "Log out",
    cameras: "Cameras",
    violationsToday: "Violations today",
    compliance: "Compliance rate",
    checkImage: "Check an image",
    analyzing: "Analyzing...",
    chooseImage: "Choose an image to analyze",
    detected: "Violations detected: ",
    apiError: "Could not reach the server",
    noAlerts: "No alerts yet",
    demoModel: "The current model is not trained on safety equipment, so it won't detect violations until it is trained",
    recentAlerts: "Recent alerts",
    time: "Time",
    camera: "Camera",
    violation: "Violation",
    severity: "Severity",
    frame: "Frame",
    high: "High",
    medium: "Medium",
    low: "Low",
    person: "Person",
    helmet: "Helmet",
    no_helmet: "No helmet",
    vest: "Vest",
    no_vest: "No vest",
    wheelbarrow: "Wheelbarrow",
    mixer_truck: "Mixer truck",
    vehicle_other: "Vehicle",
    chain_closed: "Chain closed",
    chain_open: "Chain open",
    emailOrUsername: "Email or username",
    tooManyAttempts: "Too many attempts. Wait 5 minutes and try again.",
    restricted_zone: "Restricted area entry",
    danger_zone: "Dangerous area entry",
    demo: "DEMO",
    demoHintEvent: "Simulated event, not a camera detection",
    demoCompany: "Demo company with simulated data",
    demoCamera: "Demo camera, not connected",
    status_new: "New",
    status_acknowledged: "Acknowledged",
    status_investigating: "Under investigation",
    status_resolved: "Resolved",
    workerNotIdentified: "Worker not identified",
    passwordRules: "Use at least 8 characters with a letter and a number",
  }
};

const FIXED = {
  ar: { langBtn: "English", emailPlaceholder: "name@company.com", downloadPdf: "PDF" },
  en: {},
};

const I18N_DEFAULT_API = location.protocol === "file:" || location.port === "5500" ? "http://127.0.0.1:8000" : location.origin;
const CACHE_KEY = "i18n_cache_ar_v16";

let arCache = {};
try {
  arCache = JSON.parse(localStorage.getItem(CACHE_KEY)) || {};
} catch (e) {}

let currentLang = "ar";
try {
  currentLang = localStorage.getItem("lang") || "ar";
} catch (e) {}

function t(key) {
  if (FIXED[currentLang][key] !== undefined) return FIXED[currentLang][key];
  const english = translations.en[key];
  if (english === undefined) return key;
  if (currentLang === "en") return english;
  return arCache[english] || english;
}

async function translateTexts(texts, target, source) {
  const apiUrl = typeof API_URL !== "undefined" ? API_URL : I18N_DEFAULT_API;
  const res = await fetch(apiUrl + "/api/translate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ texts: texts, target: target || "ar", source: source || "en" }),
  });
  if (!res.ok) throw new Error("HTTP " + res.status);
  return (await res.json()).translations;
}

async function loadArabic() {
  const missing = Object.keys(translations.en)
    .filter(function (key) {
      return FIXED.ar[key] === undefined && !arCache[translations.en[key]];
    })
    .map(function (key) {
      return translations.en[key];
    });
  if (missing.length === 0) return false;
  const result = await translateTexts(missing, "ar", "en");
  missing.forEach(function (text, i) {
    arCache[text] = result[i];
  });
  try {
    localStorage.setItem(CACHE_KEY, JSON.stringify(arCache));
  } catch (e) {}
  return true;
}

function applyTexts() {
  document.querySelectorAll("[data-i18n]").forEach(function (el) {
    el.textContent = t(el.dataset.i18n);
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach(function (el) {
    el.placeholder = t(el.dataset.i18nPlaceholder);
  });
  document.dispatchEvent(new Event("langchange"));
}

function setLang(lang) {
  currentLang = lang;
  try {
    localStorage.setItem("lang", lang);
  } catch (e) {}
  document.documentElement.lang = lang;
  document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  applyTexts();

  clearTimeout(arRetryTimer);
  arRetryDelay = 2000;
  if (lang === "ar") arRetryTimer = setTimeout(loadArabicWithRetry, 0);
}

// If the server does not answer (still starting, slow or no network), the page shows English for now and keeps
// trying in the background, waiting longer each time (2 s, 4 s, ... up to 30 s), until the Arabic texts arrive.
let arRetryTimer = null;
let arRetryDelay = 2000;

function loadArabicWithRetry() {
  arRetryTimer = null;
  loadArabic()
    .then(function (changed) {
      arRetryDelay = 2000;
      if (changed && currentLang === "ar") applyTexts();
    })
    .catch(function () {
      if (currentLang !== "ar") return;
      arRetryTimer = setTimeout(loadArabicWithRetry, arRetryDelay);
      arRetryDelay = Math.min(arRetryDelay * 2, 30000);
    });
}

// Back online: try now instead of waiting out the current delay.
window.addEventListener("online", function () {
  if (currentLang !== "ar") return;
  clearTimeout(arRetryTimer);
  arRetryDelay = 2000;
  loadArabicWithRetry();
});

function toggleLang() {
  setLang(currentLang === "ar" ? "en" : "ar");
}

setLang(currentLang);
