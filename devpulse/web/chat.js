import {dateText, number, sparkline} from "./charts.js";

const $ = selector => document.querySelector(selector);
const names = {activity:"Activity", reviews:"Code reviews", deployments:"Deployments",
  forecast:"Forecasts", files:"File changes", anomalies:"Anomalies"};
const starters = {
  sample: [
    ["reviews", "review", "violet", "How did first review time change?"],
    ["activity", "commits", "lime", "How many commits landed?"],
    ["deployments", "rocket", "cyan", "What was our deployment failure rate?"],
    ["reviews", "time", "gold", "How many reviews took over 4 hours?"],
  ],
  ml: [
    ["forecast", "pulse", "lime", "What does Ridge v2 forecast for commits?"],
    ["files", "repo", "violet", "Which files are likely to change?"],
    ["anomalies", "search", "gold", "How many anomalies were flagged?"],
    ["files", "grid", "cyan", "What is the file classifier accuracy?"],
  ],
};
const followUps = {
  reviews: ["Which PRs set the median?", "How many reviews took over 4 hours?", "What was the median review time?"],
  activity: ["Compare lines added", "Compare lines deleted", "Compare commits"],
  deployments: ["How many deployments failed?", "Compare production attempts", "What was the failure rate?"],
  forecast: ["What does Random Forest forecast?", "Compare the Ridge v1 forecast", "What does Ridge v2 forecast?"],
  files: ["Show classifier accuracy", "Which files are likely to change?"],
  anomalies: ["How many test cases did Isolation Forest flag?"],
};
const period = data => dateText(data.start, data.start.slice(0,4) !== data.end.slice(0,4)) +
  " – " + dateText(data.end, true) + " UTC";
const shiftDay = (iso, offset) => new Date(Date.parse(iso) + offset * 86400000).toISOString().slice(0,10);
function factPeriod(scope, fact) {
  if (fact.field.startsWith("previous.")) {
    return period({start:scope.previous_start,end:shiftDay(scope.start,-1)});
  }
  if (fact.field === "previous") return period({start:shiftDay(scope.through,-6),end:scope.through});
  if (fact.field.startsWith("change.") || fact.field.startsWith("percent_change.")) {
    return period({start:scope.previous_start,end:shiftDay(scope.start,-1)}) + " → " + period(scope);
  }
  if (fact.kind === "test" && scope.test_window_ends) {
    return "Test windows ending " + period({start:scope.test_window_ends[0],end:scope.test_window_ends.at(-1)});
  }
  if (fact.kind === "test" && scope.topic === "files") return "Test results · Snapshot through " + dateText(scope.through,true);
  return period(scope);
}
const readable = field => field.replaceAll("_"," ").replaceAll("."," · ").replace(/^./, c=>c.toUpperCase());
const labels = {"review_minutes":"median review time", "middle_reviews":"middle reviews",
  "over_threshold":"review waits over threshold", "next":"forecast", "mae":"mean absolute error",
  "p_at_5":"top-five precision", "ridge":"Ridge v1", "ridge_v2":"Ridge v2", "forest":"Random Forest"};
function fieldLabel(key) {
  return key.split(".").map(k=>labels[k] || readable(k)).join(" · ");
}
function describe(fact) {
  const v = fact.value;
  if (v === null) return "Unavailable";
  if (Array.isArray(v)) return number(v.length) + (v.length === 1 ? " record" : " records");
  if (typeof v === "object") {
    if ("reviewed" in v) return v.count + " of " + v.reviewed + " PRs";
    if ("cases" in v) return v.count + " of " + v.cases + " cases";
    if ("pr" in v) return "PR #" + v.pr + " · " + v.minutes + " min";
  }
  if (fact.unit === "fraction") return (v*100).toFixed(2) + "%";
  return Number(v).toLocaleString("en-US",{maximumFractionDigits:3}) +
    (fact.unit === "percent" ? "%" : " " + fact.unit);
}

// A small pulse trace, drawn with the same stroke and palette as the dashboard logo.
function signal() {
  const bars = Array.from({length:55}, (_,i)=>{
    const x = i-27;
    const h = Math.round(4 + (8+42*Math.pow(Math.cos(x*.55),4))*Math.exp(-x*x/133));
    return '<rect x="'+(3+5*i)+'" y="'+(36-h/2)+'" width="2.6" height="'+h+
      '" rx="1.3" opacity="'+(.27+.73*Math.exp(-x*x/220))+'"/>';
  });
  return '<svg class="chat-signal" viewBox="0 0 276 72" fill="currentColor" aria-hidden="true">'+bars.join("")+'</svg>';
}

