"""Read-only browser presentation of the operator-configured Spine Library."""

CSS = r"""
#library-panel{position:relative;margin:20px 24px;padding:18px;border:1px solid var(--line);border-radius:16px;background:var(--surface);min-width:0}
#library-panel [hidden],#library-panel[hidden]{display:none}
.library-header,.library-actions{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px}
.library-header h2,.library-card h3{margin:0}
.library-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.5fr);gap:12px}
.library-card{min-width:0;margin-top:14px;padding:16px;border:1px solid var(--line);border-radius:12px;background:var(--field);overflow-wrap:anywhere}
#library-commit{font:12px/1.5 monospace;overflow-wrap:anywhere;display:block;margin:6px 0 12px}
#library-paths,#library-documents{display:flex;flex-direction:column;gap:6px;max-height:260px;overflow:auto;margin:10px 0}
#library-paths label{display:flex;align-items:flex-start;gap:8px;min-width:0;padding:7px;border:1px solid var(--line);border-radius:8px;overflow-wrap:anywhere}
#library-paths input[type=checkbox]{width:16px;height:16px;margin:2px 0 0;flex:none;accent-color:var(--accent)}
#library-documents button{text-align:left;overflow-wrap:anywhere}
#library-documents button[aria-pressed=true]{border-color:var(--accent)}
#library-panel pre{max-height:360px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;margin:8px 0}
#library-query{margin:6px 0 10px}
#library-limit{max-width:120px;margin:6px 0 10px}
#library-mode{margin:6px 0 10px}
#library-matches{display:grid;gap:8px}
.library-match{padding:12px;border:1px solid var(--line);border-radius:10px;min-width:0;background:var(--surface)}
.library-match h4{margin:0 0 6px}
.library-hash{font:12px/1.5 monospace;overflow-wrap:anywhere;color:var(--muted)}
#library-index-summary,#library-retrieval-summary{color:var(--accent);font-weight:600}
@media(max-width:760px){#library-panel{margin:12px;padding:12px}.library-grid{grid-template-columns:1fr}.library-card{padding:12px}}
"""

HTML = r"""
<section id="library-panel" aria-labelledby="library-heading" hidden>
  <div class="library-header"><div><h2 id="library-heading" tabindex="-1">Library</h2><p class="small">Recorded Spine sources · read-only</p></div><button id="library-close" type="button">Close</button></div>
  <div class="library-grid">
    <div>
      <div class="library-card">
        <h3>Configured sources</h3>
        <p class="small">Launch from the repository with --library-commit and repeated --library-path options.</p>
        <span class="small">Pinned commit</span><code id="library-commit">Unavailable</code>
        <div id="library-paths" aria-label="Permitted Spine paths"></div>
        <label for="library-mode">Index mode<select id="library-mode" disabled><option value="documents" selected>Documents</option><option value="compartments">Rail compartments</option></select></label>
        <p id="library-mode-note" class="small">Document-level lexical retrieval.</p>
        <div class="library-actions"><button id="library-index-run" type="button" disabled>Build index</button><button id="library-check-run" type="button" disabled>Check index</button></div>
        <p id="library-status" role="status">Open Library to load the configured scope.</p>
      </div>
      <div class="library-card">
        <h3>Search indexed Spines</h3>
        <label for="library-query">Query<input id="library-query" maxlength="200" spellcheck="false" autocomplete="off" disabled></label>
        <label for="library-limit">Maximum matches<select id="library-limit" disabled><option value="1">1</option><option value="3">3</option><option value="5" selected>5</option><option value="10">10</option><option value="12">12</option></select></label>
        <button id="library-retrieve-run" type="button" disabled>Retrieve</button>
        <p class="small">Retrieval reconstructs the selected index and checks its receipt identity.</p>
      </div>
    </div>
    <div>
      <div id="library-index-result" class="library-card" hidden>
        <h3>Indexed documents</h3><p id="library-index-summary"></p><p id="library-index-hash" class="library-hash"></p>
        <div id="library-documents"></div>
        <h3>Selected source metadata</h3><pre id="library-document-detail" tabindex="0"></pre>
        <h3>Complete index receipt</h3><pre id="library-index-output" tabindex="0" hidden></pre>
      </div>
      <div id="library-retrieval-result" class="library-card" hidden>
        <h3>Retrieved excerpts</h3><p id="library-retrieval-summary"></p>
        <p class="small">Lexical matches, not independently authenticated claims or complete semantic coverage.</p>
        <div id="library-matches"></div>
        <h3>Complete retrieval receipt</h3><pre id="library-retrieval-output" tabindex="0" hidden></pre>
      </div>
      <p class="small">No automatic retention, acceptance, truth claim, write authority or execution authority.</p>
    </div>
  </div>
</section>
"""

