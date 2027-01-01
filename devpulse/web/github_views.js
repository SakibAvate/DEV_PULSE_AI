const $ = s=>document.querySelector(s);
const pages = {
  github:["#open-github","GitHub activity"], overview:["nav [data-view=overview]","Engineering overview"],
  reviews:["nav [data-view=reviews]","Code reviews"], deployments:["nav [data-view=deployments]","Actions & deployments"],
  insights:["#open-insights","Engineering insights"], ml:["#open-ml","ML readiness"], chat:["#open-chat","Ask DevPulse"]
};
const route=(tab,p)=>"/?"+new URLSearchParams({view:"github",tab,days:p.days,repo:p.repo,person:p.mine?"mine":"all"});

export function links(p) {
  for(const [key,[selector]] of Object.entries(pages)) $(selector).href=route(key,p);
  $(".brand").href=route("overview",p);
}
export function navigation(key) {
  const tab=Object.hasOwn(pages,key)?key:"github";
  const [selector,title]=pages[tab];
  $("#open-github").removeAttribute("aria-current");
  $(selector).setAttribute("aria-current","page");
  $(selector).scrollIntoView({block:"nearest",inline:"nearest"});
  $("h1").textContent=title;
  document.title=title+" · GitHub · DevPulse AI";
  links({days:30,repo:0,mine:true});
  return tab;
}
export function overview(target,r,p,tab,repos,safe,briefing) {
  target.insertAdjacentHTML("afterbegin",`<div class="gh-line gh-shortcuts">
    <a href="${route("insights",p)}">${r.alerts.length} alerts ↗</a>
    <a href="${route("reviews",p)}">Review details ↗</a>
    <a href="${route("deployments",p)}">Delivery reports ↗</a>
    ${briefing?`<a href="${route("chat",p)}&weekly=1">Weekly report ↗</a>`:""}
    <a href="${route("chat",p)}">Ask DevPulse ↗</a></div>`);
  if(tab==="overview"){
    const rows=r.breakdown.map(b=>{
      const link=route("overview",{...p,repo:b.id});
      const title=`<a class="text-link" href="${link}">${safe(repos.get(b.id).name)} ↗</a>`;
      return line(title,["commits","pulls","reviews","issues"].map(k=>
         `${r.labels[k]} ${b.previous?.[k]??"—"} → ${b.metrics[k]}`).join(" · "));
    });
    target.querySelector(".gh-pair").insertAdjacentHTML("afterend",
      block("Repository comparison", "<p>Prior period → current period</p>"+rows.join("")));
  }
}

const cards=rows=>`<div class="gh-metrics">${rows.map(([name,value,detail])=>`<article class="card"><h2>${name}</h2>
  <strong>${value??"—"}</strong><small>${detail}</small></article>`).join("")}</div>`;
const block=(title,content)=>`<article class="card"><h2>${title}</h2>${content}</article>`;
const line=(title,detail)=>`<div class="gh-line gh-row"><b>${title}</b><small>${detail}</small></div>`;
const show=n=>n==null?"—":n;

