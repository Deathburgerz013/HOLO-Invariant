"""Local, explicitly simulated Universe workspace for EnvPath."""

CSS = r"""
#universe-panel{position:relative;margin:20px 24px;padding:18px;border:1px solid var(--line);border-radius:16px;background:var(--surface);min-width:0}
#universe-panel[hidden]{display:none} #universe-panel:fullscreen{margin:0;border:0;border-radius:0;overflow:auto;box-sizing:border-box} .universe-header-actions{display:flex;gap:8px;flex-wrap:wrap}
.universe-header{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:14px}
.universe-header h2{margin:0}
.universe-layout{display:grid;grid-template-columns:minmax(0,1fr) 225px;gap:14px;height:clamp(340px,calc(100dvh - 180px),760px);grid-template-rows:minmax(0,1fr)}
.universe-viewport{position:relative;min-width:0;min-height:0;height:100%;box-sizing:border-box;overflow:hidden;background:#030610;border:1px solid #263348;border-radius:12px}
#universe-canvas{display:block;width:100%;height:100%;touch-action:none;cursor:crosshair}
.universe-controls{min-height:0;overflow-y:auto;box-sizing:border-box;display:flex;flex-direction:column;gap:10px;min-width:0;padding:12px;border:1px solid var(--line);border-radius:12px;background:var(--field)}
.universe-controls>*{flex-shrink:0;min-width:0;max-width:100%;box-sizing:border-box}.universe-controls h3{margin:0 0 4px}
.universe-controls label{display:block}.universe-controls .universe-toggle{display:flex;align-items:center;gap:8px}.universe-controls .universe-toggle input{width:auto;flex:0 0 auto}
.universe-controls input,.universe-controls select{width:100%;min-width:0;margin:0;box-sizing:border-box}
#universe-coordinates{white-space:pre-wrap;font-family:monospace;font-variant-numeric:tabular-nums;line-height:1.65;color:var(--accent)}
#universe-time{font-variant-numeric:tabular-nums}
.universe-caption{margin:10px 0 0;color:var(--muted);font-size:.85rem}
@media(max-width:900px){
  #universe-panel{margin:12px;padding:12px}
  .universe-layout{grid-template-columns:minmax(0,1fr);grid-template-rows:auto auto;height:auto}
  .universe-viewport{height:clamp(300px,50vh,600px)} .universe-controls{overflow-y:visible}
}
"""

HTML = r"""
<section id="universe-panel" aria-labelledby="universe-heading" hidden>
  <div class="universe-header">
    <div><h2 id="universe-heading" tabindex="-1">Universe</h2>
      <p class="small">Simulated star field</p></div>
    <div class="universe-header-actions"><button id="universe-fullscreen" type="button" aria-pressed="false">Fullscreen</button><button id="universe-close" type="button">Close</button></div>
  </div>
  <div class="universe-layout">
    <div class="universe-viewport">
      <canvas id="universe-canvas" aria-label="Interactive simulated stellar field"></canvas>
    </div>
    <aside class="universe-controls" aria-label="Universe controls">
      <h3>Object inspector</h3>
      <label for="universe-object">Star</label>
      <select id="universe-object"></select>
      <div id="universe-coordinates"></div>
      <h3>Display</h3><label class="universe-toggle"><input id="universe-grid" type="checkbox" checked> Coordinate grid</label><label class="universe-toggle"><input id="universe-labels" type="checkbox"> Star labels</label><h3>Camera</h3><label class="universe-toggle"><input id="universe-focus" type="checkbox"> Follow selected star</label>
      <label for="universe-zoom">Zoom</label>
      <input id="universe-zoom" type="range" min="0.5" max="3" step="0.1" value="1">
      <label for="universe-yaw">Rotation</label>
      <input id="universe-yaw" type="range" min="-180" max="180" step="1" value="0">
      <label for="universe-pitch">Inclination</label>
      <input id="universe-pitch" type="range" min="-80" max="80" step="1" value="28">
      <button id="universe-camera-reset" type="button">Reset camera</button>
      <h3>Simulation</h3>
      <button id="universe-play" type="button" aria-pressed="false">Play</button>
      <label for="universe-speed">Speed</label>
      <input id="universe-speed" type="range" min="0.25" max="4" step="0.25" value="1">
      <span id="universe-time">0.0 s</span>
      <button id="universe-time-reset" type="button">Reset time</button>
    </aside>
  </div>
  <p class="universe-caption">128 generated stars. Synthetic coordinates in simulation units, not an astronomical catalog or measured physical model. Drag to rotate; click a star to inspect it.</p>
</section>
"""

