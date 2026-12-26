import { dateText, donut, number, plot, sparkline } from "./charts.js";
import { startLive, watchDevelopment } from "./live.js";

const $ = selector => document.querySelector(selector);
const $$ = selector => [...document.querySelectorAll(selector)];
const icon = name => `<svg class="icon" aria-hidden="true"><use href="#i-${name}"/></svg>`;
const escapeHTML = text => String(text).replaceAll("&", "&amp;").replaceAll("<", "&lt;")
  .replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;");
const pages = { overview: "Engineering overview", reviews: "Code reviews", deployments: "Deployments" };
const content = $("#content");
let request, resize;

function duration(value) {
  if (value === null) return "—";
  const minutes = Math.round(value);
  if (minutes < 60) return `${minutes}m`;
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}

function theme(mode) {
  document.documentElement.dataset.theme = mode;
  const dark = mode === "dark";
  $("#theme").innerHTML = icon(dark ? "sun" : "moon");
  $("#theme").ariaLabel = `Switch to ${dark ? "light" : "dark"} mode`;
  $("#theme").title = $("#theme").ariaLabel;
}
let saved;
try { saved = localStorage.getItem("devpulse-theme"); } catch { /* Private browsing. */ }
theme(saved === "light" ? "light" : "dark");
$("#theme").onclick = () => {
  const mode = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  theme(mode);
  try { localStorage.setItem("devpulse-theme", mode); } catch { /* Optional preference. */ }
};
$("#about").onclick = () => $("dialog[aria-labelledby=about-title]").showModal();

function viewLink(view, repo = $("#repo").value) {
  return "/?" + new URLSearchParams({ view, days: $("#days").value, repo });
}
function go() {
  const url = new URL(location.href);
  history.pushState(null, "", viewLink(url.searchParams.get("view") || "overview"));
  load();
}
$("#repo").onchange = $("#days").onchange = go;
window.onpopstate = load;

function change(now, before, lowerIsBetter, days) {
  if (now === null || before === null || !before) return '<small>No comparable baseline</small>';
  const diff = (now - before) / before * 100;
  if (!diff) return `<small>Unchanged vs. previous ${days} days</small>`;
  return `<span class="change ${(diff < 0) === lowerIsBetter ? "good" : "bad"}">
    ${icon(diff > 0 ? "up" : "down")}<span class="sr">${diff > 0 ? "Up" : "Down"}</span>${Math.abs(diff).toFixed(1)}%</span>
    <small>vs. previous ${days} days</small>`;
}

function metrics(data, cards = [
    ["commits", "Total commits", "commits", "lime"],
    ["merged", "Merged PRs", "merged", "violet"],
    ["review_minutes", "Median review time", "time", "gold"],
    ["deployments", "Deployments", "rocket", "cyan"],
  ]) {
  return `<div class="metrics">${cards.map(([key, label, glyph, color]) => {
    const value = data.current[key];
    const isTime = key === "review_minutes";
    return `<article class="card metric">
      <h2><span class="tile ${color}">${icon(glyph)}</span>${label}</h2>
      <div class="value"><strong>${isTime ? duration(value) : number(value)}</strong>
        ${sparkline(data.series, key, color)}</div>
      <div class="comparison">${change(value, data.previous[key], isTime, data.days)}</div>
    </article>`;
  }).join("")}</div>`;
}

function repoTable(data) {
  const rows = [...data.breakdown].sort((a, b) => b.commits - a.commits);
  const max = Math.max(1, ...rows.map(r => r.commits));
  return `<article class="card repos">
    <div class="heading"><h2>Repositories</h2>${data.repo === "all" ?
      `<span class="muted">${rows.length} total</span>` :
      `<a class="text-link" href="${viewLink("overview", "all")}">View all</a>`}</div>
    <table><thead><tr><th>Repository</th><th>Commits</th><th>Merged PRs</th><th>Review time</th></tr></thead>
    <tbody>${rows.map(r => `<tr>
      <td><a href="${viewLink("overview", r.name)}" title="Filter by ${escapeHTML(r.name)}">${icon("repo")}${escapeHTML(r.name)}</a></td>
      <td><div class="repo-count"><meter max="${max}" value="${r.commits}" aria-label="Commits"></meter>${number(r.commits)}</div></td>
      <td>${number(r.merged)}</td><td>${duration(r.review_minutes)}</td></tr>`).join("")}
    </tbody></table></article>`;
}

