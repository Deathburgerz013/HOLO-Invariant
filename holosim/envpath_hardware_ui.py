"""Hardware dialog fragments embedded inside the existing EnvPath nonce boundaries."""

CSS = r"""
#hw{width:min(1100px,96vw);max-width:96vw;max-height:92dvh;padding:0;background:var(--surface);
 color:var(--ink);border:1px solid var(--line);border-radius:20px;overflow:auto;box-shadow:0 30px 100px #0006}
#hw::backdrop{background:#050913b8;backdrop-filter:blur(5px)}
#hw fieldset{min-width:0;border:0;margin:0;padding:0}
#hw .hw-bar{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
#hw .hw-top{padding:16px 22px;border-bottom:1px solid var(--line);justify-content:space-between}
#hw h2,#hw h3{margin:0;letter-spacing:-.025em}
#hw h3{font-size:16px}
#hw .hw-grid{display:grid;grid-template-columns:minmax(260px,34%) minmax(0,1fr)}
#hw .hw-grid>div{min-width:0;padding:20px;overflow-wrap:anywhere}
#hw .hw-side{background:var(--field);border-right:1px solid var(--line)}
#hw .hw-fields{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:12px 0}
#hw input,#hw button{padding:8px 10px;font-size:13px}
#hw input[hidden]{display:none}#hw input:not([hidden]){display:block;margin-top:4px;background:var(--surface)}
#hw p,#hw .hw-note{font-size:12px;color:var(--muted);margin:7px 0 12px}
#hw .hw-row{display:grid;grid-template-columns:1fr 70px auto auto;align-items:center;gap:5px;
 border-top:1px solid var(--line);padding:9px 0;font-size:13px}
#hw .hw-card{padding:9px 0;border-bottom:1px solid var(--line);font-variant-numeric:tabular-nums}
#hw .hw-card>div{justify-content:space-between;font-size:13px}
#hw meter{display:block;width:100%;height:14px;margin:5px 0;accent-color:#40b69a}
#hw .hw-status{font-weight:700;color:var(--green)}
#hw [data-state=DEFICIT],#hw-msg{color:var(--error)}
#hw [data-state=UNKNOWN]{color:var(--muted)}
#hw-msg{font-size:13px;padding:0 20px;overflow-wrap:anywhere}
#hw-msg:not(:empty){position:sticky;top:0;z-index:1;background:var(--surface);padding-block:10px}
#hw .hw-result{background:var(--field);border-radius:12px;padding:14px;margin:14px 0}
#hw .hw-result .hw-card:last-child{border:0;padding-bottom:0}
#hw details{background:var(--surface);padding:12px}
#hw pre{max-height:300px}
#hw-live{padding:14px 20px;border-bottom:1px solid var(--line);font-size:12px}
#hw-live h3{margin-right:auto}
#hw-live p{margin-bottom:0}
#hw-live-status,#hw-stamp{color:var(--muted);overflow-wrap:anywhere}
#hw-metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:10px}
#hw-metrics>div{border:1px solid var(--line);border-radius:12px;padding:12px;background:var(--field);margin:10px 0}
#hw-metrics strong{display:block;font-size:21px;margin:5px 0;font-variant-numeric:tabular-nums}
#hw-metrics canvas{width:100%;height:48px;display:block}
#hw-history>div{overflow:auto;max-height:190px}
#hw-history table{width:100%;white-space:nowrap;text-align:right;font-variant-numeric:tabular-nums}
#hw-history :is(td,th){padding:6px;border-bottom:1px solid var(--line)}
#hw-history th{position:sticky;top:0;background:var(--surface)}
#hw .hw-record-actions{margin:10px 0}
#hw .hw-pair{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;margin:12px 0}
#hw .hw-pair>div{background:var(--field);padding:12px;border-radius:10px;overflow-wrap:anywhere;line-height:1.6}
#hw .hw-pair button{margin-bottom:6px}
#hw-comparison{overflow:auto}
#hw-comparison table{width:100%;border-collapse:collapse;text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
#hw-comparison :is(td,th){padding:8px;border-bottom:1px solid var(--line)}
#hw-comparison :is(td,th):first-child{text-align:left}
#hw-comparison th{color:var(--muted)}
#hw-comparison td:last-child{font-weight:700}
#hw-periods{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,225px),1fr));gap:10px;margin:12px 0}
#hw-periods>div{background:var(--field);border-radius:12px;padding:12px;display:grid;gap:8px;min-width:0}
#hw-phases label,#hw-phases input{max-width:100%;min-width:0}
#hw-phases input[type=file]{width:100%;padding-inline:0}
#hw-phases{overflow-wrap:anywhere}
#hw-phase-output>div{overflow:auto;margin:12px 0}
#hw-phase-output table{border-collapse:collapse;white-space:nowrap;text-align:right;width:100%;font-variant-numeric:tabular-nums}
#hw-phase-output :is(td,th){padding:8px;border-bottom:1px solid var(--line)}
#hw-phase-output :is(td,th):first-child{text-align:left}
#hw-phase-output .hw-cell{width:100%;white-space:normal;min-width:126px}
#hw-phase-output .hw-changed{border-color:#efad56}
#hw-phase-output .hw-cell[aria-pressed=true]{outline:2px solid #82bcff}
#hw-phase-output meter{min-width:70px;height:10px}
#hw-recovery input{width:110px}
#hw-recovery #hw-replay-file{width:100%;max-width:260px}
#hw-phase-output details{overflow-wrap:anywhere}
#hw-phase-output .hw-traces{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,390px),1fr));gap:12px}
#hw .hw-traces section{min-width:0;background:var(--field);border-radius:12px;padding:14px}
#hw .hw-traces canvas{display:block;width:100%;height:92px;margin-top:8px}
#hw .hw-axis{display:grid;grid-template-columns:repeat(3,1fr);text-align:center;color:var(--muted)}
#hw-phase-msg{color:var(--error)}
@media(max-width:760px){#hw .hw-grid{grid-template-columns:minmax(0,1fr)}#hw .hw-grid>div{padding:14px}}
"""

