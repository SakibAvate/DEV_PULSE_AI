const value = n => n == null ? "Unavailable" : String(n);
const attribution = f => f.all_contributors ? "All contributors" : "My activity";
const span = a => `${a.start} – ${a.end} UTC · ${a.weekly?"complete days":"last day partial"}`;
const prior = a => `${a.previous_start} – ${a.previous_end} UTC`;
const snapshot = a => a.synced.slice(0,19).replace("T"," ") + " UTC";

export function markdown(a, name) {
  const lines = [a.weekly?"# Weekly engineering report":"# Engineering report", "",
    a.demo?"Synthetic demo":"GitHub", "", span(a), "", "Compared with "+prior(a), "",
    name(a.repo)+" · "+(a.mine?"My activity":"All contributors"), "",
    "Snapshot "+snapshot(a)+" · "+a.mode, ""];
  for (const section of a.sections) {
    lines.push("## "+(section.repo ? name(section.repo)+" · " : "")+section.title, "",
      section.text+" "+section.refs.map(id=>"["+id+"]").join(" "), "");
  }
  if(a.delivery_note) lines.push(a.delivery_note, "");
  lines.push("## Evidence", "", "| ID | Measure | Scope | Previous | Current |",
    "| --- | --- | --- | ---: | ---: |");
  for(const f of a.citations) {
    lines.push(`| ${f.id} | ${f.label} | ${name(f.repo)} · ${attribution(f)} | ${value(f.previous)} | ${value(f.current)} |`);
  }
  lines.push("", "PR and issue outcomes reflect their state at sync, grouped by opening date.",
    "Commit counts use the default branch. Averages divide commits by days with commits.", "");
  return lines.join("\n");
}

function saveReport(a, name) {
  const file = new Blob([markdown(a,name)],{type:"text/markdown;charset=utf-8"});
  const link = document.createElement("a");
  link.href = URL.createObjectURL(file);
  link.download = `devpulse-${a.weekly?"weekly":"report"}-${a.end}.md`;
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href), 1000);
}

function inspect(a,f,safe,name) {
  const dialog=document.querySelector("#evidence");
  document.querySelector("#evidence-title").textContent=f.id+" · "+f.label;
  const body=document.querySelector("#evidence-body");
  body.innerHTML=`<p>${safe(name(f.repo))} · ${attribution(f)}</p>
    <div class="gh-line gh-row">Previous · ${prior(a)} <b>${value(f.previous)}</b></div>
    <div class="gh-line gh-row">Current · ${span(a)} <b>${value(f.current)}</b></div>
    <p>Change · ${f.change==null?"Unavailable":(f.change>0?"+":"")+f.change}</p>
    <p>${a.demo?"Demo":"GitHub"} snapshot · ${snapshot(a)}</p>`;
  dialog.showModal();
}

function renderAnswer(msg,a,safe,name) {
  const response=document.createElement("div");
  response.className="brief-response";
  response.innerHTML=`<div class="gh-line"><strong>${a.weekly?"Weekly engineering report":a.style==="quick"?"Quick answer":"Detailed answer"}</strong>
    <small>${safe(a.mode)}</small></div>
    <small>${span(a)} · compared with ${prior(a)}</small>
    ${a.sections.map(item=>`<section><h3>${item.repo?safe(name(item.repo))+" · ":""}${safe(item.title)}</h3>
      <p>${safe(item.text)} ${item.refs.map(id=>`<button class="brief-ref" data-ref="${id}" aria-label="Evidence ${id}">${id}</button>`).join(" ")}</p></section>`).join("")}
    ${a.delivery_note?`<small>${safe(a.delivery_note)}</small>`:""}
    ${a.citations.length?`<div class="gh-line gh-row"><small>Snapshot · ${snapshot(a)}</small>
      <button class="gh-btn" data-save>Download Markdown</button></div>`:""}`;
  response.onclick=e=>{
    if(e.target.hasAttribute("data-save")) saveReport(a,name);
    const fact=a.citations.find(f=>f.id===e.target.dataset.ref);
    if(fact) inspect(a,fact,safe,name);
  };
  msg.append(response);
}

export function conversation(target, {api,params,safe,repos,state}) {
  const name=id=>id?repos.get(id).name:"All synced repositories";
  target.insertAdjacentHTML("beforeend",`<article class="card gh-conversation">
    <div class="gh-line"><strong>${state.qwen?"Local Qwen":"Verified calculations"}</strong>
    <div class="brief-controls"><select aria-label="Answer length" id="answer-style">
    <option value="quick">Quick</option><option selected value="detailed">Detailed</option></select>
    <button class="gh-btn" id="weekly">Weekly report</button></div></div>
    <div id="gh-thread" role="log" aria-label="GitHub conversation">
      <div class="brief-start"><h2>What changed in your repositories?</h2>
      <p>Compare a metric or generate a report for the last seven complete UTC days.</p>
      <div class="gh-controls">${["Why did commits change?","Which repo has the most commits?",
        "Compare reviews","How many workflow runs failed?"].map(q=>`<button class="gh-btn" data-ask="${q}">${q}</button>`).join("")}</div></div>
    </div>
    <form id="gh-chat"><input required maxlength="256" autocomplete="off" aria-label="GitHub question"
      placeholder="Ask about commits, reviews, delivery…"><button class="primary">Send</button></form>
    <div class="gh-line"><small>Questions stay local. Select a citation to inspect its values.</small>
      <button class="text-link" id="new-brief">New chat</button></div></article>`);
  const form=target.querySelector("#gh-chat"), input=form.querySelector("input");
  const thread=target.querySelector("#gh-thread"), welcome=thread.firstElementChild;
  const style=target.querySelector("#answer-style"), weekly=target.querySelector("#weekly");
  const reset=target.querySelector("#new-brief");
  const controls=[style,weekly,input,reset,form.querySelector("button")];
  async function ask(text, fullWeek=false) {
    if(input.disabled||!text) return;
    if(/github_pat_|gh[pousr]_|bearer\s|password\s*[:=]/i.test(text)){
      input.value="";input.placeholder="Remove credentials and try again.";return;
    }
    const length=fullWeek?"detailed":style.value;
    controls.forEach(el=>el.disabled=true);
    if(!fullWeek) input.value="";
    welcome.remove();
    const msg=document.createElement("article");
    msg.className="brief-turn";
    msg.innerHTML=`<div class="brief-you">${safe(text)}</div><p role="status">Checking report evidence…</p>`;
    thread.append(msg);
    thread.scrollTop=thread.scrollHeight;
    try {
      const answer=await api({...params,action:"brief",question:text,style:length});
      if(!msg.isConnected) return;
      msg.querySelector("p").remove();
      renderAnswer(msg,answer,safe,name);
    } catch {
      msg.textContent="Could not verify this answer. Check the sync status and retry with a short question.";
    } finally {
      controls.forEach(el=>el.disabled=false);
      thread.scrollTop=msg.offsetTop;
      if(input.isConnected) input.focus({preventScroll:true});
    }
  }
  reset.onclick=()=>{thread.replaceChildren(welcome);input.value="";input.focus();};
  form.onsubmit=e=>{e.preventDefault();ask(input.value.trim());};
  weekly.onclick=()=>ask("Weekly report",true);
  for(const button of welcome.querySelectorAll("[data-ask]")) button.onclick=()=>ask(button.dataset.ask);
  const url=new URL(location.href);
  if(url.searchParams.get("weekly")==="1"){
    url.searchParams.delete("weekly");
    history.replaceState(null,"",url);
    weekly.click();
  }
}