export function startChat({safe, icon}) {
  const root = $("#content"), repo = $("#repo"), days = $("#days"), params = new URLSearchParams(location.search);
  let scope, report, last, pending, loading;
  document.body.classList.add("chat");
  document.title = "Ask DevPulse · DevPulse AI";
  $("h1").textContent = "Ask DevPulse";
  $("#open-chat").setAttribute("aria-current","page");
  $("#open-chat").scrollIntoView({inline:"nearest", block:"nearest"});
  $("#export").remove();
  $(".filters").insertAdjacentHTML("afterbegin", `<label class="select">${icon("database")}
    <select id="chat-source" aria-label="Synthetic report type">
      <option value="sample">Engineering reports</option><option value="ml">ML reports</option>
    </select>${icon("chevron")}</label>`);
  const source = $("#chat-source");
  source.value = params.get("source") === "ml" ? "ml" : "sample";
  days.value = ["7","14","30","90"].includes(params.get("days")) ? params.get("days") : "7";
  const initial = params.get("repo") || "core-api";
  repo.replaceChildren(new Option(initial, initial));
  root.ariaLabel = "Synthetic report assistant";
  root.innerHTML = `
    <article class="chat-room card" aria-label="Conversation">
      <div class="room-bar">
        <div id="model-state" role="status">Checking assistant…</div>
        <select aria-label="Answer length" id="sample-style"><option value="quick">Quick</option><option value="detailed">Detailed</option></select>
        <button id="new-chat">${icon("plus")} New chat</button>
      </div>
      <div id="transcript" tabindex="0" aria-label="Conversation history" role="log" aria-live="polite"></div>
      <form id="ask-form">
        <div id="reply-topic" hidden></div>
        <div class="compose">
          <textarea id="question" rows="2" required maxlength="256" aria-label="Question for DevPulse"
            placeholder="Ask a question about these reports…"></textarea>
          <button id="send-chat" title="Send question" aria-label="Send question" disabled>${icon("send")}</button>
        </div>
        <div class="compose-foot"><span>${icon("database")} Synthetic data only</span><span id="ask-hint">Enter to send</span></div>
      </form>
    </article>
    <aside class="chat-side card" aria-label="Report evidence">
      <div id="chat-side-content"></div>
    </aside>`;
  const log = $("#transcript"), form = $("#ask-form"), input = $("#question"), send = $("#send-chat");
  const side = $("#chat-side-content"), state = $("#model-state"), detail = $("#evidence");
  root.setAttribute("aria-busy","false");
  window.onpopstate = () => location.reload();

  async function checkMode() {
    try {
      const res = await fetch("/api/chat/status", {signal:AbortSignal.timeout(4000)});
      if (!res.ok) throw Error();
      const data = await res.json();
      const mode = data.mode;
      state.dataset.state = !data.ready ? "off" : mode;
      state.textContent = mode === "local" ? (data.ready ? "Qwen3 4B · Local" : "Qwen offline · Evidence only") :
        mode === "simulated" ? "Simulation · No model" : "Evidence only";
    } catch {
      state.dataset.state = "off";
      state.textContent = "Server unavailable";
    }
  }
  checkMode();
  window.setInterval(()=>{if (!document.hidden) checkMode();}, 30000);

  function updateSend() {
    send.disabled = !report || !!pending || !input.value.trim();
    $("#ask-hint").textContent = pending ? "Checking reports…" :
      input.value.length >= 220 ? input.value.length + " / 256" : "Enter to send";
    for (const b of log.querySelectorAll("[data-question]")) b.disabled = !!pending;
  }
  function reset() {
    pending?.abort();
    pending = last = null;
    input.value = "";
    $("#reply-topic").hidden = true;
    if (!report) return;
    log.innerHTML = `<div class="chat-welcome">
      ${signal()}<h2>What would you like to explore?</h2>
      <p>Ask about ${source.value === "sample" ? "activity, reviews and deployments" : "forecasts, file changes and anomalies"}.
        <br>Check the source behind each answer.</p>
      <div class="prompt-grid">${starters[source.value].map(([topic,glyph,color,text]) =>
        `<button data-question="${safe(text)}" data-topic="${topic}"><span class="tile ${color}">${icon(glyph)}</span>
          <span>${safe(text)}</span>${icon("up")}</button>`).join("")}</div>
    </div>`;
    snapshot();
    updateSend();
  }
  function snapshot() {
    const isML = scope.source === "ml";
    const review = report.current?.review_minutes;
    const data = isML ? [
      ["Ridge v1","ridge","lime"],["Ridge v2","ridge_v2","violet"],["Random Forest","forest","cyan"],
    ].map(([label,key,color])=>{
      const m = report.metrics.commits.models[key];
      return [label, number(Math.round(m.next)), sparkline(m.series.map(v=>({[key]:v})),key,color)];
    }) : [
      ["Commits", number(report.current.commits), sparkline(report.series,"commits","lime")],
      ["Median first review", review == null ? "—" : number(review)+" min", sparkline(report.series,"review_minutes","violet")],
      ["Deployments", number(report.current.deployments), sparkline(report.series,"deployments","cyan")],
    ];
    const link = isML ? "/?view=ml&repo="+encodeURIComponent(scope.repo) : "/?"+new URLSearchParams({repo:scope.repo,days:scope.days});
    side.innerHTML = `
      <div class="side-head">${icon("pulse")}<h2>${isML ? "Commit forecasts" : "Report snapshot"}</h2></div>
      <div class="side-scope">${icon("repo")}${safe(repo.selectedOptions[0].textContent)}</div>
      <p class="side-period">${safe(period(report))}</p>
      <div class="side-metrics">${data.map(([label,v,chart])=>`
        <div><div><span>${label}</span><strong>${v}</strong></div>${chart}</div>`).join("")}</div>
      <a class="side-link" href="${safe(link)}">${isML ? "Open ML dashboard" : "Open overview"}${icon("arrow")}</a>
      <p class="side-guide">${icon("check")}<span>${isML ? "Estimates cover seven days. The lines show historical test forecasts." :
        "Select a citation in an answer to inspect its calculation and report."}</span></p>`;
  }

  async function loadReport() {
    loading?.abort();
    const controller = loading = new AbortController();
    report = null;
    reset();
    const isML = source.value === "ml";
    days.parentElement.hidden = isML;
    const name = isML && repo.value === "all" ? "core-api" : repo.value;
    const query = new URLSearchParams({repo:name});
    if (!isML) query.set("days",days.value);
    $("#range").textContent = "Loading synthetic reports…";
    log.innerHTML = '<p class="chat-info">Loading reports…</p>';
    side.replaceChildren();
    updateSend();
    try {
      const res = await fetch("/api/" + (isML ? "ml" : "overview") + "?" + query, {signal:controller.signal});
      if (!res.ok) throw Error();
      const data = await res.json();
      if (controller.signal.aborted) return;
      if (!data.synthetic || data.repo !== name) throw Error();
      report = data;
      scope = {source:source.value,repo:name};
      if (!isML) scope.days = days.value;
      repo.replaceChildren(...(isML ? [] : [new Option("All repositories","all")]),
        ...data.repositories.map(r=>new Option(isML ? r : r.name,isML ? r : r.name)));
      repo.value = name;
      $("#range").textContent = (isML ? "Forecasts · " : "") + period(report);
      $("#open-ml").href = "/?view=ml&repo="+encodeURIComponent(name === "all" ? "core-api" : name);
      for (const a of document.querySelectorAll("nav [data-view]")) {
        a.href = "/?" + new URLSearchParams({view:a.dataset.view, days:days.value, repo:name});
      }
      history.replaceState(null,"","/?"+new URLSearchParams({view:"chat",...scope}));
      reset();
    } catch {
      if (controller.signal.aborted) return;
      report = null;
      $("#range").textContent = "Report unavailable";
      log.innerHTML = '<p class="chat-info" role="alert">Unable to load this report. <button class="text-link" id="chat-retry">Retry</button> or <a class="text-link" href="/?view=chat">reset filters</a>.</p>';
      $("#chat-retry").onclick = loadReport;
      updateSend();
    }
  }

  function openFact(data, fact) {
    const {value, citation} = fact, info = data.scope;
    const url = new URL(citation.report,location.origin);
    const valid = url.origin === location.origin && /^\/api\/(overview|reviews|deployments|ml)$/.test(url.pathname);
    const body = $("#evidence-body");
    $("#evidence-title").textContent = fact.id + " · " + fieldLabel(fact.field);
    body.innerHTML = `<p>${safe(info.repo)} · ${safe(factPeriod(info,fact))}</p>
      <strong class="fact-value">${safe(describe(fact))}</strong>
      <div class="fact-kind">${safe(readable(fact.kind))} · ${safe(fact.unit)}</div>
      ${citation.calculation ? `<p>${safe(citation.calculation)}</p>` : ""}
      <p class="fact-selector">${safe([citation.selector].flat().join(", "))}</p>`;
    if (value && typeof value === "object") {
      const records = Array.isArray(value) ? value : value.prs || [value];
      const list = document.createElement("div");
      list.className = "fact-list";
      for (const row of records) {
        const item = document.createElement("div");
        if (typeof row !== "object") item.textContent = (value.prs ? "PR #" : "#") + row;
        else if ("probability" in row) item.textContent = row.path + " · " + (row.probability*100).toFixed(1)+"%";
        else if ("pr" in row) item.textContent = "PR #"+row.pr+" · "+row.minutes+" min";
        else item.textContent = Object.entries(row).map(([k,v])=>readable(k)+" "+v).join(" · ");
        list.append(item);
      }
      body.append(list);
    }
    const footer = document.createElement("p");
    footer.textContent = "Retrieved " + new Date(data.retrieved_at).toLocaleString() + " · Snapshot " + data.snapshot.slice(0,10);
    body.append(footer);
    if (valid) {
      const link = document.createElement("a");
      link.href = url.href;
      link.target = "_blank";
      link.rel = "noopener";
      link.className = "side-link";
      link.textContent = "Open source report (JSON) ↗";
      body.append(link);
    }
    detail.showModal();
    detail.scrollTop = 0;
  }
  function evidence(data) {
    const rows = data.citations || data.facts;
    side.innerHTML = `<div class="side-head">${icon("check")}<h2>Supporting evidence</h2>
        <button class="square" id="chat-overview" aria-label="Show report snapshot" title="Show report snapshot">${icon("pulse")}</button></div>
      <div class="side-scope">${safe(names[data.scope.topic])}</div>
      <p class="side-period">${safe(period(data.scope))}</p>
      <div class="fact-buttons"></div>
      <p class="side-guide">${icon("database")}<span>Synthetic · ${safe(data.scope.repo)}<br>Snapshot ${safe(data.snapshot.slice(0,10))}</span></p>`;
    $("#chat-overview").onclick = snapshot;
    for (const fact of rows) {
      const button = document.createElement("button");
      button.innerHTML = `<b>${safe(fact.id)}</b><span>${safe(fieldLabel(fact.field))}
        <strong>${safe(describe(fact))}</strong></span>${icon("up")}`;
      button.onclick = ()=>openFact(data,fact);
      $(".fact-buttons").append(button);
    }
  }
  function appendReply(data, elapsed, node, filters, style) {
    const rows = data.citations || data.facts || [];
    const model = data.mode === "simulated" ? "Simulation" : data.mode === "local" ? "Local Qwen" : "Evidence only";
    const answer = (data.answer || data.message).replace(/(?:\s*\[E\d+\])+$/,"");
    node.innerHTML = `<div class="answer-head"><img src="/pulse.svg" width="24" height="24" alt="">
        DevPulse AI <span>${model} · ${(elapsed/1000).toFixed(2)} s</span></div>
      <p>${safe(answer)}</p>`;
    if (data.status === "clarify") {
      const options = starters[scope.source].filter(([t],i,a)=>a.findIndex(([v])=>v===t)===i);
      node.insertAdjacentHTML("beforeend", `<div class="chat-chips">${options.map(([t,,,q])=>
        `<button data-topic="${t}" data-question="${safe(q)}">${safe(names[t])}</button>`).join("")}</div>`);
      return;
    }
    if(style==="detailed"){
      for(const fact of rows){
        const detail=document.createElement("p");
        detail.textContent=fieldLabel(fact.field)+" · "+describe(fact)+" ("+factPeriod(data.scope,fact)+"). "+
          (fact.citation?.calculation||"")+" ["+fact.id+"]";
        node.append(detail);
      }
    }
    last = {topic:data.scope.topic, snapshot:data.snapshot, metric:filters.metric,
      custom:!!filters.pr || (filters.minutes && filters.minutes!=="240")};
    $("#reply-topic").hidden = false;
    $("#reply-topic").innerHTML = `Follow-up · ${safe(names[last.topic])}
      <button type="button" aria-label="Clear follow-up context">${icon("close")}</button>`;
    $("#reply-topic button").onclick = ()=>{last=null; $("#reply-topic").hidden=true; input.focus();};
    const citations = document.createElement("div");
    citations.className = "chat-citations";
    for (const row of rows) {
      const cite = document.createElement("button");
      cite.textContent = row.id + " · " + fieldLabel(row.field);
      cite.onclick = ()=>{evidence(data); openFact(data,row);};
      citations.append(cite);
    }
    node.append(citations);
    const notes = data.notes.filter(n=>!n.startsWith("Synthetic ML") && !n.startsWith("First review is"));
    if (data.scope.topic === "reviews" && !notes.length) notes.push("Wait times start when a PR opens.");
    const suggestions = followUps[data.scope.topic].filter(q=>q!==node.dataset.questionText).slice(0,2);
    const reference = last.custom ? "" : data.snapshot;
    node.insertAdjacentHTML("beforeend", `<p class="chat-note">${safe(period(data.scope))} · ${safe(data.scope.repo)}
      ${notes.length ? "<br>" + safe(notes.join(" ")) : ""}</p>
      <div class="chat-chips">${suggestions.map(q=>
        `<button data-topic="${data.scope.topic}" data-snapshot="${safe(reference)}" data-metric="${safe(filters.metric || "")}" data-question="${safe(q)}">${safe(q)}</button>`).join("")}</div>`);
    evidence(data);
  }

  async function ask(text, topic, snapshotId, metricKey) {
    if (!report || pending || !text) return;
    const style=$("#sample-style").value;
    const filters = {...scope};
    if (topic) filters.topic = topic;
    const body = {question:text,filters};
    const pr = text.match(/\bPR\s*#?(\d+)\b/i);
    if (pr && scope.source === "sample") filters.pr = pr[1];
    const threshold = text.match(/\b(?:over|more than)\s+(\d+)\s*(hours?|minutes?)\b/i);
    if (threshold && scope.source === "sample") filters.minutes = String(+threshold[1] * (/^h/i.test(threshold[2]) ? 60 : 1));
    if (scope.source === "ml") {
      const metric = text.toLowerCase().match(/\b(churn|additions|deletions)\b/);
      if (metric || metricKey) filters.metric = metric?.[1] || metricKey;
    }
    // A typed threshold can omit "reviews". Pin the existing report only
    // when the threshold and PR scope still match the default report.
    if (!topic && last?.topic === "reviews" && filters.minutes && !filters.pr) {
      filters.topic = "reviews";
      if (!last.custom && filters.minutes === "240") {
        body.context = {topic:last.topic,snapshot:last.snapshot};
      }
    } else if (snapshotId) body.context = {topic,snapshot:snapshotId};
    else if (last && !last.custom && !topic && !filters.pr && !filters.minutes && !filters.metric) {
      if (!last.metric || /ridge|forest|forecast/i.test(text)) {
        if (last.metric && !/commits/i.test(text)) filters.metric = last.metric;
        if (!last.metric || filters.metric) body.context = {topic:last.topic,snapshot:last.snapshot};
      }
    }
    const controller = pending = new AbortController();
    const timeout = setTimeout(()=>controller.abort(),22000);
    const start = performance.now();
    input.value = "";
    log.querySelector(".chat-welcome")?.remove();
    const message = document.createElement("div");
    message.className = "question-bubble";
    message.textContent = text;
    const node = document.createElement("div");
    node.className = "chat-answer";
    node.dataset.questionText = text;
    node.innerHTML = '<p class="thinking">Checking report evidence…</p>';
    log.append(message,node);
    log.scrollTop = log.scrollHeight;
    updateSend();
    try {
      const res = await fetch("/api/chat", {method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify(body),signal:controller.signal});
      const data = await res.json();
      if (pending !== controller) return;
      if (!res.ok) {
        if (res.status === 409) {last=null; $("#reply-topic").hidden=true;}
        node.textContent = data.error || "This report could not be verified.";
        if (res.status === 409) {
          const refresh = document.createElement("button");
          refresh.textContent = "Refresh reports";
          refresh.className = "text-link";
          refresh.onclick = loadReport;
          node.append(" ",refresh);
        }
      } else appendReply(data,performance.now()-start,node,filters,style);
    } catch {
      if (pending !== controller) return;
      node.textContent = "No response from DevPulse. Check the server and try again. ";
      const again = document.createElement("button");
      again.className = "text-link";
      again.textContent = "Retry";
      again.onclick = ()=>ask(text,topic,snapshotId,metricKey);
      node.append(again);
      checkMode();
    } finally {
      clearTimeout(timeout);
      if (pending === controller) {
        pending = null;
        updateSend();
        log.scrollTop = log.scrollHeight;
      }
    }
  }
  input.oninput = updateSend;
  input.onkeydown = event=>{
    if (event.key === "Enter" && !event.isComposing) {
      event.preventDefault();
      form.requestSubmit();
    }
  };
  form.onsubmit = event=>{event.preventDefault(); ask(input.value.trim().replace(/\s+/g," "));};
  log.onclick = e=>{
    const button = e.target.closest("[data-question]");
    if (button) {
      ask(button.dataset.question,button.dataset.topic,button.dataset.snapshot,button.dataset.metric);
      input.focus({preventScroll:true});
    }
  };
  $("#new-chat").onclick = ()=>{reset(); input.focus({preventScroll:true});};
  source.onchange = days.onchange = repo.onchange = loadReport;
  loadReport();
}