HTML = r"""
<dialog id="hw" aria-labelledby="hw-title">
<div class="hw-bar hw-top"><div><div class="eyebrow">EnvPath / Local planning</div>
<h2 id="hw-title">Hardware dashboard</h2></div><button id="hw-close">Close</button></div>
<section id="hw-live" aria-label="Live hardware monitoring">
<div class="hw-bar"><h3>Live monitor</h3>
<button id="hw-start">Start monitoring</button><button id="hw-stop" disabled>Stop</button>
<span id="hw-live-status" role="status">Off</span></div>
<p>Local host · NVIDIA device 0 · 5 seconds between requests · Separate from planning</p>
<div id="hw-metrics"></div>
<div id="hw-stamp"></div>
<details id="hw-history" hidden><summary>Sample history · newest first</summary>
<p>Charts run from 0 to 100% by sample. Gaps mean unknown. Starting again clears history.</p>
<div><table><thead><tr><th>Completed UTC</th><th>CPU busy</th><th>RAM used</th>
<th>GPU 0 busy</th><th>VRAM used</th><th>Storage free</th></tr></thead><tbody id="hw-samples"></tbody></table></div>
</details>
<div class="hw-bar hw-record-actions"><button id="hw-export" disabled>Export recording</button>
<span id="hw-rec-status" role="status"></span></div>
<details id="hw-recordings"><summary>Check &amp; compare recordings</summary>
<p>Open one export to check its format and checksum, or two to compare. Files go to the local server.
Checks cannot establish origin, matching hardware or workload attribution.</p>
<div class="hw-pair">
<div><button id="hw-open-a">Open recording A</button><input hidden id="hw-rec-a" type="file" accept=".json">
<div id="hw-info-a" role="status">No recording</div></div>
<div><button id="hw-open-b">Open recording B</button><input hidden id="hw-rec-b" type="file" accept=".json">
<div id="hw-info-b" role="status">No recording</div></div></div>
<div id="hw-comparison"></div>
<p>Each known sample counts equally. SD is population standard deviation. SD and mean changes use percentage points (pp). Unknown readings are excluded.</p>
</details>
<details id="hw-phases"><summary>Compare baseline, workload and recovery</summary>
<p>Label three separate windows in time order. Start and stop monitoring for each period,
then use the stopped window or open an exported recording. Use one profile for all three.</p>
<fieldset id="hw-phase-controls">
<div class="hw-bar"><label>Workload profile <input type="file" accept=".json" id="hw-phase-profile"></label>
<label>Copies <input type="number" id="hw-phase-count" value="1" min="1" max="9007199254740991" required></label></div>
<div id="hw-periods"></div>
<button class="primary" id="hw-phase-run">Compare periods</button>
<details id="hw-recovery"><summary>Analyze return to baseline</summary>
<p>Use the three recordings above. Profile and copies are ignored. Each mean requires at least the run length in known readings.</p>
<div class="hw-bar">
<label>Band ± pp<input id="hw-band" type="number" value="2" min="0" max="100" step="0.01" required></label>
<label>Run length<input id="hw-streak" type="number" value="3" min="2" max="60" required></label>
<label>Excursion ≥ pp<input id="hw-spike" type="number" value="10" min="0.01" max="100" step="0.01" required></label>
<button id="hw-analyze">Analyze recovery</button></div>
<p>pp = percentage points from baseline mean. Unknowns and gaps over 15 seconds break runs.
Confirmation time starts at the first recovery sample. A return can be temporary.</p>
<h3>Recovery sensitivity</h3>
<p>Enter 2–5 increasing values per list, separated by commas. Each band must be below
the excursion threshold above. Run length also sets the minimum known readings per mean.</p>
<div class="hw-bar">
<label>Bands ± pp<input id="hw-bands" value="1, 2, 3" maxlength="60"></label>
<label>Run lengths<input id="hw-runs" value="2, 3, 4" maxlength="30"></label>
<button id="hw-sweep">Compare settings</button></div>
<h3>Replay a saved report</h3>
<p>Select the three original recordings above. Replay uses the settings inside the report.
The report and recordings go to the local server.</p>
<div class="hw-bar"><label>Recovery report <input id="hw-replay-file" type="file" accept=".json"></label>
<button id="hw-replay">Verify replay</button></div>
</details>
</fieldset>
<p role="status" id="hw-phase-msg"></p>
<div id="hw-phase-output"></div>
<p>Labels describe your selections. Host activity cannot confirm execution, matching hardware or cause.</p>
</details>
</section>
<div id="hw-msg" role="status"></div>
<fieldset id="hw-controls"><div class="hw-grid"><div class="hw-side">
<h3>Inventory</h3><p>Capture this host once or open a saved inventory or benchmark. Selected JSON goes to the local server for calculation.</p>
<div class="hw-bar"><button id="hw-capture" class="primary">Capture now</button><button id="hw-load">Open JSON</button>
<input hidden type="file" id="hw-source" accept=".json"></div>
<p id="hw-origin">No snapshot selected</p>
<h3>Workloads</h3><p>Each copy pays its own costs. All GPU demand must fit one device.</p>
<div id="hw-rows"></div>
<button id="hw-add">Open profile</button><input hidden type="file" id="hw-file" accept=".json">
<details id="hw-builder"><summary>Create profile</summary>
<p>Enter fixed and optional per-worker costs in MiB. Leave unused resources blank.</p>
<form id="hw-form"><div id="hw-fields" class="hw-fields"></div><button>Add to mix</button></form></details>
<details><summary>Simulate replacements</summary>
<p>Absolute totals in MiB for declared resources only. One replacement GPU replaces the whole set. Leave blank to keep a total.</p>
<div class="hw-fields" id="hw-changes"></div></details>
<button class="primary" id="hw-run">Calculate mix</button>
<p>Up to 64 entries. The complete request must fit 64 KiB.</p>
</div><div><div id="hw-observed"><h3>Capacity snapshot</h3>
<p>Choose an inventory to see processor counts, memory and storage. Capture runs only when requested.</p></div>
<div id="hw-plan" aria-live="polite"></div>
<p>CPU counts describe topology. Available readings can change. Declared costs exclude sharing and omitted resources. No prediction of speed, compatibility or successful allocation.</p>
<details id="hw-proof" hidden><summary>Calculation details &amp; source hashes</summary><pre id="hw-json"></pre></details>
</div></div></fieldset></dialog>
"""