function overview(data) {
  const counts = data.review_bands, total = data.current.reviewed;
  const quick = total ? Math.round(100 * (counts[0] + counts[1]) / total) : null;
  const rate = data.current.deployments ? (100 * data.current.successful / data.current.deployments).toFixed(1) : null;
  let weekly = data.days === 90;
  content.innerHTML = `${metrics(data)}
    <div class="row top-row">
      <article class="card activity">
        <div class="heading"><h2>Git activity</h2>
          ${data.days > 7 ? `<div class="switch" role="group" aria-label="Git activity interval">
            <button aria-pressed="${!weekly}">Daily</button><button aria-pressed="${weekly}">Weekly</button></div>` : ""}
        </div>
        <div class="legend">
          <button aria-pressed="true" data-key="commits"><i class="dot lime"></i>Commits</button>
          <button aria-pressed="true" data-key="merged"><i class="dot violet"></i>Merged PRs</button>
        </div>
        <div class="plot" id="activity" tabindex="0" role="slider" aria-label="Git activity by date"></div>
      </article>
      <article class="card review">
        <div class="heading"><h2>Time to first review</h2>
          <a class="detail" href="${viewLink("reviews")}" aria-label="View code reviews" title="View code reviews">${icon("up")}</a>
        </div>
        ${donut(counts)}
        ${quick === null ? "" : `<div class="caption">${icon("time")}<span><b>${quick}%</b> of PRs reviewed in under 4 hours</span></div>`}
      </article>
    </div>
    <div class="row bottom-row">
      <article class="card deliveries">
        <div class="heading"><h2>Deployment trends</h2>
          <a class="detail" href="${viewLink("deployments")}" aria-label="View deployments" title="View deployments">${icon("up")}</a>
        </div>
        <div class="legend"><span><i class="dot cyan"></i>Successful</span>
          <span><i class="dot coral"></i>Failed</span>${rate === null ? "" : `<span class="rate">${rate}% success</span>`}</div>
        <div id="delivery" class="plot" tabindex="0" role="slider" aria-label="Daily deployments"></div>
      </article>
      ${repoTable(data)}
    </div>`;

  const enabled = () => $$(".legend button[aria-pressed=true]").map(button => button.dataset.key);
  const draw = () => {
    plot($("#activity"), data.series, weekly, enabled());
    plot($("#delivery"), data.series, false, ["successful", "failed"]);
  };
  $$(".switch button").forEach((button, index, buttons) => {
    button.onclick = () => {
      weekly = index === 1;
      buttons.forEach(b => b.setAttribute("aria-pressed", b === button));
      draw();
    };
  });
  $$(".legend button").forEach(button => {
    button.onclick = () => {
      const on = button.getAttribute("aria-pressed") === "true";
      if (on && enabled().length === 1) {
        for (const other of $$(".legend button")) other.setAttribute("aria-pressed", other !== button);
      } else {
        button.setAttribute("aria-pressed", !on);
      }
      draw();
    };
  });
  resize = new ResizeObserver(draw);
  resize.observe($("#activity"));
  resize.observe($("#delivery"));
}

function details(view, rows) {
  const reviews = view === "reviews";
  const choices = reviews ? ["merged", "open", "closed"] : ["success", "failed"];
  const titles = reviews ? ["Pull request", "Repository", "Author", "First review", "Wait time", "PR status"] :
    ["Deployment", "Repository", "Pull request", "Deployed", "Result"];
  content.innerHTML = `<article class="card details">
    <div class="heading">
      <h2>${reviews ? "First reviews" : "Production attempts"} <span id="count"></span></h2>
      <div class="search">
        <label>${icon("search")}<input type="search" aria-label="Search records" placeholder="${reviews ? "PR or author" : "Deployment or PR"}"></label>
        <label class="select"><select aria-label="Status"><option value="">All statuses</option>
          ${choices.map(c => `<option value="${c}">${c[0].toUpperCase() + c.slice(1)}</option>`).join("")}</select>${icon("chevron")}</label>
      </div>
    </div>
    <div class="scroll"><table><thead><tr>${titles.map(t => `<th>${t}</th>`).join("")}</tr></thead><tbody></tbody></table></div>
    <div class="pages"><span aria-live="polite"></span><button>Previous</button><button>Next</button></div>
  </article>`;
  let page = 0;
  const size = 12;
  const controls = $$(".pages button");
  function update() {
    const search = $(".search input").value.toLowerCase().trim();
    const status = $(".search select").value;
    const results = rows.filter(r => (!status || (r.state || r.status) === status) &&
      [r.title, r.repo, r.author, "#" + r.pr, r.id && "#" + r.id].filter(Boolean)
        .some(field => field.toLowerCase().includes(search)));
    const start = page * size;
    $("#count").textContent = number(results.length);
    $("tbody").innerHTML = results.slice(start, start + size).map(row => {
      const title = `<span class="muted">#${row.pr}</span> ${escapeHTML(row.title)}`;
      const stamp = dateText(row.event_at) + ", " + row.event_at.slice(11, 16);
      const state = escapeHTML(row.state || row.status);
      const cols = reviews ? [title, escapeHTML(row.repo), escapeHTML(row.author), stamp, duration(row.minutes)] :
        ["#" + row.id, escapeHTML(row.repo), title, stamp];
      return `<tr>${cols.map((col, i) => `<td data-label="${titles[i]}">${col}</td>`).join("")}
        <td data-label="${titles.at(-1)}"><span class="badge ${state}">${state}</span></td></tr>`;
    }).join("") || `<tr><td class="empty" colspan="${titles.length}">No records match these filters.</td></tr>`;
    $(".pages span").textContent = results.length ?
      `${start + 1}–${Math.min(results.length, start + size)} of ${number(results.length)}` : "0 results";
    controls[0].disabled = page === 0;
    controls[1].disabled = start + size >= results.length;
  }
  controls.forEach((button, i) => {
    button.onclick = () => { page += i ? 1 : -1; update(); };
  });
  $(".search input").oninput = $(".search select").onchange = () => { page = 0; update(); };
  update();
}

