// Light or dark, and the text size, for the sign-in pages. Same "theme" key as the dashboard, so the choice carries over both ways.
// Loaded in <head>, so the page never flashes in the wrong colors.
(function () {
  try {
    document.documentElement.dataset.theme = localStorage.getItem("theme") === "dark" ? "dark" : "light";
  } catch (e) {
    document.documentElement.dataset.theme = "light";
  }
  try {
    document.documentElement.dataset.size = localStorage.getItem("textSize") || "m"; // text size chosen in the dashboard
  } catch (e) {}
})();

function toggleTheme() {
  const theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = theme;
  try {
    localStorage.setItem("theme", theme);
  } catch (e) {}
}

document.addEventListener("langchange", function () {
  const btn = document.getElementById("themeBtn");
  if (btn) btn.setAttribute("aria-label", t("darkMode")), (btn.title = t("darkMode"));
});
