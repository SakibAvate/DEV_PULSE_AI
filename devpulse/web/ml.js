import {dateText, number, plot, sparkline} from "./charts.js";

const $ = selector => document.querySelector(selector);
const all = selector => [...document.querySelectorAll(selector)];
const targets = {
  commits: ["Commits", "commits", "lime"], additions: ["Lines added", "up", "cyan"],
  deletions: ["Lines deleted", "down", "coral"], churn: ["Code churn", "pulse", "violet"],
};
const names = {ridge: "Ridge v1", ridge_v2: "Ridge v2", forest: "Random Forest"};
const labels = {original: "Unmodified", burst: "Commit burst", large_diff: "Large diff", quiet: "Inactivity"};
const pages = {predictions: "Predictions", performance: "Model performance", readiness: "Live Git readiness"};
const pct = value => (100 * value).toFixed(1) + "%";
const fmt = value => number(Math.round(value));
const dateOffset = (iso, delta) => dateText(new Date(Date.parse(iso) + delta * 86400000));
const param = (params, key, values) => Object.hasOwn(values, params.get(key)) ? params.get(key) : Object.keys(values)[0];

export function startML({safe, icon}) {
  const content = $("#content"), repo = $("#repo"), download = $("#export");
  const query = new URLSearchParams(location.search);
  let tab = param(query, "tab", pages), metric = param(query, "metric", targets);
  let model = param(query, "model", names), selected = query.get("repo") || "core-api";
  let data, observer, controller, downloadUrl;
  document.body.classList.add("ml");
  document.title = "ML dashboard · DevPulse AI";
  $("h1").textContent = "ML dashboard";
  $("#open-ml").setAttribute("aria-current", "page");
  $("#days").parentElement.remove();
  download.title = "Export all three seven-day forecasts";
  download.ariaLabel = download.title;
  $("#about").title = "About the synthetic ML preview";
  $("#about").onclick = () => explain("About this dashboard",
    `<p>Five saved models use a fixed synthetic Git snapshot. The forecast starts after its final complete day. Live Git readiness reads your selected local repository separately.</p>
    <p>Historical scores describe the synthetic test period. They cannot establish performance on a real team. Switching repositories or refreshing this page never trains a model.</p>`);
  content.insertAdjacentHTML("beforebegin", `<div class="ml-tabs" aria-label="ML sections" role="group">
    ${Object.entries(pages).map(([key, name]) => `<button data-tab="${key}">${name}</button>`).join("")}
  </div>`);
  for (const button of all("[data-tab]")) button.onclick = () => { tab = button.dataset.tab; load(); };
  repo.onchange = () => { selected = repo.value; load(); };
  window.onpopstate = () => location.reload();

  function explain(title, html) {
    $("#evidence-title").textContent = title;
    $("#evidence-body").innerHTML = html;
    $("#evidence").showModal();
  }

  function url() {
    history.replaceState(null, "", "/?" + new URLSearchParams({view:"ml", tab, repo:selected, model, metric}));
  }

  function exportCSV() {
    const lines = [["repository","synthetic","from","through","target","previous_week",...Object.values(names)]];
    for (const [key, m] of Object.entries(data.metrics))
      lines.push([data.repo,true,data.start,data.end,key,m.previous,...Object.keys(names).map(id => m.models[id].next)]);
    if (downloadUrl) URL.revokeObjectURL(downloadUrl);
    downloadUrl = URL.createObjectURL(new Blob([lines.map(line => line.join(",")).join("\r\n")], {type:"text/csv"}));
    download.href = downloadUrl;
    download.download = `devpulse-forecast-${data.repo}-${data.start}.csv`;
  }

  function metricCards() {
    return `<div class="metrics">${Object.entries(targets).map(([key, [title, glyph, color]]) => {
      const m = data.metrics[key], prediction = m.models[model], delta = Math.round(prediction.next) - m.previous;
      return `<button class="card metric" data-metric="${key}" aria-pressed="${key === metric}">
        <span class="ml-label"><span class="tile ${color}">${icon(glyph)}</span>${title}</span>
        <span class="value"><strong>${fmt(prediction.next)}</strong>
        ${sparkline(prediction.series.map(n => ({[key]:n})), key, color)}</span>
        <span class="comparison"><span class="change ${delta < 0 ? "gold" : "cyan"}">${delta > 0 ? "+" : ""}${number(delta)}</span>
        <small>vs. prior 7 days</small></span></button>`;
    }).join("")}</div>`;
  }

  function forecasts() {
    observer?.disconnect();
    const target = data.metrics[metric], current = target.models[model];
    const title = targets[metric][0];
    $("#ml-forecasts").innerHTML = metricCards() + `<div class="row ml-chart-row">
      <article class="card">
        <div class="heading"><h2>${title} · Forecast vs. actual</h2><span class="muted">7-day totals</span></div>
        <div class="legend"><span><i class="dot lime"></i>Actual</span><span><i class="dot violet"></i>${names[model]}</span></div>
        <div id="ml-chart" class="plot" role="slider" tabindex="0" aria-label="${title} by week ending date"></div>
        <p class="ml-note">Dates show the end of each historical forecast week. Adjacent weeks overlap.</p>
      </article>
      <article class="card ml-compare">
        <div class="heading"><h2>Compare forecasts</h2><button class="detail" id="ml-more" title="Model performance" aria-label="View model performance">${icon("arrow")}</button></div>
        <div class="ml-model-row ml-head"><span>${title}</span><span>Next 7d</span><span title="Mean absolute error">Test MAE</span></div>
        ${Object.entries(names).map(([id, label]) => `<button data-model="${id}" aria-pressed="${id === model}" class="ml-model-row">
          <span><i></i>${label}</span><b>${fmt(target.models[id].next)}</b><span>${number(+target.models[id].mae.toFixed(2))}</span>
        </button>`).join("")}
        <p class="ml-note">Select a model to update all estimates. Lower mean absolute error (MAE) is better across the ${data.dates.length} test weeks.</p>
      </article>
    </div>`;
    for (const button of all("[data-model], [data-metric]")) button.onclick = () => {
      model = button.dataset.model || model;
      metric = button.dataset.metric || metric;
      const focus = button.dataset.model ? "data-model" : "data-metric";
      url(); forecasts();
      $(`[${focus}][aria-pressed=true]`).focus({preventScroll:true});
    };
    $("#ml-more").onclick = () => { tab = "performance"; load(); };
    const chart = $("#ml-chart");
    const series = data.dates.map((date,i) => ({date,observed:target.actual[i],estimate:+current.series[i].toFixed(1)}));
    const draw = () => plot(chart,series,false,["observed","estimate"]);
    observer = new ResizeObserver(draw);
    observer.observe(chart);
    $("#selected-model").textContent = names[model];
  }

  function files() {
    let expanded = false;
    function draw() {
      const text = $("#ml-search").value.toLowerCase().trim();
      const filtered = data.files.filter(f => f.path.toLowerCase().includes(text));
      const list = expanded ? filtered : filtered.slice(0, 6);
      $("#ml-files").innerHTML = list.map(file => `<button class="ml-file" data-file="${data.files.indexOf(file)}">
        <span>${safe(file.path)}</span><span class="ml-heat" aria-hidden="true">${file.history.map((n,i) =>
          `<i class="heat${Math.min(4,n)}" title="${dateOffset(data.snapshot,i-13)} · ${n} touches"></i>`).join("")}</span>
        <b>${pct(file.probability)}</b></button>`).join("") || '<p class="empty">No matching paths.</p>';
      $("#ml-expand").hidden = filtered.length <= 6;
      $("#ml-expand").textContent = expanded ? "Show top 6" : `Show all ${filtered.length} files`;
      for (const button of all("[data-file]")) button.onclick = () => {
        const f = data.files[button.dataset.file];
        explain(f.path, `<p>Rank ${+button.dataset.file+1} of ${data.files.length} · ${pct(f.probability)} change score for ${dateText(data.start)} – ${dateText(data.end)}.</p>
          <p>${f.touches_30d} touches by ${f.authors_30d} contributors over 30 days. ${number(f.churn_7d)} lines of churn over 7 days. Last changed ${dateOffset(data.snapshot,-f.days_since_change)}.</p>
          <p>The score ranks previously seen synthetic files. It has not been calibrated on live repositories.</p>`);
      };
    }
    $("#ml-expand").onclick = () => {expanded = !expanded; draw();};
    $("#ml-search").oninput = () => {expanded = false; draw();};
    draw();
  }

  function anomalies() {
    const choice = $("#ml-case").value;
    const list = data.anomalies.filter(r => choice === "alerts" ? r.flagged : choice === "injected" ? r.scenario !== "original" : r.scenario === "original")
      .sort((a,b) => b.score-a.score);
    $("#ml-cases").innerHTML = list.map(r => `<button class="ml-case" data-case="${data.anomalies.indexOf(r)}">
      <span>${dateText(r.day)}</span><span>${labels[r.scenario]}</span>
      <span class="${r.flagged ? "gold" : "muted"}">${r.score.toFixed(3)} ${icon("arrow")}</span></button>`).join("") ||
      '<p class="empty">No matching days.</p>';
    for (const button of all("[data-case]")) button.onclick = () => {
      const r = data.anomalies[button.dataset.case];
      explain(labels[r.scenario] + " · " + dateText(r.day,true), `<p>${r.flagged ? "Flagged" : "No alert"} · Isolation score ${r.score.toFixed(4)} · Threshold ${data.threshold.toFixed(4)}</p>
        <p>${r.commits} commits by ${r.contributors} contributors. ${number(r.churn)} lines changed.</p>
        <p>Prior 30-day averages for ${safe(data.repo)} were ${r.commits_mean_30d.toFixed(1)} commits and ${fmt(r.churn_mean_30d)} lines per day.</p>
        <p>${r.scenario === "original" ? "This unmodified day is a control." : "This case is a simulated variation of the original day."} Scores measure how unusual activity looks, independent of severity.</p>`);
    };
  }

  function predictions() {
    content.innerHTML = `<div class="ml-section"><h2>Next 7 days <span>· <span id="selected-model"></span></span></h2>
      <span>${dateText(data.start)} – ${dateText(data.end,true)} UTC</span></div>
      <div id="ml-forecasts"></div><div class="row ml-lower">
      <article class="card"><div class="heading"><h2>File-change heatmap</h2>
        <input id="ml-search" type="search" placeholder="Find file…" aria-label="Find file"></div>
        <p class="ml-note">Darker to brighter cells show 14 days of touches. Scores rank the next 7 days.</p>
        <div class="ml-file ml-head"><span>File</span><span>${dateOffset(data.snapshot,-13)} – ${dateText(data.snapshot)}</span><span>Score</span></div>
        <div id="ml-files"></div><button id="ml-expand" class="text-link"></button></article>
      <article class="card"><div class="heading"><h2>Anomaly review</h2>
        <select id="ml-case" aria-label="Anomaly cases"><option value="alerts">Flagged</option><option value="injected">Injected cases</option><option value="original">Unmodified days</option></select></div>
        <p class="ml-note">Synthetic test · ${data.detection.tp} detected, ${data.detection.fn} missed, ${data.detection.fp} false alarms.</p>
        <div class="ml-case ml-head"><span>Date</span><span>Scenario</span><span>Score</span></div>
        <div id="ml-cases"></div><p class="ml-note">Isolation Forest · Alert above ${data.threshold.toFixed(4)}</p></article>
      </div>`;
    forecasts(); files(); anomalies();
    $("#ml-case").onchange = anomalies;
  }

  function table(headers, rows) {
    return `<div class="scroll"><table><thead><tr>${headers.map(h=>`<th>${h}</th>`).join("")}</tr></thead>
    <tbody>${rows.map(row=>`<tr>${row.map(v=>`<td>${safe(v)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  }

  function performance() {
    const d = data.detection, f = data.ranking;
    content.innerHTML = `<article class="card"><h2>Seven-day forecast errors · ${safe(data.repo)}</h2>
      <p class="ml-note">25 overlapping test weeks ending ${dateText(data.dates[0])} – ${dateText(data.snapshot,true)}. Lower errors are better. Negative R² means more squared error than using the observed period mean.</p>
      ${table(["Target","Model","MAE","RMSE","R²","WAPE"], Object.entries(targets).flatMap(([key,[label]]) =>
        Object.entries(names).map(([id,name]) => {
          const m = data.metrics[key].models[id];
          return [label, name, m.mae.toFixed(2), m.rmse.toFixed(2), m.r2?.toFixed(3) ?? "—", m.wape_pct.toFixed(1)+"%"];
        })))}</article>
      <div class="row ml-lower">${[
        ["Isolation Forest", [["Precision",pct(d.precision)],["Recall",pct(d.recall)],["F1",pct(d.f1)],["False alarm rate",pct(d.false_positive_rate)]],
        "The test uses large injected changes. Across all repositories, recall fell to 47% on milder variations."],
        ["Random Forest Classifier", [["Accuracy",pct(f.accuracy)],["Precision",pct(f.precision)],["Recall",pct(f.recall)],["F1",pct(f.f1)],["ROC-AUC",f.roc_auc.toFixed(3)],["Top-five precision",pct(f.p_at_5)]],
        "Ranks known files. The historical weekly rule was more accurate across all files in the pooled test."],
      ].map(([name,stats,note])=>`<article class="card"><h2>${name}</h2><div class="ml-stats">${stats.map(([label,value])=>`<div>${label}<b>${value}</b></div>`).join("")}</div><p class="ml-note">${note}</p></article>`).join("")}</div>
      <article class="card"><h2>Model status</h2><p class="ml-note">All five models use synthetic data. Training dates and sizes differ. Replaying models leaves their parameters unchanged.</p>
      ${table(["Model","Training rows","Inputs","Trained through","Status"],Object.values(data.models).map(m=>[m.name,number(m.samples),m.features,m.through,"Loaded"]))}</article>`;
  }

  function coverage(live) {
    const entries = [["history","Forecasts","days of history"],["active","Anomaly detection","active days"],["commits","File changes","commits"]];
    content.innerHTML = `<div class="ml-section"><h2>${safe(live.repo)} · ${safe(live.branch)}</h2><button class="text-link" id="ml-refresh">Refresh now</button></div>
      <div class="ml-readiness">${entries.map(([key,title,unit]) => {
        const ok = live[key] >= live.minimum[key];
        return `<article class="card"><h2>${title}</h2><strong>${number(live[key])} <small>/ ${live.minimum[key]} ${unit}</small></strong>
          <progress max="${live.minimum[key]}" value="${Math.min(live[key],live.minimum[key])}" aria-label="${title}"></progress>
          <span class="${ok ? "good" : "gold"}">${ok ? "Minimum met" : "More history needed"}</span></article>`;
      }).join("")}</div>
      <article class="card"><h2>Local Git coverage</h2><p class="ml-note">${number(live.changes)} file changes across local branches in the 180 complete UTC days through ${dateText(live.through,true)}. Today's work is excluded.</p>
      <p class="ml-note">These are preliminary checks. Passing them does not validate a model on your repository. Forecasts and model scores stay in synthetic mode. No Git history is sent externally.</p>
      <p class="ml-note"><a class="text-link" href="/?view=git">Open live Git activity →</a></p></article>`;
    $("#ml-refresh").onclick = load;
  }

  async function load() {
    controller?.abort(); observer?.disconnect();
    controller = new AbortController();
    const {signal} = controller;
    const live = tab === "readiness";
    for (const b of all("[data-tab]")) b.setAttribute("aria-pressed", b.dataset.tab === tab);
    $(".filters").hidden = live;
    $("#about").innerHTML = live ? icon("repo")+"Local Git" : icon("database")+"Synthetic data";
    $("#range").textContent = live ? "Checking local history…" : "Loading saved models…";
    content.setAttribute("aria-busy","true");
    download.removeAttribute("href");
    url();
    try {
      const response = await fetch(live ? "/api/ml/coverage" : "/api/ml?repo="+encodeURIComponent(selected), {signal});
      const result = await response.json();
      if (signal.aborted) return;
      if (!response.ok) throw new Error(result.error || "Unable to load this view.");
      if (live) {
        $("#range").textContent = "Local coverage · Checked " + new Date().toLocaleTimeString();
        coverage(result);
      } else {
        data = result;
        repo.replaceChildren(...data.repositories.map(r => new Option(r,r)));
        repo.value = data.repo;
        $("#open-chat").href = "/?" + new URLSearchParams({view: "chat", source: "ml", repo: data.repo});
        $("#range").textContent = `5 models · Synthetic history through ${dateText(data.snapshot,true)}`;
        exportCSV();
        if (tab === "performance") performance(); else predictions();
      }
    } catch (error) {
      if (signal.aborted) return;
      $("#range").textContent = "Report unavailable";
      content.innerHTML = `<div class="card empty" role="alert">${safe(error.message)}
        <button id="retry">Retry</button> <a class="text-link" href="/?view=ml">Reset filters</a></div>`;
      $("#retry").onclick = load;
    } finally {
      if (!signal.aborted) content.setAttribute("aria-busy","false");
    }
  }
  return load();
}