JS = r"""
const universeWorkspace = (() => {
  const get = id => document.getElementById(id);
  const panel = get('universe-panel'), button = get('universe-open');
  const canvas = get('universe-canvas'), context = canvas.getContext('2d');
  const object = get('universe-object'), coordinates = get('universe-coordinates');
  const zoom = get('universe-zoom'), yaw = get('universe-yaw'), pitch = get('universe-pitch');
  const speed = get('universe-speed'), play = get('universe-play');
  const grid=get("universe-grid"),labels=get("universe-labels"),focus=get("universe-focus"); const tau = Math.PI * 2;
  let seed = 127381;
  function random() {
    seed = (Math.imul(seed,1664525)+1013904223)>>>0;
    return seed/4294967296;
  }
  const stars = Array.from({length:128},(_,i) => {
    const radius = 0.10+0.90*Math.sqrt(random());
    const angle = (i%4)*tau/4+radius*4.5+(random()-0.5);
    return {id:'Holo-'+String(i+1).padStart(3,'0'),radius,angle,
      height:(random()-0.5)*(0.08+radius*0.30),
      brightness:0.45+random()*0.55,size:0.7+random()*1.8,
      color:['#a8c8ff','#e3ecff','#ffc8a3','#c7b4ff'][i%4]};
  });
  stars.forEach((star,i) => {
    const option = document.createElement('option');
    option.value = String(i);
    option.textContent = star.id;
    object.append(option);
  });
  let time = 0, playing = false, frame = 0, previous = null;
  let projected = [], drag = null;
  function position(star) {
    const angle = star.angle+time*0.035/(0.40+star.radius);
    return {x:Math.cos(angle)*star.radius,y:star.height,z:Math.sin(angle)*star.radius};
  }
  function updateInspector() {
    const p = position(stars[Number(object.value)]);
    coordinates.textContent = 'X: '+p.x.toFixed(4)+'\nY: '+p.y.toFixed(4)+'\nZ: '+p.z.toFixed(4);
    get('universe-time').textContent = time.toFixed(1)+' s';
  }
  function draw() {
    if (panel.hidden || !context) return;
    const rect = canvas.getBoundingClientRect();
    if (rect.width<1 || rect.height<1) return;
    const w=rect.width,h=rect.height;
    const scale=Math.min(window.devicePixelRatio||1,2,2048/Math.max(w,h));
    const bw=Math.max(1,Math.round(w*scale)),bh=Math.max(1,Math.round(h*scale));
    if (canvas.width!==bw || canvas.height!==bh) {
      canvas.width=bw; canvas.height=bh;
    }
    const ctx=context;
    ctx.reset();
    ctx.setTransform(bw/w,0,0,bh/h,0,0);
    const bg=ctx.createRadialGradient(w/2,h/2,10,w/2,h/2,Math.max(w,h)*0.65);
    bg.addColorStop(0,'#15213d'); bg.addColorStop(0.45,'#080e20'); bg.addColorStop(1,'#02040b');
    ctx.fillStyle=bg; ctx.fillRect(0,0,w,h);
    const a=Number(yaw.value)*Math.PI/180,b=Number(pitch.value)*Math.PI/180;
    const base=Math.min(w,h)*0.42*Number(zoom.value);
    const target=focus.checked?position(stars[Number(object.value)]):{x:0,y:0,z:0};
    function project(p) {
      p={x:p.x-target.x,y:p.y-target.y,z:p.z-target.z};
      const x=p.x*Math.cos(a)+p.z*Math.sin(a);
      const z=-p.x*Math.sin(a)+p.z*Math.cos(a);
      const y=p.y*Math.cos(b)-z*Math.sin(b);
      const depth=p.y*Math.sin(b)+z*Math.cos(b);
      const perspective=3.8/(3.8-depth);
      return {x:w/2+x*base*perspective,y:h/2-y*base*perspective,depth,perspective};
    }
    if(grid.checked) { ctx.lineWidth=1; ctx.strokeStyle='rgba(101,145,210,0.18)';
    for (const radius of [0.25,0.5,0.75,1.0]) {
      ctx.beginPath();
      for (let i=0;i<=72;i++) {
        const t=tau*i/72,p=project({x:radius*Math.cos(t),y:0,z:radius*Math.sin(t)});
        if(i===0) ctx.moveTo(p.x,p.y); else ctx.lineTo(p.x,p.y);
      }
      ctx.stroke();
    }
    for (const [end,label,color] of [
      [{x:1.18,y:0,z:0},'X','#f59f9f'],
      [{x:0,y:1.18,z:0},'Y','#8ae6b5'],
      [{x:0,y:0,z:1.18},'Z','#99baff']
    ]) {
      const origin=project({x:0,y:0,z:0}),p=project(end);
      ctx.strokeStyle=color;ctx.globalAlpha=0.4;
      ctx.beginPath();ctx.moveTo(origin.x,origin.y);ctx.lineTo(p.x,p.y);ctx.stroke();
      ctx.globalAlpha=1;ctx.fillStyle=color;ctx.font='11px monospace';ctx.fillText(label,p.x+5,p.y-5);
    }
    } projected=stars.map((star,i)=>({...project(position(star)),star,i}));
    projected.sort((a,b)=>a.depth-b.depth);
    for (const p of projected) {
      const radius=p.star.size*p.perspective;
      const halo=ctx.createRadialGradient(p.x,p.y,0,p.x,p.y,radius*6);
      halo.addColorStop(0,p.star.color);halo.addColorStop(1,'transparent');
      ctx.globalAlpha=p.star.brightness*0.4;ctx.fillStyle=halo;
      ctx.beginPath();ctx.arc(p.x,p.y,radius*6,0,tau);ctx.fill();
      ctx.globalAlpha=p.star.brightness;ctx.fillStyle=p.star.color;
      ctx.beginPath();ctx.arc(p.x,p.y,radius,0,tau);ctx.fill();
    }
    ctx.globalAlpha=1;
    if(labels.checked){ctx.fillStyle="#aec3e0";ctx.font="10px monospace";for(const p of projected){if(p.i!==Number(object.value))ctx.fillText(p.star.id,p.x+6,p.y-6);}} const selected=projected.find(p=>p.i===Number(object.value));
    if(selected) {
      ctx.strokeStyle='#6df5d2';ctx.lineWidth=1.5;
      ctx.beginPath();ctx.arc(selected.x,selected.y,10,0,tau);ctx.stroke();
      ctx.fillStyle='#c8fff0';ctx.font='12px monospace';
      ctx.fillText(selected.star.id,selected.x+15,selected.y-12);
    }
    updateInspector();
  }
  function tick(now) {
    if (!playing || panel.hidden) return;
    if(previous!==null) time+=Math.min(0.1,(now-previous)/1000)*Number(speed.value);
    previous=now;draw();frame=requestAnimationFrame(tick);
  }
  function setPlaying(value) {
    playing=value;play.textContent=value?'Pause':'Play';
    play.setAttribute('aria-pressed',String(value));
    cancelAnimationFrame(frame);previous=null;
    if(playing&&!panel.hidden) frame=requestAnimationFrame(tick);
  }
  const fullscreen=get("universe-fullscreen");
  fullscreen.disabled=!document.fullscreenEnabled || !panel.requestFullscreen;
  function syncFullscreen(){const active=document.fullscreenElement===panel;fullscreen.setAttribute("aria-pressed",String(active));fullscreen.textContent=active?"Exit fullscreen":"Fullscreen";draw();}
  document.addEventListener("fullscreenchange",syncFullscreen);
  fullscreen.onclick=async()=>{try{if(document.fullscreenElement===panel){await document.exitFullscreen();}else{await panel.requestFullscreen();}syncFullscreen();}catch(error){fullscreen.textContent="Fullscreen unavailable";}};
  function show(value) {
    if(!value&&document.fullscreenElement===panel)document.exitFullscreen().catch(()=>{});
    panel.hidden=!value;button.setAttribute('aria-expanded',String(value));
    if(value) {draw();get('universe-heading').focus();}
    else {setPlaying(false);drag=null;}
  }
  [grid,labels,focus].forEach(input=>input.addEventListener("change",draw)); object.addEventListener('change',draw);
  [zoom,yaw,pitch].forEach(input=>input.addEventListener('input',draw));
  play.onclick=()=>setPlaying(!playing);
  get('universe-time-reset').onclick=()=>{time=0;previous=null;draw();};
  get('universe-camera-reset').onclick=()=>{zoom.value='1';yaw.value='0';pitch.value='28';focus.checked=false;draw();};
  canvas.addEventListener('pointerdown',event=>{
    if(!event.isPrimary||event.button!==0)return;
    drag={id:event.pointerId,x:event.clientX,y:event.clientY,moved:false};
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener('pointermove',event=>{
    if(!drag||drag.id!==event.pointerId)return;
    const dx=event.clientX-drag.x,dy=event.clientY-drag.y;
    if(!drag.moved&&Math.hypot(dx,dy)<4)return;
    drag.moved=true;
    yaw.value=String(((Number(yaw.value)+dx*0.6+540)%360+360)%360-180);
    pitch.value=String(Math.max(-80,Math.min(80,Number(pitch.value)+dy*0.6)));
    drag.x=event.clientX;drag.y=event.clientY;draw();
  });
  canvas.addEventListener('pointerup',event=>{
    if(!drag||drag.id!==event.pointerId)return;
    if(!drag.moved) {
      const rect=canvas.getBoundingClientRect();
      let nearest=null,distance=15;
      for (const p of projected) {
        const d=Math.hypot(p.x-(event.clientX-rect.left),p.y-(event.clientY-rect.top));
        if(d<distance){nearest=p;distance=d;}
      }
      if(nearest){object.value=String(nearest.i);draw();}
    }
    drag=null;
  });
  canvas.addEventListener('pointercancel',()=>{drag=null;});
  canvas.addEventListener('lostpointercapture',()=>{drag=null;});
  new ResizeObserver(draw).observe(canvas);
  return {panel,button,show};
})();
"""
