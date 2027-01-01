const $ = s => document.querySelector(s);
async function api(data) {
  const res = await fetch("/api/github", {method:"POST", headers:{
    "Content-Type":"application/json", "X-DevPulse":"github"}, body:JSON.stringify(data)});
  const result = await res.json();
  if (!res.ok) throw Error(result.error);
  return result;
}

const labels = {commits:"Commits", pulls:"Pull requests", reviews:"Reviews submitted",
  issues:"Issues opened", active:"Active days", merged:"Merged PRs"};
const date = d=>new Date(d+"T00:00:00Z").toLocaleDateString("en-US",
  {month:"short",day:"numeric",timeZone:"UTC"});
const signed = n=>n>0 ? "+"+n : String(n);
function chart(rows) {
  const max = Math.max(1,...rows.map(r=>r.count));
  const step = 900/rows.length;
  return `<svg class="gh-chart" viewBox="0 0 900 145" preserveAspectRatio="none"
    role="img" aria-label="Daily activity. Peak ${max} events">
    ${[10,55,100,144].map(y=>`<path d="M0 ${y}h900" stroke="var(--line)" />`).join("")}
    ${rows.map(({day,count},i)=>{
      const height=Math.max(2,132*count/max);
      return `<rect x="${(i+.12)*step}" y="${145-height}" width="${step*.76}" height="${height}"
      rx="3" fill="${count?"var(--lime)":"var(--muted)"}"><title>${day} · ${count} events</title></rect>`;
    }).join("")}</svg>
    <div class="gh-line"><small>${date(rows[0].day)}</small><small>Peak ${max} events</small>
    <small>${date(rows.at(-1).day)}</small></div>`;
}