JS = r"""
const libraryWorkspace = (() => {
  const get=id=>document.getElementById(id);
  const panel=get('library-panel'), button=get('library-open'), status=get('library-status');
  const paths=get('library-paths'), commit=get('library-commit'), query=get('library-query'), limit=get('library-limit');
  const run=get('library-index-run'), check=get('library-check-run'), retrieve=get('library-retrieve-run'), mode=get('library-mode');
  const railMode=()=>mode.value==='compartments';
  const indexOutput=get('library-index-output'), retrievalOutput=get('library-retrieval-output');
  const documents=get('library-documents'), matches=get('library-matches'), detail=get('library-document-detail');
  let revision=0, busy=false, scope=null, receipt=null;
  const sha=v=>typeof v==='string'&&/^(?:[a-f0-9]{40}|[a-f0-9]{64})$/.test(v);
  const digest=v=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v);
  const denied=v=>v&&v.accepted===false&&v.truth_claimed===false&&v.write_authority==='NONE'&&v.execution_authority==='NONE';
  const count=v=>Number.isSafeInteger(v)&&v>=0;
  const fail=()=>{throw Error('Unexpected Library result');};
  const samePaths=(a,b)=>Array.isArray(a)&&a.length===b.length&&new Set(a).size===a.length&&a.every(p=>b.includes(p));
  const span=s=>s&&count(s.start_offset)&&count(s.end_offset)&&s.start_offset<=s.end_offset&&count(s.start_line)&&count(s.end_line)&&s.start_line<=s.end_line;
  const selected=()=>Array.from(paths.querySelectorAll('input:checked'),node=>node.value);
  function sync(){
    mode.disabled=!scope;
    run.disabled=busy||!scope||!selected().length;
    check.disabled=busy||!receipt;
    query.disabled=limit.disabled=!receipt;
    retrieve.disabled=busy||!receipt||!query.value.trim();
  }
  function clearRetrieval(){
    get('library-retrieval-result').hidden=retrievalOutput.hidden=true;
    retrievalOutput.textContent=get('library-retrieval-summary').textContent='';
    matches.replaceChildren();
  }
  function clearIndex(){
    receipt=null; clearRetrieval();
    get('library-index-result').hidden=indexOutput.hidden=true;
    indexOutput.textContent=detail.textContent=get('library-index-summary').textContent=get('library-index-hash').textContent='';
    documents.replaceChildren();
  }
  function invalidate(message,all=true){
    revision++; busy=false;
    if(all) clearIndex(); else clearRetrieval();
    status.textContent=message; sync();
  }
  function validateScope(value){
    if(!denied(value)||value.type!=='envpath_library_scope'||value.version!==1||!sha(value.commit)||
       !Array.isArray(value.paths)||!value.paths.length||value.paths.length>64||
       new Set(value.paths).size!==value.paths.length||!value.paths.every(p=>typeof p==='string'&&p.length>0&&Array.from(p).length<=256)) fail();
  }
  function validateIndex(value,selection){
    if(!denied(value)||value.type!=='bounded_committed_spine_library'||value.version!==1||
       value.scope!=='EXPLICIT_COMMITTED_BLOBS'||value.commit!==scope.commit||!digest(value.receipt_sha256)||
       !Array.isArray(value.objects)||!samePaths(value.objects.map(o=>o?.path),selection)||
       !value.objects.every(o=>sha(o.object_id)&&o.object_id.length===scope.commit.length&&['100644','100755'].includes(o.mode))) fail();
    const index=value.index;
    if(!denied(index)||index.type!=='bounded_spine_library_index'||index.version!==1||index.scope!=='SUPPLIED_SPINE_BYTES'||
       index.source_authenticity!=='NOT_EVALUATED'||index.admission_status!=='NOT_EVALUATED'||!digest(index.index_sha256)||
       !Array.isArray(index.documents)||!samePaths(index.documents.map(d=>d?.path),selection)||
       index.document_count!==selection.length||!count(index.total_source_bytes)||index.total_source_bytes>8388608) fail();
    let bytes=0;
    for(const d of index.documents){
      if(!count(d.bytes)||!d.bytes||d.bytes>1048576||!digest(d.source_sha256)||!span(d.header_span)||
         !Array.isArray(d.sections)||d.sections.length>256||!Array.isArray(d.warnings)||!d.warnings.every(w=>typeof w==='string')) fail();
      for(const [i,s] of d.sections.entries())
        if(!s||s.index!==i||typeof s.title!=='string'||!Number.isInteger(s.level)||s.level<1||s.level>6||!digest(s.sha256)||!span(s.span)) fail();
      bytes+=d.bytes;
    }
    if(bytes!==index.total_source_bytes) fail();
  }
  function validateRetrieval(value,source,text,n){
    if(!denied(value)||value.type!=='bounded_committed_spine_library_retrieval'||value.version!==1||
       value.commit!==source.commit||value.library_sha256!==source.receipt_sha256||!digest(value.receipt_sha256)) fail();
    const r=value.retrieval;
    if(!denied(r)||r.type!=='bounded_spine_library_retrieval'||r.version!==1||
       r.index_sha256!==source.index.index_sha256||!digest(r.receipt_sha256)) fail();
    const o=r.observation, manifest=new Map(source.index.documents.map(d=>[d.path,d.source_sha256]));
    if(!denied(o)||o.type!=='evidence_bound_retrieval_observation'||o.version!==3||o.query!==text||o.limit!==n||
       o.semantic_completeness_claimed!==false||!digest(o.observation_hash)||!Array.isArray(o.document_manifest)||
       o.document_manifest.length!==manifest.size||!o.document_manifest.every(row=>Array.isArray(row)&&row.length===2&&manifest.get(row[0])===row[1])||
       new Set(o.document_manifest.map(row=>row[0])).size!==manifest.size||
       !count(o.total_matches)||o.total_matches>manifest.size||!Array.isArray(o.results)||o.results.length!==Math.min(n,o.total_matches)||
       o.returned_matches!==o.results.length||o.truncated!==(o.total_matches>o.results.length)||
       !Array.isArray(o.matched_paths)||o.matched_paths.length!==o.total_matches||new Set(o.matched_paths).size!==o.total_matches||
       !o.matched_paths.every(p=>manifest.has(p))||new Set(o.results.map(r=>r?.path)).size!==o.results.length) fail();
    for(const m of o.results)
      if(!m||!o.matched_paths.includes(m.path)||manifest.get(m.path)!==m.content_hash||typeof m.snippet!=='string'||
         !Number.isFinite(m.score)||!Array.isArray(m.evidence)||!m.evidence.every(e=>typeof e==='string')) fail();
  }
  const offsetSpan=s=>s&&count(s.start_offset)&&count(s.end_offset)&&s.start_offset<s.end_offset;
  const byteSpan=s=>offsetSpan(s)&&count(s.start_byte)&&count(s.end_byte)&&s.start_byte<s.end_byte&&
    s.start_byte>=s.start_offset&&s.end_byte>=s.end_offset;
  const linesIn=(a,lo,hi)=>Array.isArray(a)&&a.every((n,i)=>Number.isSafeInteger(n)&&n>=lo&&n<=hi&&(!i||n>a[i-1]));
  function validateRailIndex(value,selection){
    if(!denied(value)||value.type!=='bounded_committed_rail_library'||value.version!==1||
       value.scope!=='EXPLICIT_COMMITTED_COMPARTMENTS'||value.commit!==scope.commit||!digest(value.receipt_sha256)||!digest(value.library_sha256)||
       !Array.isArray(value.objects)||!samePaths(value.objects.map(o=>o?.path),selection)||
       !value.objects.every(o=>sha(o.object_id)&&o.object_id.length===scope.commit.length&&['100644','100755'].includes(o.mode))) fail();
    const index=value.rail_index;
    if(!denied(index)||index.type!=='bounded_rail_library_index'||index.version!==1||index.scope!=='SUPPLIED_SPINE_COMPARTMENTS'||
       index.source_authenticity!=='NOT_EVALUATED'||index.rail_grammar_status!=='NOT_EVALUATED'||index.admission_status!=='NOT_EVALUATED'||
       !digest(index.index_sha256)||!digest(index.library_index_sha256)||
       !Array.isArray(index.documents)||!samePaths(index.documents.map(d=>d?.path),selection)||
       index.document_count!==selection.length||!count(index.frame_count)||index.frame_count>4096) fail();
    let bytes=0, frames=0;
    for(const d of index.documents){
      if(!count(d.bytes)||!d.bytes||d.bytes>1048576||!digest(d.source_sha256)||
         typeof d.rail_present!=='boolean'||typeof d.rail_continuous!=='boolean'||
         !linesIn(d.unframed_lines_after_rail_start,1,16384)||!Array.isArray(d.warnings)||!d.warnings.every(w=>typeof w==='string')||
         !Array.isArray(d.frames)||d.frames.length>1024) fail();
      let lastLine=0,lastOffset=0,lastByte=0;
      for(const [i,f] of d.frames.entries()){
        if(!f||f.index!==i||!digest(f.frame_id)||!digest(f.raw_sha256)||!span(f.span)||!byteSpan(f.span)||
           f.source_start_line!==f.span.start_line||f.source_end_line!==f.span.end_line||
           f.source_start_line<=lastLine||f.source_end_line>16384||f.span.start_offset<lastOffset||
           f.span.start_byte<lastByte||f.span.end_byte>d.bytes||
           !linesIn(f.rail_line_numbers,f.source_start_line,f.source_end_line)||!f.rail_line_numbers.length||
           !linesIn(f.detached_lines,f.source_start_line,f.source_end_line)||
           JSON.stringify(f.detached_lines)!==JSON.stringify(d.unframed_lines_after_rail_start.filter(n=>n>=f.source_start_line&&n<=f.source_end_line))||
           f.frame_status!==(f.detached_lines.length?'CONTAINS_DETACHED_TEXT':'RAIL_ONLY')) fail();
        lastLine=f.source_end_line; lastOffset=f.span.end_offset; lastByte=f.span.end_byte;
      }
      bytes+=d.bytes; frames+=d.frames.length;
    }
    if(bytes>8388608||frames!==index.frame_count) fail();
  }
  function validateRailRetrieval(value,source,text,n){
    if(!denied(value)||value.type!=='bounded_committed_rail_library_retrieval'||value.version!==1||
       value.commit!==source.commit||value.rail_library_sha256!==source.receipt_sha256||!digest(value.receipt_sha256)) fail();
    const r=value.retrieval,index=source.rail_index;
    if(!denied(r)||r.type!=='bounded_rail_library_retrieval'||r.version!==1||
       r.rail_index_sha256!==index.index_sha256||!digest(r.receipt_sha256)||r.query!==text||r.limit!==n||
       r.match_rule!=='FIRST_CASE_INSENSITIVE_LITERAL_PER_FRAME'||r.semantic_completeness_claimed!==false||
       !count(r.total_matches)||r.total_matches>index.frame_count||!Array.isArray(r.matches)||
       r.matches.length!==Math.min(n,r.total_matches)||r.returned_matches!==r.matches.length||
       r.truncated!==(r.total_matches>r.matches.length)) fail();
    const docs=new Map(index.documents.map((d,i)=>[d.path,{d,i}]));
    let lastDoc=-1,lastFrame=-1;
    for(const m of r.matches){
      const entry=docs.get(m?.path), f=entry?.d.frames[m?.frame?.index];
      if(!f||entry.d.source_sha256!==m.source_sha256||JSON.stringify(f)!==JSON.stringify(m.frame)||
         entry.i<lastDoc||(entry.i===lastDoc&&f.index<=lastFrame)||
         !byteSpan(m.match_span)||!offsetSpan(m.excerpt_span)||typeof m.excerpt!=='string') fail();
      const a=m.match_span,b=m.excerpt_span,s=f.span;
      if(a.start_offset<s.start_offset||a.end_offset>s.end_offset||a.start_byte<s.start_byte||a.end_byte>s.end_byte||
         b.start_offset<s.start_offset||b.end_offset>s.end_offset||b.start_offset>a.start_offset||b.end_offset<a.end_offset||
         a.start_offset-b.start_offset>200||b.end_offset-a.end_offset>200||
         Array.from(m.excerpt).length!==b.end_offset-b.start_offset) fail();
      lastDoc=entry.i;lastFrame=f.index;
    }
  }
  function renderIndex(value){
    receipt=value;
    const rail=value.type==='bounded_committed_rail_library', index=rail?value.rail_index:value.index;
    const bytes=rail?index.documents.reduce((sum,d)=>sum+d.bytes,0):index.total_source_bytes;
    get('library-index-summary').textContent=index.document_count+' documents · '+(rail?index.frame_count+' compartments · ':'')+bytes.toLocaleString()+' bytes';
    get('library-index-hash').textContent='Receipt SHA-256: '+value.receipt_sha256;
    documents.replaceChildren();
    for(const d of index.documents){
      const b=el('button',d.path); b.type='button'; b.setAttribute('aria-pressed','false');
      b.onclick=()=>{
        for(const other of documents.querySelectorAll('button')) other.setAttribute('aria-pressed',String(other===b));
        detail.textContent=JSON.stringify({object:value.objects.find(o=>o.path===d.path),...d},null,2);
      };
      documents.append(b);
    }
    documents.firstElementChild?.click();
    indexOutput.textContent=JSON.stringify(value,null,2);
    get('library-index-result').hidden=indexOutput.hidden=false;
  }
  function renderRetrieval(value){
    if(value.type==='bounded_committed_rail_library_retrieval'){
      const r=value.retrieval;
      get('library-retrieval-summary').textContent=r.total_matches+' matching compartments · '+r.returned_matches+' returned'+(r.truncated?' · truncated':'');
      matches.replaceChildren();
      for(const m of r.matches){
        const f=m.frame, card=el('article',undefined,'library-match');
        card.append(el('h4',m.path),el('p','Lines '+f.source_start_line+'–'+f.source_end_line+' · '+f.frame_status,'small'),
          el('p','Frame ID: '+f.frame_id,'library-hash'),el('p','Frame SHA-256: '+f.raw_sha256,'library-hash'),
          el('p','Source SHA-256: '+m.source_sha256,'library-hash'),
          el('p','Match bytes ['+m.match_span.start_byte+', '+m.match_span.end_byte+')','small'),el('pre',m.excerpt));
        matches.append(card);
      }
      if(!r.matches.length) matches.append(el('p','No eligible compartment matches.'));
      retrievalOutput.textContent=JSON.stringify(value,null,2);
      get('library-retrieval-result').hidden=retrievalOutput.hidden=false;
      return;
    }
    const o=value.retrieval.observation;
    get('library-retrieval-summary').textContent=o.total_matches+' matches · '+o.returned_matches+' returned'+(o.truncated?' · truncated':'');
    matches.replaceChildren();
    for(const m of o.results){
      const card=el('article',undefined,'library-match');
      card.append(el('h4',m.path),el('p','Score '+m.score+' · '+m.evidence.join(', '),'small'),
        el('p','Source SHA-256: '+m.content_hash,'library-hash'),el('pre',m.snippet));
      matches.append(card);
    }
    if(!o.results.length) matches.append(el('p','No eligible matches.'));
    retrievalOutput.textContent=JSON.stringify(value,null,2);
    get('library-retrieval-result').hidden=retrievalOutput.hidden=false;
  }
  async function loadScope(){
    const id=++revision;
    busy=true; scope=null; clearIndex(); paths.replaceChildren(); commit.textContent='Unavailable'; sync();
    status.textContent='Loading configured scope…';
    try{
      const value=await api('library-scope',{});
      if(id!==revision||panel.hidden)return;
      validateScope(value); scope=value; commit.textContent=value.commit;
      for(const path of value.paths){
        const label=el('label'), input=el('input'), text=el('span',path);
        input.type='checkbox'; input.value=path;
        input.onchange=()=>invalidate('Selection changed. Build the index.');
        label.append(input,text); paths.append(label);
      }
      status.textContent='Select the committed sources to index.';
    }catch(error){
      if(id===revision&&!panel.hidden) status.textContent='Scope unavailable. '+error.message;
    }finally{if(id===revision){busy=false;sync();}}
  }
  async function examine(checking){
    if(busy||!scope||!selected().length||(checking&&!receipt))return;
    const rail=railMode(), selection=selected(), prior=receipt, id=++revision;
    busy=true; clearIndex(); sync(); status.textContent='Reconstructing committed source index…';
    try{
      const value=await api(rail?'library-rail-index':'library-index',{commit:scope.commit,paths:selection});
      if(id!==revision||panel.hidden)return;
      if(rail)validateRailIndex(value,selection); else validateIndex(value,selection);
      if(checking&&JSON.stringify(value)!==JSON.stringify(prior)) throw Error('Reconstructed index differs from prior receipt.');
      renderIndex(value); status.textContent=checking?'Index reconstruction matched · not retained.':'Index built · not retained.';
    }catch(error){
      if(id===revision&&!panel.hidden){clearIndex();status.textContent='Examination failed. '+error.message;}
    }finally{if(id===revision){busy=false;sync();}}
  }
  async function search(){
    if(retrieve.disabled||!receipt)return;
    const rail=railMode(), source=receipt, text=query.value.trim(), n=Number(limit.value), id=++revision;
    busy=true; clearRetrieval(); sync(); status.textContent='Reconstructing and retrieving…';
    try{
      const value=await api(rail?'library-rail-retrieve':'library-retrieve',{commit:source.commit,paths:selected(),[rail?'rail_library_sha256':'library_sha256']:source.receipt_sha256,query:text,limit:n});
      if(id!==revision||panel.hidden)return;
      if(rail)validateRailRetrieval(value,source,text,n); else validateRetrieval(value,source,text,n);
      renderRetrieval(value); status.textContent='Retrieval complete · not retained.';
    }catch(error){
      if(id===revision&&!panel.hidden){clearRetrieval();status.textContent='Retrieval failed. '+error.message;}
    }finally{if(id===revision){busy=false;sync();}}
  }
  run.onclick=()=>examine(false); check.onclick=()=>examine(true); retrieve.onclick=search;
  mode.onchange=()=>{
    get('library-mode-note').textContent=railMode()?'First literal match per parser-identified compartment; grammar not evaluated.':'Document-level lexical retrieval.';
    invalidate('Index mode changed. Build the index.');
  };
  query.oninput=limit.onchange=()=>{if(receipt)invalidate('Query changed. Retrieve again.',false);};
  function show(on){
    panel.hidden=!on; button.setAttribute('aria-expanded',String(on));
    if(on){get('library-heading').focus();loadScope();}
    else{scope=null;paths.replaceChildren();commit.textContent='Unavailable';invalidate('Open Library to reload the configured scope.');}
  }
  return {panel,button,show};
})();
"""