async function load() {
  request?.abort();
  request = new AbortController();
  const { signal } = request;
  const params = new URLSearchParams(location.search);
  const view = Object.hasOwn(pages, params.get("view")) ? params.get("view") : "overview";
  const days = params.get("days") || "30", repo = params.get("repo") || "all";
  const filters = new URLSearchParams({ days, repo });
  $("h1").textContent = pages[view];
  document.title = pages[view] + " · DevPulse AI";
  content.setAttribute("aria-busy", "true");
  $("#export").removeAttribute("href");
  try {
    const response = await fetch(`/api/${view}?${filters}`, { signal });
    if (!response.ok) throw new Error(response.status === 400 ? "Unsupported filters." : "Report unavailable.");
    const data = await response.json();
    if (signal.aborted) return;
    resize?.disconnect();
    $("#repo").replaceChildren(new Option("All repositories", "all"),
      ...data.repositories.map(r => new Option(r.name, r.name)));
    $("#repo").value = data.repo;
    $("#days").value = String(data.days);
    $("#range").textContent = dateText(data.start, data.start.slice(0, 4) !== data.end.slice(0, 4)) +
      " – " + dateText(data.end, true) + "  ·  UTC";
    $("#export").href = "/api/overview.csv?" + filters;
    $("#open-git").href = "/?view=git&days=" + data.days;
    $("#open-insights").href = "/?view=insights&days=" + data.days;
    $("#open-chat").href = viewLink("chat");
    for (const a of $$("nav a[data-view]")) {
      a.href = viewLink(a.dataset.view);
      if (view === a.dataset.view) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    }
    if (view === "overview") overview(data);
    else details(view, data.rows);
  } catch (error) {
    if (signal.aborted) return;
    resize?.disconnect();
    $("#range").textContent = "Unable to load the selected report";
    content.innerHTML = `<div class="card empty" role="alert">${escapeHTML(error.message)}
      <button id="retry">Retry</button> <a class="text-link" href="/">Reset filters</a></div>`;
    $("#retry").onclick = load;
  } finally {
    if (!signal.aborted) content.setAttribute("aria-busy", "false");
  }
}
watchDevelopment();
const mode = new URLSearchParams(location.search).get("view");
const section = new URLSearchParams(location.search).get("tab") || "overview";
const localGit = mode === "git" || mode === "insights";
const dataset = document.createElement("select");
dataset.id = "dataset";
dataset.setAttribute("aria-label","Dashboard data source");
dataset.append(new Option("GitHub","github"),new Option("Synthetic","sample"),new Option("Local Git","git"));
dataset.value = mode==="github" ? "github" : localGit ? "git" : "sample";
$(".utilities").prepend(dataset);
dataset.onchange = () => {
  const page = mode === "github" ? section : mode || "overview";
  if (dataset.value === "github") location.assign("/?view=github&tab="+encodeURIComponent(page));
  else if (dataset.value === "git") location.assign("/?view="+(page==="insights"?"insights":"git"));
  else location.assign("/?view="+(["reviews","deployments","chat","ml"].includes(page)?page:"overview"));
};
if (mode === "github") {
  import("./github.js").then(({startGithub}) => startGithub(escapeHTML)).catch(() => {
    content.removeAttribute("aria-busy");
    content.textContent = "Unable to start GitHub dashboard. Check the VS Code task and reload.";
  });
} else if (mode === "chat") {
  import("./chat.js").then(({startChat}) => startChat({safe: escapeHTML, icon})).catch(() => {
    content.removeAttribute("aria-busy");
    content.textContent = "Unable to start Ask DevPulse. Reload the page to retry.";
  });
} else if (mode === "ml") {
  import("./ml.js").then(({startML}) => startML({safe: escapeHTML, icon})).catch(() => {
    content.removeAttribute("aria-busy");
    content.textContent = "Unable to start the ML dashboard. Reload this page to retry.";
  });
} else if (mode === "git" || mode === "insights") {
  startLive({ metrics, escapeHTML, icon, insights: mode === "insights" });
} else {
  load();
}
