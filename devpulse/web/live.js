import { dateText, number, plot } from "./charts.js";
import { insightView } from "./insights.js";

const $ = selector => document.querySelector(selector);

export async function watchDevelopment() {
  let version;
  async function check() {
    try {
      const response = await fetch("/api/version");
      if (!response.ok) return;
      const current = await response.json();
      if (!current.watch) return;
      if (version && version !== current.version) return location.reload();
      version = current.version;
    } catch {
      // The development supervisor may be replacing the server.
    }
    setTimeout(check, 1200);
  }
  await check();
}

export function startLive({ metrics, escapeHTML: safe, icon, insights }) {
  document.body.classList.add("live");
  document.title = (insights ? "Insights" : "Live Git") + " · DevPulse AI";
  $("h1").textContent = insights ? "Engineering insights" : "Live Git activity";
  $(insights ? "#open-insights" : "#open-git").setAttribute("aria-current", "page");
  $("nav a[data-view=overview]").innerHTML = icon("database") + "Sample dashboard";
  $("#about").innerHTML = icon("repo") + "Local Git";
  $("#about").title = "About live Git metrics";
  $("#about").onclick = () => $("#git-info").showModal();
  $("#repo-filter").remove();
  const days = $("#days"), content = $("#content");
  content.insertAdjacentHTML("beforebegin", `<div class="sync">
    <div><i class="dot"></i><strong id="source">Connecting…</strong>
    <span id="sync-time" role="status"></span></div>
    <button id="refresh">Refresh now</button></div>`);
  const refresh = $("#refresh"), status = $("#sync-time");
  const formatChange = row => `<span class="good">+${number(row.additions)}</span> <span class="bad">−${number(row.deletions)}</span>`;
  let controller, timer, lastKey, observer, churn = false, synced;
  const panel = insightView({safe, icon, sync});

  const cards = [
    ["commits", "Commits", "commits", "lime"],
    ["additions", "Lines added", "up", "cyan"],
    ["deletions", "Lines deleted", "down", "coral"],
    ["contributors", "Contributors", "repo", "violet"],
  ];

  function ranking(title, rows, key) {
    const peak = Math.max(1, ...rows.map(r => r.commits));
    return `<article class="card ranking"><div class="heading"><h2>${title}</h2>
      <span class="muted">Commits</span></div><div class="rank-list">${rows.map(r =>
      `<div class="rank-item">
        <div>${key === "path" ? panel.fileButton(r.path) : `<strong>${safe(r[key])}</strong>`}<b>${number(r.commits)}</b></div>
        <meter aria-label="Commits" max="${peak}" value="${r.commits}"></meter>
        <div>${key === "name" ? `<code>${r.tip}</code><span>${dateText(r.tip_date,true)}</span>` :
          `<span>${formatChange(r)}</span>`}</div>
      </div>`).join("") || '<p class="empty">No activity in this period.</p>'}</div></article>`;
  }

  function render(data) {
    observer?.disconnect();
    content.innerHTML = `${metrics(data, cards)}
      <div class="row top-row">
        <article class="card activity">
          <div class="heading"><h2>Daily activity</h2><div class="switch">
            <button id="count-mode">Commits</button><button id="line-mode">Churn</button></div></div>
          <div class="legend"></div>
          <div id="activity" class="plot" tabindex="0" role="slider" aria-label="Daily Git activity"></div>
        </article>
        ${ranking("File hotspots", data.hotspots, "path")}
      </div>
      <div class="row top-row">
        <article class="card recent">
          <div class="heading"><h2>Recent commits</h2><span class="muted">UTC</span></div>
          <div class="recent-list">${data.recent.map(r => `<div class="commit">
            <div><strong>${safe(r.subject || "Untitled commit")}</strong><span>${formatChange(r)}</span></div>
            <p><code>${r.oid.slice(0,9)}</code> · ${safe(r.author)} · ${dateText(r.stamp)}, ${r.stamp.slice(11,16)} · ${r.files} ${r.files === 1 ? "file" : "files"}</p>
          </div>`).join("") || '<p class="empty">No commits in this period. New commits appear here automatically.</p>'}</div>
        </article>
        <div class="git-side">${ranking("Contributors", data.authors, "author")}
          ${ranking("Local branches", data.branches, "name")}</div>
      </div>`;
    panel.bindFiles(data.days);
    const chart = $("#activity");
    const draw = () => {
      $("#count-mode").setAttribute("aria-pressed", !churn);
      $("#line-mode").setAttribute("aria-pressed", churn);
      $(".legend").innerHTML = churn ?
        '<span><i class="dot lime"></i>Added</span><span><i class="dot coral"></i>Deleted</span>' :
        '<span><i class="dot lime"></i>Commits across local branches</span>';
      plot(chart, data.series, false, churn ? ["additions", "deletions"] : ["commits"]);
    };
    $("#count-mode").onclick = () => { churn = false; draw(); };
    $("#line-mode").onclick = () => { churn = true; draw(); };
    observer = new ResizeObserver(draw);
    observer.observe(chart);
  }

  async function sync() {
    clearTimeout(timer);
    controller?.abort();
    controller = new AbortController();
    const { signal } = controller;
    refresh.disabled = true;
    try {
      const response = await fetch((insights ? "/api/insights" : "/api/git") + "?days=" + days.value, { signal });
      const data = await response.json();
      if (signal.aborted) return;
      if (!response.ok) throw new Error(data.error);
      $("#rules")?.removeAttribute("disabled");
      const key = JSON.stringify([data.generation, data.days, data.end, data.repo, data.branch,
        data.branches, data.alerts, data.insights?.rules, data.insights_error]);
      if (key !== lastKey) {
        if (insights) panel.render(data);
        else render(data);
      }
      lastKey = key;
      $("#source").textContent = data.repo + "  /  " + data.branch;
      $("#range").textContent = dateText(data.start, true) + " – " + dateText(data.end, true) + "  ·  UTC";
      synced = data.synced.slice(11,19) + " UTC";
      status.textContent = "Synced " + synced + " · Every 10s";
      $(".sync").classList.remove("offline");
      $("#export").href = "/api/git.csv?days=" + data.days;
    } catch (error) {
      if (signal.aborted) return;
      $(".sync").classList.add("offline");
      $("#source").textContent = insights ? "Insights unavailable" : "Disconnected";
      status.textContent = (synced ? "Last sync " + synced + " · " : "") + "Retrying in 10s";
      $("#range").textContent = "Live data unavailable";
      $("#export").removeAttribute("href");
      $("#rules")?.setAttribute("disabled", "");
      observer?.disconnect();
      lastKey = null;
      content.innerHTML = `<article class="card" role="alert">${safe(error.message)}</article>`;
    } finally {
      if (!signal.aborted) {
        refresh.disabled = false;
        content.setAttribute("aria-busy", "false");
        timer = setTimeout(sync, 10000);
      }
    }
  }

  function resetWindow() {
    const value = new URLSearchParams(location.search).get("days");
    days.value = ["7","14","30","90"].includes(value) ? value : "30";
    $("nav a[data-view=overview]").href = "/?days=" + days.value;
    $("#open-git").href = "/?view=git&days=" + days.value;
    $("#open-insights").href = "/?view=insights&days=" + days.value;
    $("#export").removeAttribute("href");
    content.setAttribute("aria-busy", "true");
    sync();
  }
  days.onchange = () => {
    history.pushState(null, "", "/?view=" + (insights ? "insights" : "git") + "&days=" + days.value);
    resetWindow();
  };
  window.onpopstate = resetWindow;
  refresh.onclick = sync;
  resetWindow();
}
