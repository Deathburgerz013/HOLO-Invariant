"""Read-only presentation of bounded repository progress history observations."""

CSS = r"""
#progress-panel{position:relative;margin:20px 24px;padding:18px;border:1px solid var(--line);border-radius:16px;background:var(--surface);min-width:0}
#progress-panel[hidden],#progress-result[hidden],#progress-output[hidden],#progress-detail[hidden]{display:none}
.progress-header,.progress-controls{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px}
.progress-header h2,.progress-card h3{margin:0}
.progress-card{min-width:0;margin-top:14px;padding:16px;border:1px solid var(--line);border-radius:12px;background:var(--field)}
.progress-inputs{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:12px 0}
.progress-inputs input{font:13px/1.5 monospace;margin-top:5px}
.progress-controls label{flex:1;min-width:180px}
.progress-controls select{margin-top:4px}
.progress-scroll{overflow-x:auto;max-width:100%;border:1px solid var(--line);border-radius:10px;margin:12px 0;background:var(--surface)}
#progress-chart{display:block;color:var(--ink)}
.progress-axis{stroke:var(--line);stroke-width:1}
.progress-label{fill:var(--muted);font:11px system-ui,sans-serif}
.progress-point{stroke:var(--ink);stroke-width:1}
.progress-gap{fill:none;stroke:var(--error);stroke-width:2;stroke-dasharray:3 2}
.progress-unavailable{stroke:var(--muted);stroke-width:2;fill:none}
#progress-summary{margin:8px 0;color:var(--accent);font-weight:600}
#progress-legend{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0}
.progress-key{display:inline-flex;align-items:center;gap:6px;font-size:12px;overflow-wrap:anywhere}
.progress-swatch{width:12px;height:12px;flex-shrink:0;border:1px solid var(--ink);border-radius:50%}
.progress-details{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:12px}
#progress-observations,#progress-other{display:flex;flex-direction:column;gap:6px;max-height:320px;overflow:auto;margin-top:8px}
#progress-observations button,#progress-other button{text-align:left;padding:8px 10px;overflow-wrap:anywhere;font-size:12px}
#progress-observations button[aria-pressed="true"],#progress-other button[aria-pressed="true"]{border-color:var(--accent)}
#progress-detail,#progress-output{max-height:420px;overflow:auto;margin:8px 0 0;white-space:pre-wrap;overflow-wrap:anywhere}
#progress-panel p,#progress-status{overflow-wrap:anywhere}
@media(max-width:760px){#progress-panel{margin:12px;padding:12px}.progress-details,.progress-inputs{grid-template-columns:minmax(0,1fr)}.progress-card{padding:12px}}
"""

HTML = r"""
<section id="progress-panel" aria-labelledby="progress-heading" hidden>
  <div class="progress-header">
    <div><h2 id="progress-heading" tabindex="-1">Progress</h2><p class="small">Repository observation history</p></div>
    <button id="progress-close" type="button">Close</button>
  </div>
  <div class="progress-card">
    <h3>Inspect a first-parent range</h3>
    <p class="small">Launch EnvPath with --progress-archive and a local archive directory. Enter full lowercase Git commit hashes from the launch repository.</p>
    <div class="progress-inputs">
      <label for="progress-base">Base commit<input id="progress-base" autocomplete="off" spellcheck="false" maxlength="64" placeholder="Full base SHA"></label>
      <label for="progress-head">Head commit<input id="progress-head" autocomplete="off" spellcheck="false" maxlength="64" placeholder="Full head SHA"></label>
    </div>
    <button id="progress-run" type="button">Inspect history</button>
    <p id="progress-status" role="status">Supply a commit range to begin.</p>
  </div>
  <div id="progress-result" hidden>
    <div class="progress-card">
      <h3>Reported observations</h3>
      <p id="progress-summary"></p>
      <div class="progress-controls">
        <label for="progress-environment">Reported environment<select id="progress-environment"></select></label>
        <label for="progress-metric">Measurement<select id="progress-metric">
          <option value="no_failure_error_or_skip">Rows without failure, error or skip</option>
          <option value="failure">Failure rows</option><option value="error">Error rows</option>
          <option value="skipped">Skipped rows</option><option value="xfail_marker">Xfail markers</option>
          <option value="collection_skip_marker">Collection skip markers</option>
          <option value="reported_added_count">Added collection identities</option>
          <option value="reported_missing_count">Missing collection identities</option>
        </select></label>
      </div>
      <div id="progress-legend"></div>
      <div class="progress-scroll" tabindex="0" aria-label="Scrollable commit observation graph">
        <svg id="progress-chart" role="img" aria-label="Reported measurements by adjacent commit transition"></svg>
      </div>
      <p class="small">Circles: individual reported measurements. Dashed squares: missing exact edge receipts. Crosses below the measurement axis: unavailable values, not zero. Points can overlap; no lines or averages imply equivalence across receipts or environments.</p>
      <p class="small">Counts are reported observations, not verified execution or semantic progress. Separate receipts retain separate identities.</p>
    </div>
    <div class="progress-card progress-details">
      <div><h3>Adjacent transitions and receipts</h3><div id="progress-observations"></div>
        <h3>Outside the selected adjacent range</h3><div id="progress-other"></div>
      </div>
      <div><h3>Selected receipt</h3><p id="progress-detail-status" class="small">Select a receipt to inspect its exact summary.</p><pre id="progress-detail" tabindex="0" hidden></pre></div>
    </div>
    <div class="progress-card"><h3>Complete history JSON</h3><p class="small">No acceptance, truth claim, retained write, or execution authority.</p><pre id="progress-output" tabindex="0" hidden></pre></div>
  </div>
</section>
"""