export function render({tab,r,safe,repos,target,api,params,state,chart,briefing}) {
  const cur=r.current, prev=r.previous, name=id=>safe(repos.get(id).name);
  const header=`<div class="gh-line"><small>${r.start} – ${r.end} UTC · last day partial</small>
    <small>Compared with ${r.previous_start} – ${r.previous_end}</small></div>`;
  let html="";
  if(tab==="chat" && briefing){
    target.innerHTML=header;
    briefing.conversation(target,{api,params,safe,repos,state});
    return;
  }
  if(tab==="reviews"){
    const pull=p=>line(name(p.repo)+" · "+(p.number?"PR #"+p.number:"Pull request"),
      p.day+" · "+(p.merged?"Merged":p.closed?"Closed":p.closed===false?"Open":"Unmerged")+" · "+
      (p.wait===null?"No external review":p.wait+" min to first review"));
    html=cards([["Opened",cur.pulls,prev.pulls+" previously"],["Merged",cur.merged,"Of PRs opened"],
      ["Reviewed",cur.reviewed,"By another contributor"],["Median wait",cur.review_minutes,"Minutes to first review"]])+
      block("Pull requests",r.pulls.length?r.pulls.slice(0,100).map(pull).join("")+
        `<p>Showing ${Math.min(100,r.pulls.length)} of ${r.pulls.length} PRs opened in the selected period.</p>`:
        "<p>No pull requests opened in this selection. Try All contributors or a longer date range.</p>")+
      block("Reviews submitted · "+r.reviews.length,r.reviews.slice(0,100).map(p=>line(name(p.repo),
        p.day+(p.number?" · PR #"+p.number:""))).join("")+
        "<p>Up to 100 recent submissions on PRs opened within the imported history. Older snapshots may lack PR numbers.</p>");
  } else if(tab==="deployments"){
    html=`<p>All contributors and environments. Workflow runs and GitHub deployment records are counted separately by creation date.</p>`;
    for(const key of ["runs","deployments"]){
      const d=r.delivery[key];
      if(d.missing) {
        html+=block(r.labels[key]+" · Unavailable",`<p>${d.enabled?
          "Data unavailable for "+d.missing+" repositories. Check read permissions and rate limits or narrow the repository filter.":
          "Open Repositories, enable Actions and deployments, then sync with read-only permissions."}</p>`);
        continue;
      }
      const counts=d.counts;
      html+=block(r.labels[key],`<p>${cur[key]} total · ${prev[key]} previously · ${counts.success||0} successful ·
        ${counts.failure||0} failed · ${counts.other||0} other or pending</p>
        ${d.rows.map(x=>line(name(x.repo),safe(x.day)+" · "+safe(x.state))).join("")}
        <small>Latest 50 records at sync time. Other includes cancelled, inactive and unknown states.</small>`);
    }
  } else if(tab==="ml"){
    html=block("Coverage across all contributors",`<p>${r.history} complete days imported. Volume thresholds are preliminary.
      GitHub data has not been used to train models. Choose a longer history under Repositories to check more dates.</p>`);
    for(const b of r.breakdown){
      const {values,minimum,needed,ready}=b.coverage;
      html+=block(name(b.id),`<p>${ready?"All volume thresholds met":"More data needed"}</p>`+
        Object.entries({history:"Days since earliest commit",active:"Active commit days",commits:"Commits"}).map(([k,title])=>
        `<div class="gh-gauge"><span>${title}</span><meter min="0" max="${minimum[k]}" value="${Math.min(values[k],minimum[k])}" aria-label="${title}"></meter>
         <small>${values[k]} / ${minimum[k]} · ${needed[k]} needed</small></div>`).join(""));
    }
  } else if(tab==="insights"){
    html=block("Alerts · "+r.alerts.length,r.alerts.map(a=>`<div class="gh-row"><a class="text-link"
       href="${route(a.view,params)}">${safe(a.title)} ↗</a><p>${safe(a.detail)}</p></div>`).join("")||
       "<p>No rules triggered on available data. Delivery alerts require a delivery sync.</p>")+
      block("Activity trend",chart(r.series)+["commits","active","pulls","reviews","issues"].map(k=>line(r.labels[k],
        prev[k]+" → "+cur[k])).join(""))+
      block("Last commit · all contributors",r.breakdown.map(b=>line(name(b.id),b.last_commit?
        b.last_commit+" · "+b.idle+" days before snapshot":"No commit in imported history")).join(""));
  } else if(tab==="chat"){
    html=block("Ask about GitHub",`<p>${state.qwen?"Qwen · Local aggregate mode":"Verified calculations · Model off"} ·
      Questions are matched locally. Only approved counts and dates can reach Qwen.</p>
      <div class="gh-controls">${["How did commits change?","Which repo has the most commits?","How many reviews?",
      "How many workflow runs failed?"].map(q=>`<button class="gh-btn" data-ask="${q}">${q}</button>`).join("")}</div>
      <div id="gh-thread" role="log" aria-label="GitHub conversation"></div>
      <form id="gh-chat"><input required maxlength="256" autocomplete="off" aria-label="GitHub question"
        placeholder="Ask about a metric in this window…"><button class="primary">Send</button></form>
      <small>Use the filters above to change scope. Changing scope clears this conversation. Keep secrets out of questions.</small>`);
  }
  target.innerHTML=header+html;
  if(tab!=="chat") return;
  const form=$("#gh-chat"), input=form.querySelector("input"), thread=$("#gh-thread");
  async function ask(text){
    if(input.disabled||!text) return;
    if(/github_pat_|gh[pousr]_|bearer\s|password\s*[:=]/i.test(text)){
      input.value=""; input.placeholder="Remove credentials and try again."; return;
    }
    input.disabled=form.querySelector("button").disabled=true;
    input.value="";
    const msg=document.createElement("div");
    msg.className="gh-row";
    msg.textContent="Checking evidence…";
    thread.append(msg);
    try{
      const a=await api({...params,action:"chat",question:text});
      if(!msg.isConnected) return;
      msg.innerHTML=`<small>You · ${safe(text)}</small><p class="gh-answer-text">${safe(a.text)}</p>
        ${(a.leaders||[]).map(k=>`<b>${name(k)}</b>`).join(" · ")}
        <small>${safe(a.mode)} · ${safe(a.synced.slice(0,16))} UTC</small>
        <details><summary>Report evidence</summary><p>${a.previous_start} – ${a.previous_end} vs ${a.start} – ${a.end}</p>
        ${a.facts.map(f=>line(r.labels[f.metric],show(f.previous)+" → "+show(f.current))).join("")}
        ${(a.ranking||[]).map(([id,total])=>line(name(id),total)).join("")}
        <a class="text-link" href="${route(/workflow|deploy/i.test(text)?"deployments":"overview",params)}">Open report ↗</a></details>`;
    }catch{msg.textContent="Unable to verify this question. Check the filters and refresh the report.";}
    finally{
      input.disabled=form.querySelector("button").disabled=false;
      thread.scrollTop=thread.scrollHeight;
      if(input.isConnected) input.focus({preventScroll:true});
    }
  }
  form.onsubmit=e=>{e.preventDefault();ask(input.value.trim());};
  for(const button of target.querySelectorAll("[data-ask]")) button.onclick=()=>ask(button.dataset.ask);
}