export async function startGithub(safe) {
  const main = $("#content");
  document.body.classList.add("github");
  document.title = "GitHub · DevPulse AI";
  $("#open-github").setAttribute("aria-current","page");
  $("#about").hidden = true;
  window.onpopstate = null;
  $("h1").textContent = "GitHub activity";
  $(".filters").innerHTML = "";
  const status = () => api({action:"status"});
  let state = await status();
  main.setAttribute("aria-busy","false");
  if (state.disconnected) {
    $("#range").textContent = "No GitHub session on this server";
    main.innerHTML = `<article class="card gh-setup"><h2>Connect your GitHub account</h2>
      <p>In VS Code, choose Terminal → Run Task → DevPulse: GitHub dashboard.
      Use a fine-grained token with read-only Metadata, Contents, Pull requests and Issues.
      Enter it only at the hidden terminal prompt.</p>
      <p>Confirm your username there, then open the dashboard in that session.</p>
      <a class="primary" href="http://127.0.0.1:8770/?view=github">Open session on port 8770 ↗</a></article>`;
    return;
  }
  const views = state.unified ? await import("./github_views.js") : null;
  const briefing = state.briefing ? await import("./briefing.js") : null;
  const params = new URLSearchParams(location.search);
  const tab = views ? views.navigation(params.get("tab")) : "github";
  if (!views) {
    $("#range").parentNode.insertAdjacentHTML("afterend",'<strong>Restart the GitHub task in VS Code for the new reports.</strong>');
  }
  if(state.demo) $("#dataset").options[0].text = "GitHub demo";
  const repos = new Map(state.repos.map(r=>[r.id,r]));
  const chosen = new Set(state.selected);
  $("#range").textContent = `@${state.login}  ·  ${state.demo?"Offline demo · Synthetic data":"GitHub · Read-only"}`;
  $(".filters").innerHTML = `<button id="manage" class="gh-btn">Repositories</button>
    <button id="sync" class="primary">Sync selected</button>`;
  main.innerHTML = `<div class="gh-line gh-strip"><span id="gh-state" role="status"></span>
    <button class="text-link" id="pause" hidden>Pause automatic sync</button></div>
    <div class="card" id="picker">
    ${state.saved? `<button class="gh-btn" id="restore">Open saved report · ${safe(state.saved.slice(0,10))}</button>`:""}
    <div class="gh-line"><h2>Choose repositories</h2>
    <span id="chosen"></span></div>
    <div class="gh-controls"><input type="search" id="search-gh" aria-label="Search repositories" placeholder="Search repositories…">
    <select id="visibility" aria-label="Visibility"><option>All visibility</option><option>Private</option><option>Public</option></select></div>
    <div id="repo-options"></div>
    <label class="gh-check"><input type="checkbox" id="auto">Refresh every 30 minutes while this task runs</label>
    ${views?`<label class="gh-check"><input type="checkbox" id="delivery">Import Actions and deployments (optional read permissions)</label>
    <label class="gh-check">History <select id="history">${[180,365,730].map(n=>`<option value="${n}">${n} days</option>`).join("")}</select></label>`:""}
    <p>Longer imports can take more time and use more API requests. Only activity metadata is stored locally.
    Stop the VS Code task to end access.</p></div>
    <div id="gh-report" hidden><div class="gh-controls">
    <select id="person" aria-label="Contributor scope"><option value="mine">My activity</option><option value="all">All contributors</option></select>
    <select id="scope" aria-label="Synced repository"></select>
    <select id="window" aria-label="Report window">${[7,14,30,90].map(d=>`<option value="${d}" ${d===30?"selected":""}>Last ${d} days</option>`).join("")}</select>
    </div><div id="metrics"></div></div>`;
  const picker=$("#picker"), sync=$("#sync"), note=$("#gh-state"), auto=$("#auto");
  picker.hidden = !!state.stamp;
  auto.checked=state.auto;
  if(views) {
    $("#history").value=String(state.history);
    $("#delivery").checked=state.delivery;
    if(params.get("person")==="all") $("#person").value="all";
  }
  function count() {
    $("#chosen").textContent = `${chosen.size} selected · ${repos.size} available`;
    sync.disabled = !chosen.size || chosen.size>20 || !!state.progress;
    sync.textContent = state.progress ? "Syncing…" : `Sync selected (${chosen.size})`;
  }
  function options() {
    const term=$("#search-gh").value.toLowerCase(), v=$("#visibility").selectedIndex;
    const list=state.repos.filter(r=>r.name.toLowerCase().includes(term) && (!v || (v===1)===r.private));
    $("#repo-options").innerHTML=list.map(r=>`<label><input type="checkbox" value="${r.id}" ${chosen.has(r.id)?"checked":""}>
      <span>${safe(r.name)}<small>${safe(r.language||"No primary language")}</small></span>
      <small>${r.private?"Private":"Public"}</small></label>`).join("") || "<p>No matching repositories. Check token access or filters.</p>";
    count();
  }
  $("#repo-options").onchange=e=>{
    if(e.target.checked && chosen.size>=20) {e.target.checked=false;note.textContent="Select up to 20 repositories.";return;}
    if (e.target.checked) chosen.add(+e.target.value); else chosen.delete(+e.target.value);
    count();
  };
  $("#search-gh").oninput=$("#visibility").onchange=options;
  $("#manage").onclick=()=>{picker.hidden=!picker.hidden;};
  options();
  let request=0;
  async function report(question="") {
    const seq=++request;
    const params={action:"report",mine:$("#person").value==="mine",repo:+$("#scope").value,
      days:+$("#window").value, stamp:state.stamp, question};
    if(views) views.links(params);
    const target=$("#metrics");
    if (question) $("#gh-answer").textContent="Checking the selected report…";
    else target.textContent="Loading report…";
    try {
      const r=await api(params);
      if (seq!==request) return;
      if(views && !question && !["github","overview"].includes(tab)){
        views.render({tab,r,safe,repos,target,api,params,state,chart,briefing});
        return;
      }
      if (question) {
        const a=r.answer;
        $("#gh-answer").innerHTML=`<p class="gh-answer-text">${safe(a.text)}</p><small>${safe(a.mode)} · ${safe(state.stamp.slice(0,16))} UTC</small>
          <details open><summary>Supporting counts</summary>${a.facts.map(f=>`<p>${labels[f.metric]} · ${f.previous} → ${f.current}</p>`).join("")}</details>`;
        return;
      }
      const cur=r.current, prev=r.previous, volume=r.series.reduce((sum,x)=>sum+x.count,0);
      target.innerHTML=`<div class="gh-line"><small>${r.start} – ${r.end} UTC · today is partial</small>
        <small>Compared with ${r.previous_start} – ${r.previous_end}</small></div>
        <div class="gh-metrics">${Object.keys(labels).slice(0,4).map(k=>`<article class="card">
        <h2>${labels[k]}</h2><strong>${cur[k]}</strong><small>${signed(cur[k]-prev[k])} vs prior period</small></article>`).join("")}</div>
        <div class="gh-pair"><article class="card"><div class="gh-line"><h2>Daily activity</h2>
        <small>${volume} events · ${cur.active} active days</small></div>${chart(r.series)}
        <details><summary>Daily event counts</summary><div class="gh-days">${r.series.map(d=>`<small>${d.day} · ${d.count}</small>`).join("")}</div></details></article>
        <article class="card"><h2>Delivery</h2>
        ${[["PRs merged",cur.merged+" / "+cur.pulls],["Median first review",cur.review_minutes===null?"—":cur.review_minutes+" min"],
        ["Issues closed",cur.closed+" / "+cur.issues],["Median resolution",cur.resolution_hours===null?"—":cur.resolution_hours+" h"]].map(([k,v])=>`<div class="gh-line gh-row">${k}<b>${v}</b></div>`).join("")}
        <small>Based on PRs and issues opened in this period. ${cur.reviewed} PRs had a review from another contributor.</small></article></div>
        <article class="card"><div class="gh-line"><h2>Ask about this report</h2>
        <small>${state.qwen?"Local Qwen · Aggregates only":"Verified calculations · Model off"}</small></div>
        <div class="gh-controls">${Object.entries(state.questions).map(([k,v])=>`<button class="gh-btn" data-question="${k}">${safe(v)}</button>`).join("")}</div>
        <div id="gh-answer" aria-live="polite"></div></article>
        <article class="card"><h2>Repositories & ML readiness</h2>
        <p>Coverage uses all contributors over ${r.history||180} complete UTC days. Thresholds measure data volume only. No training runs.</p>
        ${r.breakdown.map(b=>{
          const item=repos.get(b.id), c=b.coverage;
          return `<div class="gh-line gh-row"><div><b>${safe(item.name)}</b>
          <small>${safe(item.language||"—")} · ${b.count} events · ${b.metrics.commits} commits in view</small></div>
          <div><b>${c.ready?"Volume thresholds met":"More history needed"}</b>
            <small>${c.values.history}/90 days · ${c.values.active}/60 active · ${c.values.commits}/500 commits</small></div></div>`;
        }).join("")}</article>
        <details class="card"><summary>What counts as activity?</summary><p>Commits on each default branch use commit date and linked author. My activity uses your GitHub account ID. Days count commits, pull requests opened, reviews submitted and issues opened. Reviews cover PRs created in the imported history. Forks can share commits. Counts may differ from your GitHub contributions graph.</p></details>`;
      if(views) views.overview(target,r,params,tab,repos,safe,briefing);
    } catch(e) { if (seq===request) target.textContent=e.message; }
  }
  $("#metrics").onclick=e=>{if(e.target.dataset.question) report(e.target.dataset.question);};
  for (const id of ["#person","#scope","#window"]) $(id).onchange=()=>report();
  let shown="";
  function update(s) {
    state=s;
    const last=s.stamp ? "Last sync "+new Date(s.stamp).toLocaleString() : "Choose up to 20 repositories, then sync.";
    note.textContent=s.progress||[s.error,last,s.auto?"Auto refresh on":"Manual sync"].filter(Boolean).join(" · ");
    $("#pause").hidden=!s.auto;
    if (s.error) auto.checked=false;
    count();
    if (s.stamp && s.stamp!==shown) {
      const initial=!shown;
      shown=s.stamp;
      picker.hidden=true;
      $("#gh-report").hidden=false;
      const scope=$("#scope"), old=initial ? +params.get("repo") : +scope.value;
      if(views) {
        $("#restore")?.remove();
        chosen.clear();
        s.selected.forEach(k=>chosen.add(k));
        options();
        $("#history").value=String(s.history);
        $("#delivery").checked=s.delivery;
        const win=$("#window"), prior=initial ? +params.get("days") : +win.value;
        const windows=[7,14,30,90,180,365].filter(n=>n*2<=s.history);
        win.replaceChildren(...windows.map(n=>new Option("Last "+n+" days",n)));
        win.value=String(windows.includes(prior)?prior:30);
      }
      scope.replaceChildren(new Option("All synced repositories","0"),...s.selected.map(k=>new Option(repos.get(k).name,k)));
      if(s.selected.includes(old)) scope.value=old;
      report();
    }
  }
  let revision=0, timer;
  async function send(data) {
    clearTimeout(timer);
    const id=++revision;
    try {
      const result=await api(data);
      if(id!==revision) return;
      if(result.disconnected || result.login!==state.login) { location.reload(); return; }
      update(result);
    } catch(e) {
      if(id!==revision) return;
      note.textContent="Session unavailable or request failed. Check the terminal and reload.";
      sync.disabled=false;
    } finally {
      if(id===revision) {
        clearTimeout(timer);
        timer=setTimeout(()=>send({action:"status"}),state.progress?1200:10000);
      }
    }
  }
  if($("#restore")) $("#restore").onclick=()=>send({action:"restore"});
  sync.onclick=()=>{sync.disabled=true;send({action:"sync", keys:[...chosen], auto:auto.checked,
    ...(views?{history:+$("#history").value, delivery:$("#delivery").checked}:{})});};
  $("#pause").onclick=()=>{auto.checked=false;send({action:"pause"});};
  update(state);
  timer=setTimeout(()=>send({action:"status"}),2000);
}