JS = r"""
;(()=>{
 const h=id=>$('hw-'+id), box=$('hw'), rows=[];
 let snapshot=null;
 $('hardware-open').onclick=()=>box.showModal();
 h('close').onclick=()=>box.close();
 function invalidate(){
   h('plan').replaceChildren();h('json').textContent='';h('proof').hidden=true;h('msg').textContent='';
 }
 async function task(fn){
   if(h('controls').disabled)return;
   h('msg').textContent='Working locally…';
   try{const pending=fn();h('controls').disabled=true;await pending;h('msg').textContent=''}catch(e){h('msg').textContent=e.message}
   finally{h('controls').disabled=false}
 }
 function call(data){
   if(new TextEncoder().encode(JSON.stringify(data)).length>65536)throw Error('Request exceeds 64 KiB. Use smaller files or fewer profiles.');
   return api('hardware',data);
 }
 function number(label,key,min,initial=''){
   const wrap=el('label',label), input=el('input');
   input.type='number';input.name=key;input.min=min;input.step=1;input.value=initial;
   input.max=Number.MAX_SAFE_INTEGER;wrap.append(input);return wrap;
 }
 function values(id){
   const result={};
   for(const input of h(id).querySelectorAll('input')){
     if(!input.reportValidity())throw Error('Enter whole numbers within the displayed limits.');
     if(input.value!=='')result[input.name]=input.valueAsNumber;
   }
   return result;
 }
 h('fields').append(number('Workers','workers',1,1),number('Physical cores','physical_cores',1),
   number('Logical CPUs','logical_processors',1));
 for(const [name,key,change] of [['RAM','ram','ram'],['Storage','storage','working_volume'],['GPU','gpu','single_gpu']]){
   h('fields').append(number(name,key+'_mib',0),number(name+' / worker',key+'_per_worker_mib',0));
   h('changes').append(number(name,change,1));
 }
 h('changes').oninput=invalidate;
 function pick(button,input,accept){
   h(button).onclick=()=>h(input).click();
   h(input).onchange=()=>{
     const f=h(input).files[0];h(input).value='';if(!f)return;
     task(async()=>{
       if(f.size>65536)throw Error('Choose a JSON file smaller than 64 KiB.');
       const text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(await f.arrayBuffer());
       await accept(text,f.name);
     });
   };
 }
 function download(text,filename='workload-profile.json'){
   const link=el('a');link.href=URL.createObjectURL(new Blob([text],{type:'application/json'}));
   link.download=filename;link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
 }
 async function add(text,name){
   if(rows.length>=64)throw Error('The mix already contains 64 entries.');
   const checked=await call({action:'profile',text});
   const row=el('div',undefined,'hw-row'), copies=number('Copies','count',1,1);
   const input=copies.querySelector('input');input.required=true;input.oninput=invalidate;
   const item={text,input}, save=el('button','Save'), remove=el('button','×');
   remove.setAttribute('aria-label','Remove '+name);save.setAttribute('aria-label','Download '+name);
   remove.onclick=()=>{rows.splice(rows.indexOf(item),1);row.remove();invalidate()};
   save.onclick=()=>download(text);
   const label=el('span',name);label.append(el('div',checked.source.sha256.slice(0,10),'hash'));
   row.append(label,copies,save,remove);rows.push(item);h('rows').append(row);invalidate();
 }
 pick('add','file',add);
 h('form').onsubmit=e=>{
   e.preventDefault();task(async()=>{
     const budget=values('fields');
     const text=JSON.stringify({type:'hardware_workload_profile',version:1,budget,accepted:false,
       truth_claimed:false,execution_authority:'NONE',write_authority:'NONE'},null,2)+'\n';
     await add(text,'Profile '+(rows.length+1));h('builder').open=false;
   });
 };
 function qty(n,bytes=true){
   if(n==null)return 'Unknown';
   if(!bytes)return n;
   const x=BigInt(n),units=[[1073741824n,'GiB'],[1048576n,'MiB'],[1024n,'KiB'],[1n,'B']];
   const [scale,unit]=units.find(([s])=>x>=s)||units[3];
   return (x%scale===0n?String(x/scale):'≈ '+(Number(x)/Number(scale)).toFixed(2))+' '+unit;
 }
 function monitor(){
   const history=[], start=h('start'), stop=h('stop'), status=h('live-status');
   let generation=0, timer, active=false, pending=false;
   const metrics=[
     ['CPU busy','cpu_percent','#63b4ff'],['RAM used','ram','#43c6aa'],
     ['GPU 0 busy','gpu_percent','#bd98fc'],['VRAM used','vram','#f2b463'],
     ['Storage free','working_volume','#66cad7']
   ];
   const slots=[null,null], save=h('export'), notice=h('rec-status');
   let exporting=false;
   save.onclick=async()=>{
     const rows=history.map(s=>s.sample_json);
     exporting=true;save.disabled=true;
     try{
       const file=await call({action:'recording_export',rows});
       download(file.text,'hardware-recording-'+Date.now()+'.json');
       notice.textContent='Download requested · '+rows.length+(rows.length===1?' sample':' samples');
     }catch(e){notice.textContent='Export failed. Check sample order and request size.'}
     finally{exporting=false;save.disabled=!history.length}
   };
   const display=n=>n==null?'Unknown':n.toFixed(2)+'%';
   function periods(){
     const names=['Baseline','Workload','Recovery'], selections=[];
     const out=h('phase-output'), msg=h('phase-msg'), controls=h('phase-controls');
     const count=h('phase-count'), profile=h('phase-profile');
     function clear(){out.replaceChildren();msg.textContent=''}
     count.oninput=profile.onchange=clear;
     for(const [i,name] of names.entries()){
       const node=el('div'), input=el('input'), label=el('label',name);
       input.type='file';input.accept='.json';input.id='hw-period-'+i;
       label.append(input);
       const use=el('button','Use stopped window'), info=el('span','No recording');
       use.setAttribute('aria-label','Use stopped window for '+name);
       input.onchange=()=>{
         clear();selections[i]=input.files[0];info.textContent=selections[i]?'Saved recording':'No recording';
       };
       use.onclick=()=>{
         clear();
         if(active||pending||!history.length){msg.textContent='Stop monitoring after collecting a sample first.';return}
         input.value='';selections[i]=history.map(s=>s.sample_json);
         info.textContent=history.length+(history.length===1?' reading through ':' readings through ')+history.at(-1).completed_utc;
       };
       node.append(label,use,info);h('periods').append(node);
     }
     async function read(file){
       if(file.size>65536)throw Error('File exceeds 64 KiB.');
       return new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer());
     }
     function table(headers){
       const wrap=el('div'), t=el('table'), head=t.createTHead().insertRow();
       for(const title of headers)head.append(el('th',title));
       wrap.append(t);out.append(wrap);return t.createTBody();
     }
     function render(results){
       const views=results.map(x=>x.view), first=views[0], records=views.map(v=>v.recording);
       const hashes=views.map(v=>v.profile_source.sha256);
       if(new Set(hashes).size!==1)throw Error('Profile mismatch.');
       // Validated UTC timestamps have zero or six fractional digits. Keep microseconds.
       const time=s=>s.replace(/(\d\d:\d\d:\d\d)\+/, '$1.000000+');
       if(records.some((r,i)=>i&&time(records[i-1].last)>=time(r.first)))
         throw Error('Periods must be separate and ordered baseline → workload → recovery.');
       out.append(el('h3','Mean readings by period'));
       const body=table(['Metric',...names,'Workload − baseline','Recovery − workload']);
       function change(a,b){
         if(a==null||b==null)return 'Unknown';
         return (b>a?'+':'')+(b-a).toFixed(2)+' pp';
       }
       for(const [title,key] of metrics){
         const row=body.insertRow(), means=records.map(r=>r.stats[key].mean==null?null:Number(r.stats[key].mean));
         row.insertCell().textContent=title;
         for(const [i,value] of means.entries()){
           const cell=row.insertCell(), r=records[i];
           cell.textContent=display(value)+' · '+r.stats[key].known+'/'+r.count;
           if(value!=null){
             const bar=el('meter');bar.max=100;bar.value=value;
             bar.setAttribute('aria-label',names[i]+' '+title);cell.append(bar);
           }
         }
         row.insertCell().textContent=change(means[0],means[1]);
         row.insertCell().textContent=change(means[1],means[2]);
       }
       out.append(el('p','Known / total samples · changes in percentage points · equal weight per known sample.'));
       out.append(el('h3','Free capacity vs. entire budget · '+first.instances+(first.instances==='1'?' copy':' copies')));
       out.append(el('p','Counts show fits / shortfalls / unknowns. During activity, some resources may already be in use. These counts cannot measure workload consumption.'));
       const capacity=table(['Resource','Required',...names]);
       for(const [label,key,field] of [['RAM','ram','ram_bytes'],['GPU 0','vram','single_gpu_bytes'],['Storage','working_volume','working_volume_bytes']]){
         const required=first.required[field], row=capacity.insertRow();
         row.insertCell().textContent=label;
         row.insertCell().textContent=required==null?'Omitted':qty(required);
         for(const v of views){
           const c=v.free_capacity_counts[key];
           row.insertCell().textContent=required==null?'—':[c.MEETS,c.DEFICIT,c.UNKNOWN].join(' / ');
         }
       }
       out.append(el('p','Physical cores required · '+(first.required.physical_cores??'omitted')+
         ' · Logical processors required · '+(first.required.logical_processors??'omitted')+
         '. Recordings contain no topology readings.'));
       const proof=el('details');
       proof.append(el('summary','Period timestamps and SHA-256 hashes'),el('p','Profile · '+hashes[0]));
       records.forEach((r,i)=>proof.append(el('p',names[i]+' · '+r.first+' → '+r.last+' · '+r.file_sha256)));
       const saveReport=el('button','Download period reports');
       saveReport.onclick=()=>download('['+results.map(r=>r.evidence).join(',')+']\n','hardware-periods.json');
       out.append(proof,saveReport);
     }
     const band=h('band'), streak=h('streak'), spike=h('spike');
     for(const input of [band,streak,spike])input.oninput=clear;
     function trace(parent,metric,report,title,color){
       const canvas=el('canvas');canvas.width=960;canvas.height=160;
       canvas.setAttribute('role','img');canvas.setAttribute('aria-label',title+' across three periods');
       const ctx=canvas.getContext('2d'), center=metric.baseline_mean;
       const y=v=>150-v*1.4;
       if(center!=null){
         ctx.fillStyle='rgba(67,180,145,.24)';
         ctx.fillRect(0,y(center+report.tolerance_pp),960,report.tolerance_pp*2.8);
         ctx.fillStyle='#52bc9c';ctx.fillRect(0,y(center),960,1.5);
       }
       const hits=new Set(metric.recovery_excursions.map(e=>e.index));
       for(const [j,values] of metric.readings.entries()){
         ctx.fillStyle='#8888';if(j)ctx.fillRect(j*320,0,1,160);
         let last=null;
         const breaks=new Set(report.sources[j].break_before);
         values.forEach((v,i)=>{
           if(v==null){last=null;return}
           const x=j*320+12+(values.length===1?148:i*296/(values.length-1));
           if(last&&!breaks.has(i)){
             ctx.strokeStyle=color;ctx.lineWidth=3;ctx.beginPath();ctx.moveTo(...last);ctx.lineTo(x,y(v));ctx.stroke();
           }
           const hit=j===2&&hits.has(i);
           ctx.fillStyle=hit?'#ff795f':color;ctx.beginPath();ctx.arc(x,y(v),hit?6:3,0,Math.PI*2);ctx.fill();
           last=[x,y(v)];
         });
       }
       const axis=el('div',undefined,'hw-axis');
       for(const name of names)axis.append(el('span',name));
       parent.append(canvas,axis);
     }
     const labels={INCONCLUSIVE:'Inconclusive',WORKLOAD_MEAN_IN_BAND:'Workload mean in band',
         RETURN_OBSERVED:'Return observed',RETURN_THEN_EXIT:'Return then exit',
         PERSISTENT_DEVIATION:'Persistent deviation'};
     function recoveryView(report){
       const delta=v=>v==null?'Unknown':(v>0?'+':'')+v.toFixed(2)+' pp';
       out.append(el('h3','Recovery by metric'),el('p','Charts show 0–100%, evenly spaced within each period. Green marks the baseline band. Orange dots flag recovery excursions. Each delta uses the baseline mean.'));
       const grid=el('div',undefined,'hw-traces');
       for(const [title,key,color] of metrics){
         const m=report.metrics[key], panel=el('section'), ret=m.return_window;
         panel.append(el('strong',title+' · '+labels[m.status]));
         trace(panel,m,report,title,color);
         panel.append(el('p','Baseline '+display(m.baseline_mean)+' · Workload '+delta(m.workload_delta_pp)+
           ' · Recovery '+delta(m.recovery_delta_pp)));
         const summary=m.baseline_mean==null?'Insufficient baseline readings':
           'Mean distance · '+m.mean_direction.toLowerCase().replaceAll('_',' ')+
           ' · Longest outside run '+m.longest_outside_run+' · Excursions '+m.recovery_excursions.length;
         panel.append(el('p',summary));
         if(ret)panel.append(el('strong','First return confirmed at +'+ret.seconds_from_first_recovery_sample.toFixed(2)+' s'));
         grid.append(panel);
       }
       const save=el('button','Download recovery report');
       save.onclick=()=>download(JSON.stringify(report,null,2)+'\n','hardware-recovery.json');
       out.append(grid,el('p',report.interpretation_notice),save);
     }
     async function selected(item){
       return Array.isArray(item)?(await call({action:'recording_export',rows:item})).text:await read(item);
     }
     const bands=h('bands'), runs=h('runs');
     bands.oninput=runs.oninput=clear;
     function axis(input,integer){
       const parts=input.value.split(',').map(x=>x.trim()), values=parts.map(Number);
       const valid=integer?/^[0-9]+$/:/^[0-9]+(?:\.[0-9]{1,2})?$/;
       if(parts.length<2||parts.length>5||parts.some((x,i)=>!valid.test(x)||
          (i>0&&values[i]<=values[i-1])||(integer?(values[i]<2||values[i]>60):values[i]>=spike.valueAsNumber)))
         throw Error(integer?'Use 2–5 increasing whole run lengths from 2 to 60.':
           'Use 2–5 increasing nonnegative bands below Excursion, with up to two decimal places.');
       return values;
     }
     function sensitivityView(report){
       const summaries={VARIES:'Varies',UNCHANGED:'Unchanged',ALL_INCONCLUSIVE:'All inconclusive'};
       out.append(el('h3','Classification by setting'),el('p','Excursion ≥ '+report.spike_pp+
         ' pp · Select a cell for details. Amber borders mark a change from the left or above.'));
       const hashes=el('details');
       hashes.append(el('summary','Recording SHA-256 hashes'));
       for(const source of report.sources)hashes.append(el('p',source.phase+' · '+source.file_sha256));
       for(const [title,key] of metrics){
         const m=report.metrics[key], detail=el('p'), buttons=[];
         detail.setAttribute('role','status');
         out.append(el('strong',title+' · '+summaries[m.summary]));
         const body=table(['Run',...report.bands_pp.map(x=>'±'+x+' pp')]);
         body.parentNode.setAttribute('aria-label',title+' sensitivity');
         m.rows.forEach((cells,i)=>{
           const tr=body.insertRow(), run=report.streaks[i];
           tr.append(el('th',String(run)));
           cells.forEach((cell,j)=>{
             const note=cell.changes.map(x=>x==='band'?'left':'above').join(' and ');
             const button=el('button',labels[cell.status],'hw-cell');
             if(note)button.classList.add('hw-changed');
             const setting=title+' · Run '+run+' · ±'+report.bands_pp[j]+' pp';
             button.setAttribute('aria-label',setting+' · '+labels[cell.status]);
             button.setAttribute('aria-pressed','false');
             buttons.push(button);
             button.onclick=()=>{
               for(const b of buttons)b.setAttribute('aria-pressed',String(b===button));
               detail.textContent=setting+' · '+labels[cell.status]+
                 (note?' · Differs from '+note:'')+' · Longest outside run '+cell.longest_outside_run+
                 ' · Excursions '+cell.excursion_count+(cell.confirmed_seconds==null?'':
                 ' · Confirmed +'+cell.confirmed_seconds.toFixed(2)+' s from first recovery sample');
             };
             tr.insertCell().append(button);
           });
         });
         out.append(detail);
       }
       const save=el('button','Download sensitivity report');
       save.onclick=()=>download(JSON.stringify(report,null,2)+'\n','hardware-recovery-sensitivity.json');
       out.append(hashes,el('p',report.interpretation_notice),save);
     }
     h('sweep').onclick=async()=>{
       clear();
       if(!spike.reportValidity())return;
       if(names.some((_,i)=>!selections[i])){msg.textContent='Select all three periods first.';return}
       try{
         const bands_pp=axis(bands,false), streaks=axis(runs,true), spike_pp=spike.valueAsNumber;
         controls.disabled=true;
         const recordings=[];
         for(const item of selections)recordings.push(await selected(item));
         sensitivityView(await api('hardware-recovery',{recordings,bands_pp,streaks,spike_pp}));
       }catch(e){clear();msg.textContent=e.message}
       finally{controls.disabled=false}
     };
     const savedReport=h('replay-file');
     savedReport.onchange=clear;
     h('replay').onclick=async()=>{
       clear();
       if(!savedReport.files.length||names.some((_,i)=>!selections[i])){
         msg.textContent='Select a recovery report and all three recordings.';return;
       }
       controls.disabled=true;
       try{
         const report=await read(savedReport.files[0]), recordings=[];
         for(const item of selections)recordings.push(await selected(item));
         const result=await api('hardware-recovery',{recordings,report});
         const s=result.settings;
         msg.textContent='Replay · '+result.status;
         out.append(el('h3',result.status==='MATCH'?'Calculation reproduced':'Differences found'),
           el('p','Band ±'+s.tolerance_pp+' pp · Run '+s.streak+' · Excursion ≥ '+s.spike_pp+' pp'));
         if(result.differences.length){
           const list=el('ul');
           for(const field of result.differences)list.append(el('li',field));
           out.append(list);
         }
         const hashes=el('details');
         hashes.append(el('summary','Input SHA-256 hashes'),el('p','Report · '+result.report_sha256));
         for(const [label,hash] of Object.entries(result.recording_sha256))
           hashes.append(el('p',label+' · '+hash));
         out.append(hashes,el('p',result.interpretation_notice));
       }catch(e){clear();msg.textContent='Replay failed. Check the report and recordings. '+e.message}
       finally{controls.disabled=false}
     };
     h('analyze').onclick=async()=>{
       clear();
       if(![band,streak,spike].every(x=>x.reportValidity()))return;
       if(spike.valueAsNumber<=band.valueAsNumber){msg.textContent='Excursion must exceed the band.';return}
       if(names.some((_,i)=>!selections[i])){msg.textContent='Select all three periods first.';return}
       controls.disabled=true;
       try{
         const recordings=[];
         for(const item of selections)recordings.push(await selected(item));
         const report=await api('hardware-recovery',{recordings,tolerance_pp:band.valueAsNumber,
           streak:streak.valueAsNumber,spike_pp:spike.valueAsNumber});
         recoveryView(report);
       }catch(e){clear();msg.textContent=e.message}
       finally{controls.disabled=false}
     };
     h('phase-run').onclick=async()=>{
       clear();
       if(!count.reportValidity())return;
       if(!profile.files.length||names.some((_,i)=>!selections[i])){
         msg.textContent='Select a profile and all three periods.';return;
       }
       controls.disabled=true;let stage='Profile';
       try{
         const text=await read(profile.files[0]), results=[];
         await call({action:'profile',text});
         for(const [i,name] of names.entries()){
           stage=name;msg.textContent='Checking '+name+'…';
           const recording=await selected(selections[i]);
           results.push(await call({action:'phase',profile:text,instances:count.valueAsNumber,
             phase:name.toLowerCase(),recording}));
         }
         stage='Comparison';clear();render(results);
       }catch(e){clear();msg.textContent=stage+' · '+e.message}
       finally{controls.disabled=false}
     };
   }
   periods();
   function compare(){
     const out=h('comparison'), [a,b]=slots;
     out.replaceChildren();
     if(!a&&!b)return;
     if(a&&b&&a.file_sha256===b.file_sha256){
       out.append(el('p','Identical recording bytes in A and B.'));
     }
     const table=el('table'),head=table.createTHead().insertRow(),body=table.createTBody();
     for(const name of ['Metric','File','Known / total','Min','Mean','Max','SD (pp)','Mean B − A']){
       head.append(el('th',name));
     }
     for(const [label,key] of metrics){
       const x=a?.stats[key].mean,y=b?.stats[key].mean;
       const delta=x==null||y==null?null:y-x;
       for(const [i,record] of slots.entries()){
         if(!record)continue;
         const row=body.insertRow(), s=record.stats[key];
         const change=delta==null?'Unknown':(delta>0?'+':'')+delta.toFixed(2)+' pp';
         for(const value of [label,i?'B':'A',s.known+' / '+record.count,display(s.minimum),
             display(s.mean),display(s.maximum),s.population_sd?.toFixed(2)??'Unknown',
             i&&a?change:''])row.insertCell().textContent=value;
       }
     }
     out.append(table);
   }
   for(const [i,id] of ['a','b'].entries()){
     const picker=h('rec-'+id), info=h('info-'+id);
     h('open-'+id).onclick=()=>picker.click();
     picker.onchange=async()=>{
       const file=picker.files[0];picker.value='';if(!file)return;
       slots[i]=null;compare();info.textContent='Checking…';
       h('open-'+id).disabled=true;
       try{
         if(file.size>65536)throw Error();
         const text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer());
         const record=await call({action:'recording_inspect',text});
         slots[i]=record;
         info.replaceChildren(el('strong',file.name+' · '+record.count+(record.count===1?' sample':' samples')),
           el('div',record.first+' → '+record.last),el('div','SHA-256 · '+record.file_sha256));
         compare();
       }catch(e){info.textContent='Could not verify recording. Use an unedited export.'}
       finally{h('open-'+id).disabled=false}
     };
   }
   function reading(sample,key){
     const value=sample[key];
     if(key.endsWith('_percent'))return value;
     const free=value.available_percent;
     return free==null?null:key==='working_volume'?free:Math.round((100-free)*100)/100;
   }
   const fmt=n=>n==null?'Unknown':n+'%';
   function draw(){
     const latest=history.at(-1), cards=h('metrics');
     cards.replaceChildren();
     for(const [label,key,color] of metrics){
       const node=el('div'), series=history.map(s=>reading(s,key));
       node.append(el('span',label),el('strong',fmt(series.at(-1))));
       const graph=el('canvas');graph.width=320;graph.height=96;
       graph.setAttribute('aria-hidden','true');
       const ctx=graph.getContext('2d');
       ctx.strokeStyle='#828a9755';
       for(const y of [6,48,90]){ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(320,y);ctx.stroke()}
       ctx.strokeStyle=color;ctx.fillStyle=color;ctx.lineWidth=3;
       let prev=null;
       series.forEach((v,i)=>{
         if(v==null){prev=null;return}
         const x=314-(series.length-1-i)*308/Math.max(9,series.length-1),y=90-v*.84;
         if(prev){ctx.beginPath();ctx.moveTo(...prev);ctx.lineTo(x,y);ctx.stroke()}
         ctx.beginPath();ctx.arc(x,y,3,0,Math.PI*2);ctx.fill();prev=[x,y];
       });
       node.append(graph);
       if(!key.endsWith('_percent'))node.append(el('small','Free · '+qty(latest[key].available_bytes)));
       cards.append(node);
     }
     const body=h('samples');body.replaceChildren();
     for(const s of history.slice().reverse()){
       const row=el('tr');row.append(el('td',s.completed_utc));
       for(const [,key] of metrics)row.append(el('td',fmt(reading(s,key))));
       body.append(row);
     }
     save.disabled=exporting;h('history').hidden=false;
     h('stamp').textContent=history.length+' / 60 samples · Latest '+latest.completed_utc;
   }
   function halt(message='Stopped'){
     generation++;active=false;clearTimeout(timer);stop.disabled=true;
     start.disabled=pending;status.textContent=message;
   }
   async function poll(id){
     if(id!==generation||!active)return;
     pending=true;
     try{
       const data=await call({action:'sample'});
       if(id!==generation||!box.open)return;
       history.push(data);if(history.length>60)history.shift();
       draw();status.textContent='Monitoring';
     }catch(e){
       if(id===generation)halt('Stopped · Sample unavailable. Wait for any capture to finish and retry.');
     }finally{
       pending=false;start.disabled=active;
       if(active&&id===generation)timer=setTimeout(()=>poll(id),5000);
     }
   }
   start.onclick=()=>{
     if(pending||active||!box.open)return;
     save.disabled=true;notice.textContent='';history.length=0;h('metrics').replaceChildren();h('samples').replaceChildren();
     h('history').hidden=true;h('stamp').textContent='';
     active=true;start.disabled=true;stop.disabled=false;status.textContent='Sampling…';
     poll(++generation);
   };
   stop.onclick=()=>halt();
   box.addEventListener('close',()=>halt());
   window.addEventListener('pagehide',()=>halt());
 }
 monitor();
 function card(parent,name,value,state){
   const node=el('div',undefined,'hw-card'), line=el('div',undefined,'hw-bar');
   const right=el('span',value);if(state)right.dataset.state=state;
   line.append(el('strong',name),right);node.append(line);parent.append(node);return node;
 }
 function observe(text,name,response){
   const v=response.view, inv=v.inventory, out=h('observed');
   snapshot=text;invalidate();h('origin').textContent=name+' · '+v.source.inventory_utc;
   out.replaceChildren(el('div','Observed · point in time','eyebrow'),
     el('h3',inv.cpu_models?.join(' / ')||'CPU model unknown'));
   card(out,'CPU topology',qty(inv.physical_cores,false)+' cores · '+qty(inv.logical_processors,false)+' logical');
   function memory(label,m){
     const node=card(out,label,qty(m.available_bytes)+' available / '+qty(m.total_bytes));
     if(m.available_percent!=null){
       const meter=el('meter');meter.max=100;meter.value=Number(m.available_percent);
       meter.setAttribute('aria-label',label+' available percent');node.append(meter);
     }
   }
   memory('RAM',inv.ram);memory('Working volume',inv.working_volume);
   for(const d of inv.devices)memory(d.name,d.memory);
   if(!inv.devices.length)out.append(el('p','NVIDIA memory unknown'));
   proof(response);
 }
 function proof(response){h('json').textContent=response.evidence;h('proof').hidden=false}
 async function inspect(text,name){
   const result=await call({action:'plan',text,rows:[],changes:{}});observe(text,name,result);
 }
 pick('load','source',inspect);
 h('capture').onclick=()=>task(async()=>inspect((await call({action:'capture'})).text,'Local capture'));
 function scenario(title,data,required){
   const panel=el('div',undefined,'hw-result');
   const heading=el('h3',title+' · '+data.status,'hw-status');heading.dataset.state=data.status;
   panel.append(heading);
   function margin(label,row,cost,bytes){
     if(cost==null)return;
     const detail=row.status==='UNKNOWN'?'Unknown':row.status==='DEFICIT'?
       qty(row.deficit,bytes)+' short':qty(row.headroom,bytes)+' left';
     card(panel,label,qty(cost,bytes)+' required · '+detail,row.status);
   }
   const r=data.resources;
   margin('Physical cores',r.physical_cores,required.physical_cores,false);
   margin('Logical CPUs',r.logical_processors,required.logical_processors,false);
   margin('RAM',r.ram,required.ram_bytes,true);
   margin('Storage',r.working_volume,required.working_volume_bytes,true);
   if(required.single_gpu_bytes!=null){
     card(panel,'Single GPU',qty(required.single_gpu_bytes)+' required · '+r.single_gpu.status,r.single_gpu.status);
     for(const d of r.single_gpu.devices)margin(d.name,d,required.single_gpu_bytes,true);
   }
   h('plan').append(panel);
 }
 h('run').onclick=()=>{
   invalidate();task(async()=>{
     if(!snapshot||!rows.length)throw Error('Choose an inventory and add at least one workload.');
     const items=rows.map(({text,input})=>{
       if(!input.reportValidity())throw Error('Copies must be a positive whole number.');
       return {text,count:input.valueAsNumber};
     });
     const result=await call({action:'plan',text:snapshot,rows:items,changes:values('changes')});
     const {report:r,hypothetical:hyp}=result.view;
     h('plan').append(el('h3','Declared mix · '+r.total_instances+' copies'));
     scenario('Available',r.available,r.required);scenario('Total',r.total,r.required);
     if(hyp)scenario('Hypothetical total',hyp.total,r.required);
     proof(result);h('plan').scrollIntoView({block:'nearest'});
   });
 };
})();
"""
