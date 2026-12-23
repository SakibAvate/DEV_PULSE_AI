import { dateText, number } from "./charts.js";

const $ = selector => document.querySelector(selector);
const labels = { additions: "added", deletions: "deleted", files: "changed",
                 commits: "commits", churn: "lines of churn" };

function explanation(check) {
  if ("limit" in check) {
    const unit = check.metric === "files" ? "files" : "lines";
    return `This commit ${labels[check.metric]} ${number(check.value)} ${unit}, above the limit of ${number(check.limit)}.`;
  }
  const observed = `${number(check.value)} ${labels[check.metric]}`;
  return `${observed} reached the trigger of ${number(check.required)}. The prior ${check.days} days
    averaged ${(check.total / check.days).toFixed(2)} per day. The rule requires more than
    ${check.multiplier}× that average and at least ${number(check.minimum)}.`;
}

export function insightView({safe, icon, sync}) {
  const dialog = $("#evidence"), body = $("#evidence-body");
  let mode = "open", current, pending = false, dialogRequest;

  function show(title, html) {
    $("#evidence-title").textContent = title;
    body.innerHTML = html;
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop = 0;
  }

  function commits(rows) {
    return rows.map(r => `<div class="proof">
      <strong>${safe(r.subject || "Untitled commit")}</strong>
      <p>${safe(r.author)} · ${dateText(r.stamp, true)} ${r.stamp.slice(11,16)} UTC</p>
      <p><span class="good">+${number(r.additions)}</span> <span class="bad">−${number(r.deletions)}</span>
      ${r.files === undefined ? " in this file" : ` · ${number(r.files)} files`}</p>
      <code>${safe(r.oid)}</code></div>`).join("") || "<p>No commits in this period.</p>";
  }

  async function evidence(title, url, render) {
    dialogRequest?.abort();
    dialogRequest = new AbortController();
    const {signal} = dialogRequest;
    show(title, "<p>Loading evidence…</p>");
    try {
      const response = await fetch(url, {signal});
      const data = await response.json();
      if (signal.aborted) return;
      if (!response.ok) throw new Error(data.error);
      show(title, render(data));
    } catch (error) {
      if (!signal.aborted) show(title, `<p role="alert">${safe(error.message)}</p>`);
    }
  }
  dialog.onclose = () => dialogRequest?.abort();

  function fileButton(path) {
    return `<button class="file-proof" data-file="${safe(path)}">${safe(path)} ${icon("up")}</button>`;
  }
  function bindFiles(days) {
    for (const button of document.querySelectorAll("[data-file]")) {
      const path = button.dataset.file;
      button.onclick = () => evidence(path, "/api/file?" + new URLSearchParams({path, days}),
        rows => `<p>${number(rows.length)} commits in the last ${days} days. Line counts are for this path.</p>${commits(rows)}`);
    }
  }

  function showRules() {
    const {large_change: size, daily_spike: spike, inactive_branch_days: idle} = current.insights.rules;
    show("Alert rules", `<p>Edit <code>rules.json</code> in the project folder. Saved changes apply on the next sync.</p>
      <h3>Large changes · ${size.enabled ? "On" : "Off"}</h3>
      <p>Flag a commit if it exceeds any limit. The limits are ${number(size.additions)} added lines,
      ${number(size.deletions)} deleted lines or ${number(size.files)} files.</p>
      <h3>Daily spikes · ${spike.enabled ? "On" : "Off"}</h3>
      <p>Compare each completed UTC day with the preceding ${spike.baseline_days} days, including days with no commits.
      At least ${spike.minimum_active_days} baseline days must have commits.</p>
      <p>Flag counts above ${spike.multiplier}× the daily mean when they reach at least ${spike.minimum_commits} commits
      or ${number(spike.minimum_churn)} lines of churn, respectively. Churn is additions plus deletions.</p>
      <h3>Branch activity</h3><p>Mark branches inactive after ${idle} days since their tip commit.
      Counts include shared ancestors. Each commit counts once in repository totals.</p>
      <p>History retains findings after they stop matching. Acknowledging or dismissing an alert moves it to history. You can reopen it there.</p>`);
  }

  function showAlert(id) {
    evidence("Alert evidence", "/api/alerts?id=" + id, data => {
      const baseline = data.baseline ? `<details><summary>Baseline · ${data.baseline.length} complete days</summary>
        <table><thead><tr><th>UTC date</th><th>Commits</th><th>Churn</th></tr></thead>
        <tbody>${data.baseline.map(r => `<tr><td>${r.date}</td><td>${number(r.commits)}</td><td>${number(r.churn)}</td></tr>`).join("")}</tbody></table></details>` : "";
      return `<p>${dateText(data.day, true)} · UTC</p>${data.checks.map(c => `<p>${explanation(c)}</p>`).join("")}
        ${baseline}<h3>Supporting commits</h3>${commits(data.evidence)}`;
    });
  }

  async function review(id, state) {
    if (pending) return;
    pending = true;
    const feedback = $("#review-feedback");
    try {
      const response = await fetch("/api/alerts", {
        method:"POST", headers:{"Content-Type":"application/json","X-DevPulse":"review"},
        body:JSON.stringify({id,state}),
      });
      if (!response.ok) throw new Error("Review could not be saved. Please retry.");
      await sync();
    } catch (error) {
      feedback.textContent = error.message;
    } finally { pending = false; }
  }

  function feed() {
    const open = current.alerts.filter(a => a.active && a.state === "open" && a.day >= current.start);
    const rows = mode === "open" ? open : current.alerts;
    $("#alerts").innerHTML = `<div class="heading"><h2>Alerts</h2>
      <div class="switch"><button data-mode="open" aria-pressed="${mode === "open"}">Open (${open.length})</button>
      <button data-mode="history" aria-pressed="${mode === "history"}">History</button></div></div>
      <p class="note">${mode === "open" ? `Matching rules in the last ${current.days} days` : "All recorded alerts for this repository"}</p>
      <div id="review-feedback" role="status"></div>
      <div class="feed">${rows.map(a => `<section class="finding">
        <div class="label-row"><span class="${a.kind === "large_change" ? "gold" : "violet"}">${a.kind === "large_change" ? "Large change" : "Daily spike"}</span>
          <span>${dateText(a.day,true)}</span>${mode === "history" ? `<span>${a.state}${a.active ? "" : " · no longer matches"}</span>` : ""}</div>
        <h3>${a.kind === "large_change" ? safe(a.subject || "Untitled commit") : "Unusual activity across local branches"}</h3>
        ${mode === "history" ? `<p class="note">Recorded ${dateText(a.detected,true)} at ${a.detected.slice(11,16)} UTC${a.changed ? " · Updated " + dateText(a.changed,true) + " at " + a.changed.slice(11,16) + " UTC" : ""}</p>` : ""}
        ${a.checks.map(c => `<p>${explanation(c)}</p>`).join("")}
        <div class="actions"><button data-proof="${a.id}">View evidence ${icon("up")}</button>
          ${a.state === "open" ? `<button data-id="${a.id}" data-state="acknowledged">Acknowledge</button>
          <button data-id="${a.id}" data-state="dismissed">Dismiss</button>` :
          `<button data-id="${a.id}" data-state="open">Reopen</button>`}</div></section>`).join("") ||
        `<p class="empty">${mode === "open" ? "No open alerts in this period." : "No alerts recorded yet."}</p>`}</div>`;
    $("#alerts").onclick = e => {
      const button = e.target.closest("button");
      if (!button) return;
      const d = button.dataset;
      if (d.mode) { mode = d.mode; feed(); }
      if (d.proof) showAlert(d.proof);
      if (d.state) review(Number(d.id), d.state);
    };
  }

  function trends({weeks, coverage:c, rules}) {
    const [now, prior] = weeks;
    const peak = key => Math.max(1, ...weeks.map(w => w[key]));
    const activity = weeks.map((w,i) => `<button class="week" data-week="${i}">
      <span>${dateText(w.start)} – ${dateText(w.end)}</span>
      <span>${number(w.commits)}<meter max="${peak("commits")}" value="${w.commits}"></meter></span>
      <span>${number(w.churn)}<meter max="${peak("churn")}" value="${w.churn}"></meter></span></button>`).join("");
    return `<div class="heading"><h2>Weekly trends</h2></div>
      <p class="note">Completed weeks · Monday to Sunday, UTC</p>
      ${prior ? `<p>Weekly commits went from <b>${number(prior.commits)}</b> to <b>${number(now.commits)}</b>.
        Churn went from <b>${number(prior.churn)}</b> to <b>${number(now.churn)}</b> lines.</p>` :
        '<h3>Insufficient history</h3><p>Comparisons need two complete weeks of Git history.</p>'}
      ${now ? `<div class="week note"><span>Week</span><span>Commits</span><span>Churn</span></div>${activity}` : ""}
      <div class="coverage"><h3>Daily spike detection</h3>
        <p>${!rules.daily_spike.enabled ? "Disabled in rules.json" : c.ready ? "Baseline ready" : "Insufficient history"} · ${c.complete_days} complete days available</p>
        <meter aria-label="History coverage" value="${Math.min(c.complete_days,c.baseline_days+1)}" max="${c.baseline_days+1}"></meter>
        <p class="note">To assess yesterday, DevPulse needs ${c.baseline_days} prior days with commits on at least ${c.required_active_days} of them. It found ${c.active_days} active days.</p>
        ${!prior ? `<div class="coverage-current"><h3>Last ${current.days} days</h3>
          <p>${number(current.current.commits)} commits · ${number(current.current.additions + current.current.deletions)} lines of churn</p>
          <div class="line-share"><span class="good">+${number(current.current.additions)} added</span>
          <span class="bad">−${number(current.current.deletions)} deleted</span></div>
          ${current.current.additions + current.current.deletions ? `<meter aria-label="Lines added out of total churn" value="${current.current.additions}" max="${current.current.additions + current.current.deletions}"></meter>` : ""}</div>` : ""}
      </div>`;
  }

  function render(data) {
    current = data;
    const idle = data.insights.rules.inactive_branch_days;
    $("#content").innerHTML = `<div class="row top-row insights">
      <article id="alerts" class="card"></article>
      <article class="card weekly">${trends(data.insights)}</article>
      <article class="card"><div class="heading"><h2>File hotspots</h2><span class="muted">Last ${data.days} days</span></div>
        <p class="note">Most frequent changes first, then total lines added and deleted.</p>
        <div class="breakdown">${data.hotspots.map(h => `<div class="spot">${fileButton(h.path)}
          <span>${number(h.commits)} ${h.commits === 1 ? "commit" : "commits"}</span><span>${number(h.additions + h.deletions)} lines</span></div>`).join("") || "<p>No file changes.</p>"}</div>
      </article>
      <article class="card"><div class="heading"><h2>Branch activity</h2></div>
        <p class="note">Inactive after ${idle} days · Shared commits count on each branch.</p>
        <div class="breakdown">${data.branches.map(b => `<div class="branch-row"><div><strong>${safe(b.name)}</strong>
          <span class="${b.age >= idle ? "gold" : "good"}">${b.age >= idle ? "Inactive" : "Active"}</span></div>
          <p class="note">${number(b.commits)} commits in ${data.days} days · Tip ${b.tip} · ${dateText(b.tip_date,true)}</p></div>`).join("") || "<p>No branches yet.</p>"}</div>
      </article></div>`;
    feed();
    bindFiles(data.days);
    for (const button of document.querySelectorAll("[data-week]")) {
      const week = data.insights.weeks[button.dataset.week];
      button.onclick = () => show("Week of " + dateText(week.start,true),
        `<p>${number(week.commits)} commits · ${number(week.churn)} lines added and deleted</p>${commits(week.evidence)}`);
    }
    if (!$("#rules")) {
      $("#export").insertAdjacentHTML("beforebegin", '<button id="rules">Rules</button>');
      $("#rules").onclick = showRules;
    }
    $("#export").title = "Export daily Git totals for the selected range";
  }
  return {fileButton, bindFiles, render};
}