JS = r"""
const progressWorkspace = (() => {
  const get = id => document.getElementById(id);
  const panel=get('progress-panel'), button=get('progress-open'), base=get('progress-base'), head=get('progress-head');
  const run=get('progress-run'), status=get('progress-status'), result=get('progress-result'), output=get('progress-output');
  const detail=get('progress-detail'), detailStatus=get('progress-detail-status'), chart=get('progress-chart');
  const observations=get('progress-observations'), other=get('progress-other'), summary=get('progress-summary');
  const environment=get('progress-environment'), metric=get('progress-metric'), legend=get('progress-legend');
  const sha=value=>typeof value==='string' && /^(?:[0-9a-f]{40}|[0-9a-f]{64})$/.test(value);
  const digest=value=>typeof value==='string' && /^[0-9a-f]{64}$/.test(value);
  const count=value=>Number.isSafeInteger(value)&&value>=0;
  const envKey=o=>JSON.stringify([o.reported_environment.platform,o.reported_environment.python,o.reported_environment.machine]);
  const envLabel=k=>JSON.parse(k).join(' · ');
  const runtimeKeys=['no_failure_error_or_skip','failure','error','skipped','xfail_marker'];
  const colors=['#7bb7fa','#f2b66d','#77cea1','#cf9bfa','#ed8ca3','#64c6d0','#d7c977','#a5a9ff'];
  let revision=0, report=null, environments=[];
  function clear() {
    report=null; environments=[];
    result.hidden=output.hidden=detail.hidden=true;
    output.textContent=detail.textContent=summary.textContent='';
    chart.replaceChildren(); observations.replaceChildren(); other.replaceChildren();
    environment.replaceChildren(); legend.replaceChildren();
    detailStatus.textContent='Select a receipt to inspect its exact summary.';
  }
  function invalidate(message) {
    revision++; clear(); run.disabled=false; status.textContent=message;
  }
  function show(on) {
    panel.hidden=!on;
    button.setAttribute('aria-expanded',String(on));
    if(on) get('progress-heading').focus();
    else invalidate('Inspect again to refresh the history.');
  }
  function validate(value, start, end) {
    const fail=()=>{throw Error('Unexpected progress history result');};
    if(!value || value.type!=='repository_progress_history' || value.version!==1 ||
       value.base_commit!==start || value.head_commit!==end || value.comparison_scope!=='FIRST_PARENT_ADJACENT_EDGES' ||
       value.accepted!==false || value.truth_claimed!==false || value.write_authority!=='NONE' ||
       value.execution_authority!=='NONE' || value.semantic_progress!=='NOT_EVALUATED' ||
       value.capability_change!=='NOT_EVALUATED' || !digest(value.history_sha256) ||
       !Array.isArray(value.edges) || value.edges.length>1024 ||
       !Array.isArray(value.other_receipts) || !count(value.archive_receipts) || value.archive_receipts>1024 ||
       !count(value.archive_bytes) || !count(value.missing_edge_count)) fail();
    const seen=new Set();
    let bytes=0, parent=start, missing=0;
    function observation(o) {
      if(!o || !digest(o.raw_sha256) || !digest(o.receipt_sha256) || seen.has(o.raw_sha256) ||
         !count(o.bytes) || (o.base_commit!==null&&!sha(o.base_commit)) || !sha(o.head_commit) ||
         !o.reported_environment || !['platform','python','machine'].every(k=>typeof o.reported_environment[k]==='string'&&o.reported_environment[k].length<=128) ||
         !['RECORDED_ROWS','UNAVAILABLE','NOT_SUPPLIED'].includes(o.reported_runtime_status) ||
         !['success','failure','cancelled','skipped','unknown'].includes(o.reported_run_outcome)) fail();
      if(o.reported_runtime_status==='RECORDED_ROWS' &&
         (!o.reported_runtime_counts || !runtimeKeys.every(k=>count(o.reported_runtime_counts[k])) ||
          ('collection_skip_marker' in o.reported_runtime_counts&&!count(o.reported_runtime_counts.collection_skip_marker)) ||
          !count(o.reported_runtime_row_count) || !digest(o.reported_junit_sha256))) fail();
      for(const k of ['reported_added_count','reported_missing_count']) if(k in o&&!count(o[k])) fail();
      seen.add(o.raw_sha256); bytes+=o.bytes;
    }
    for(const edge of value.edges) {
      if(!edge || edge.base_commit!==parent || !sha(edge.head_commit) ||
         !Array.isArray(edge.observations) || edge.observations.length>1024 ||
         !['RECEIPT_PRESENT','NO_ARCHIVED_RECEIPT'].includes(edge.coverage) ||
         (edge.coverage==='RECEIPT_PRESENT')!==Boolean(edge.observations.length)) fail();
      if(!edge.observations.length) missing++;
      for(const o of edge.observations) {
        observation(o);
        if(o.base_commit!==edge.base_commit || o.head_commit!==edge.head_commit) fail();
      }
      if(edge.distinct_receipt_hashes!==new Set(edge.observations.map(o=>o.receipt_sha256)).size) fail();
      parent=edge.head_commit;
    }
    for(const o of value.other_receipts) observation(o);
    if(parent!==end || missing!==value.missing_edge_count || seen.size!==value.archive_receipts || bytes!==value.archive_bytes) fail();
  }
  function svg(tag,attrs,content) {
    const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
    for(const [key,value] of Object.entries(attrs)) node.setAttribute(key,String(value));
    if(content!==undefined) node.textContent=content;
    chart.append(node);
    return node;
  }
  function color(key) {return colors[environments.indexOf(key)%colors.length];}
  function measurement(o) {
    if(metric.value.startsWith('reported_')) return count(o[metric.value])?o[metric.value]:null;
    if(o.reported_runtime_status!=='RECORDED_ROWS') return null;
    const n=o.reported_runtime_counts[metric.value];
    return count(n)?n:null;
  }
  function draw() {
    chart.replaceChildren(); legend.replaceChildren();
    if(!report) return;
    const filtered=o=>!environment.value||envKey(o)===environment.value;
    const rows=report.edges.flatMap((e,i)=>e.observations.filter(filtered).map(o=>({i,o,n:measurement(o)})));
    for(const key of environments.filter(k=>!environment.value||k===environment.value)) {
      const keyNode=el('span',undefined,'progress-key'), swatch=el('span',undefined,'progress-swatch');
      swatch.style.backgroundColor=color(key); keyNode.append(swatch,document.createTextNode(envLabel(key))); legend.append(keyNode);
    }
    const width=Math.max(760,report.edges.length*78+110), height=320, left=65, right=width-35, top=25, bottom=225;
    chart.setAttribute('width',width);chart.setAttribute('height',height);chart.setAttribute('viewBox','0 0 '+width+' '+height);
    const x=i=>left+(i+.5)*(right-left)/Math.max(1,report.edges.length);
    const numbers=rows.filter(r=>r.n!==null).map(r=>r.n);
    let low=numbers.length?Math.min(...numbers):0, high=numbers.length?Math.max(...numbers):1;
    if(low===high){low=Math.max(0,low-1);high++;}
    const y=n=>bottom-(n-low)/(high-low)*(bottom-top);
    if(numbers.length) {
      for(const n of new Set(Array.from({length:5},(_,i)=>Math.round(low+(high-low)*i/4)))) {
        svg('line',{x1:left,x2:right,y1:y(n),y2:y(n),class:'progress-axis'});
        svg('text',{x:left-8,y:y(n)+4,'text-anchor':'end',class:'progress-label'},n.toLocaleString());
      }
    } else svg('text',{x:left,y:top+15,class:'progress-label'},'No reported values for this selection');
    svg('line',{x1:left,x2:right,y1:bottom+15,y2:bottom+15,class:'progress-axis'});
    svg('text',{x:8,y:bottom+32,class:'progress-label'},'Missing');
    svg('text',{x:8,y:bottom+51,class:'progress-label'},'No value');
    report.edges.forEach((edge,i)=>{
      const cx=x(i);
      svg('text',{x:cx,y:height-15,'text-anchor':'middle',class:'progress-label'},edge.head_commit.slice(0,7));
      if(!edge.observations.length) {
        const node=svg('rect',{x:cx-6,y:bottom+22,width:12,height:12,class:'progress-gap'});
        const title=document.createElementNS('http://www.w3.org/2000/svg','title');title.textContent='No exact receipt for '+edge.head_commit;node.append(title);
      }
    });
    for(const row of rows) {
      const cx=x(row.i), o=row.o, label=envLabel(envKey(o))+' · '+o.raw_sha256+' · '+(row.n===null?'Unavailable':row.n);
      let node;
      if(row.n===null) node=svg('path',{d:'M '+(cx-5)+' '+(bottom+40)+' l 10 10 m -10 0 l 10 -10',class:'progress-unavailable'});
      else node=svg('circle',{cx,cy:y(row.n),r:5,fill:color(envKey(o)),class:'progress-point','data-value':row.n});
      const title=document.createElementNS('http://www.w3.org/2000/svg','title');title.textContent=label;node.append(title);
    }
  }
  function receiptButton(o,container) {
    const item=el('button',o.head_commit.slice(0,7)+' · '+envLabel(envKey(o))+' · '+o.reported_run_outcome+' · '+o.reported_runtime_status+' · '+o.raw_sha256.slice(0,12));
    item.type='button';item.setAttribute('aria-pressed','false');
    item.onclick=()=>{
      for(const b of [...observations.querySelectorAll('button'),...other.querySelectorAll('button')]) b.setAttribute('aria-pressed',String(b===item));
      detail.textContent=JSON.stringify(o,null,2);detail.hidden=false;detailStatus.textContent='Selected reported receipt · '+o.raw_sha256;
    };
    container.append(item);
  }
  function render(value) {
    report=value;
    const adjacent=value.edges.flatMap(e=>e.observations);
    environments=[...new Set(adjacent.map(envKey))].sort();
    environment.append(el('option','All reported environments'));
    environment.firstChild.value='';
    for(const key of environments) {const option=el('option',envLabel(key));option.value=key;environment.append(option);}
    summary.textContent=value.edges.length+' transitions · '+(value.edges.length-value.missing_edge_count)+' covered · '+value.missing_edge_count+' missing · '+adjacent.length+' adjacent receipts · '+value.other_receipts.length+' outside range';
    for(const edge of value.edges) {
      observations.append(el('div',edge.base_commit.slice(0,7)+' → '+edge.head_commit.slice(0,7)+' · '+edge.coverage,'small'));
      for(const o of edge.observations) receiptButton(o,observations);
    }
    for(const o of value.other_receipts) receiptButton(o,other);
    if(!value.other_receipts.length) other.append(el('p','None','small'));
    output.textContent=JSON.stringify(value,null,2);
    draw();result.hidden=output.hidden=false;
  }
  base.addEventListener('input',()=>invalidate('Commit range changed. Inspect again.'));
  head.addEventListener('input',()=>invalidate('Commit range changed. Inspect again.'));
  environment.onchange=metric.onchange=draw;
  run.onclick=async()=>{
    if(panel.hidden)return;
    const start=base.value.trim(),end=head.value.trim();
    invalidate('');
    if(!sha(start)||!sha(end)){status.textContent='Supply two full lowercase commit hashes.';return;}
    const current=revision;run.disabled=true;status.textContent='Inspecting the configured local archive…';
    try {
      const value=await api('progress-history',{base_sha:start,head_sha:end});
      if(current!==revision||panel.hidden)return;
      validate(value,start,end);render(value);status.textContent='Inspection complete · not retained.';
    } catch(error) {
      if(current!==revision)return;
      clear();status.textContent='Inspection failed. '+error.message;
    } finally {if(current===revision) run.disabled=false;}
  };
  return {panel,button,show};
})();
"""
