"""Client-side geographic coordinate workspace and generalized land reference."""

from holosim.envpath_maps_land import LAND_POLYGONS_JSON

CSS = r"""
#maps-panel{position:relative;margin:20px 24px;padding:18px;border:1px solid var(--line);border-radius:16px;background:var(--surface);min-width:0}
#maps-panel[hidden]{display:none}
.maps-header{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:14px}
.maps-header h2{margin:0}
.maps-layout{display:grid;grid-template-columns:minmax(0,1fr) 270px;grid-template-rows:minmax(0,1fr);gap:14px;height:clamp(340px,calc(100dvh - 180px),760px)}
.maps-viewport{position:relative;min-width:0;min-height:0;height:100%;box-sizing:border-box;overflow:hidden;border:1px solid #263348;border-radius:12px;background:#060b15}
#maps-canvas{display:block;width:100%;height:100%;touch-action:none;cursor:crosshair}
.maps-controls{display:flex;flex-direction:column;gap:8px;min-width:0;min-height:0;overflow-y:auto;box-sizing:border-box;padding:12px;border:1px solid var(--line);border-radius:12px;background:var(--field)}
.maps-controls>*{flex-shrink:0;min-width:0;max-width:100%;box-sizing:border-box}
.maps-controls h3{margin:4px 0}
.maps-controls input,.maps-controls select{width:100%;min-width:0;box-sizing:border-box;margin:0}
.maps-controls label{display:block}
.maps-controls .maps-toggle{display:flex;align-items:center;gap:8px}
.maps-controls .maps-toggle input{width:auto;flex:0 0 auto}
.maps-actions{display:flex;gap:8px;flex-wrap:wrap}
#maps-coordinates,#maps-distance{font:13px/1.6 monospace;font-variant-numeric:tabular-nums;color:var(--accent);white-space:pre-wrap;overflow-wrap:anywhere}
.maps-caption{margin:10px 0 0;color:var(--muted);font-size:.85rem}
@media(max-width:900px){
  #maps-panel{margin:12px;padding:12px}
  .maps-layout{grid-template-columns:minmax(0,1fr);grid-template-rows:auto auto;height:auto}
  .maps-viewport{height:clamp(300px,50vh,600px)}
  .maps-controls{overflow-y:visible}
}
"""

HTML = r"""
<section id="maps-panel" aria-labelledby="maps-heading" hidden>
  <div class="maps-header">
    <div><h2 id="maps-heading" tabindex="-1">Maps</h2><p class="small">Geographic coordinate grid</p></div>
    <button id="maps-close" type="button">Close</button>
  </div>
  <div class="maps-layout">
    <div class="maps-viewport"><canvas id="maps-canvas" aria-label="Interactive latitude and longitude grid"></canvas></div>
    <aside class="maps-controls" aria-label="Map controls">
      <h3>View</h3>
      <label class="maps-toggle"><input id="maps-land" type="checkbox" checked> Land reference</label>
      <label for="maps-zoom">Zoom</label>
      <input id="maps-zoom" type="range" min="1" max="32" step="1" value="1">
      <button id="maps-reset" type="button">Reset view</button>
      <h3>Add marker</h3>
      <label for="maps-name">Name</label>
      <input id="maps-name" type="text" maxlength="80" placeholder="Location name">
      <label for="maps-latitude">Latitude (degrees)</label>
      <input id="maps-latitude" type="number" min="-90" max="90" step="any">
      <label for="maps-longitude">Longitude (degrees)</label>
      <input id="maps-longitude" type="number" min="-180" max="180" step="any">
      <button id="maps-add" type="button">Add marker</button>
      <p id="maps-status" class="small" role="status"></p>
      <h3>Markers</h3>
      <label for="maps-marker">Selected marker</label>
      <select id="maps-marker"></select>
      <div id="maps-coordinates">No marker selected.</div>
      <div class="maps-actions"><button id="maps-center" type="button" disabled>Center</button><button id="maps-remove" type="button" disabled>Remove</button></div>
      <h3>Distance between last two markers</h3>
      <div id="maps-distance">Add two markers.</div>
      <p class="small">Approximate spherical great-circle distance, not a route.</p>
    </aside>
  </div>
  <p class="maps-caption"><span>Natural Earth (1:110m land)</span> · Generalized land reference, not a street map. Markers are user-entered coordinates, not independently observed locations. Drag to pan; click the grid to fill coordinate fields. Markers remain only in this open page.</p>
</section>
"""

JS = "const mapsLandPolygons = " + LAND_POLYGONS_JSON + ";\n" + r"""
const mapsWorkspace = (() => {
  const get = id => document.getElementById(id);
  const panel = get('maps-panel'), button = get('maps-open');
  const canvas = get('maps-canvas'), context = canvas.getContext('2d');
  const zoom = get('maps-zoom'), name = get('maps-name'), land = get('maps-land');
  const landBounds = mapsLandPolygons.map(rings => {
    let minLon=180,maxLon=-180,minLat=90,maxLat=-90;
    for(const ring of rings) for(const [lon,lat] of ring){
      minLon=Math.min(minLon,lon);maxLon=Math.max(maxLon,lon);
      minLat=Math.min(minLat,lat);maxLat=Math.max(maxLat,lat);
    }
    return {rings,minLon,maxLon,minLat,maxLat};
  });
  const latitude = get('maps-latitude'), longitude = get('maps-longitude');
  const marker = get('maps-marker'), status = get('maps-status');
  const coordinates = get('maps-coordinates'), distance = get('maps-distance');
  const centerButton = get('maps-center'), removeButton = get('maps-remove');
  const markers = [];
  let nextId = 1, centerLat = 0, centerLon = 0, drag = null, projected = [];
  const wrap = lon => ((lon + 180) % 360 + 360) % 360 - 180;
  const clampLat = lat => Math.max(-90, Math.min(90, lat));
  const radians = degrees => degrees * Math.PI / 180;
  function distanceKm(a, b) {
    const dLat = radians(b.lat - a.lat), dLon = radians(wrap(b.lon - a.lon));
    const h = Math.sin(dLat / 2)**2 + Math.cos(radians(a.lat)) *
      Math.cos(radians(b.lat)) * Math.sin(dLon / 2)**2;
    return 2 * 6371.0088 * Math.asin(Math.sqrt(Math.max(0, Math.min(1, h))));
  }
  function selected() { return markers.find(point => String(point.id) === marker.value); }
  function updateInspector() {
    const point = selected();
    coordinates.textContent = point ? 'Lat: ' + point.lat.toFixed(6) + '\nLon: ' + point.lon.toFixed(6) : 'No marker selected.';
    centerButton.disabled = removeButton.disabled = !point;
    distance.textContent = markers.length >= 2 ?
      distanceKm(markers[markers.length - 2], markers[markers.length - 1]).toFixed(3) + ' km' : 'Add two markers.';
  }
  function refreshMarkers(id) {
    marker.replaceChildren();
    for (const point of markers) {
      const option = document.createElement('option');
      option.value = String(point.id);
      option.textContent = point.name;
      marker.append(option);
    }
    if (id !== undefined) marker.value = String(id);
    if (marker.selectedIndex < 0 && markers.length) marker.selectedIndex = markers.length - 1;
    updateInspector();
    draw();
  }
  function scaleFor(rect) {
    return Math.min(rect.width / 360, rect.height / 180) * Number(zoom.value);
  }
  function draw() {
    if (panel.hidden || !context) return;
    const rect = canvas.getBoundingClientRect(), w = rect.width, h = rect.height;
    if (w < 1 || h < 1) return;
    const ratio = Math.min(window.devicePixelRatio || 1, 2, 2048 / Math.max(w,h));
    const bw = Math.max(1,Math.round(w*ratio)), bh = Math.max(1,Math.round(h*ratio));
    if (canvas.width !== bw || canvas.height !== bh) { canvas.width = bw; canvas.height = bh; }
    const ctx = context, scale = scaleFor(rect);
    ctx.setTransform(bw/w,0,0,bh/h,0,0);
    ctx.fillStyle='#060b15'; ctx.fillRect(0,0,w,h);
    const top = Math.max(0,h/2-(90-centerLat)*scale);
    const bottom = Math.min(h,h/2-(-90-centerLat)*scale);
    const left = Math.max(0,w/2-180*scale), right = Math.min(w,w/2+180*scale);
    ctx.save();
    ctx.beginPath(); ctx.rect(left,top,right-left,bottom-top); ctx.clip();
    ctx.fillStyle='#0d1728'; ctx.fillRect(left,top,right-left,bottom-top);
    if(land.checked){
      ctx.fillStyle='#253c39';ctx.strokeStyle='#54766d';ctx.lineWidth=0.8;
      // Use native polygon longitudes and shifted copies, not a per-vertex
      // wrap that would connect unrelated coastlines across the map seam.
      for(const polygon of landBounds){
        if(h/2-(polygon.minLat-centerLat)*scale<top ||
           h/2-(polygon.maxLat-centerLat)*scale>bottom) continue;
        for(const shift of [-360,0,360]){
          if(w/2+(polygon.maxLon-centerLon+shift)*scale<left ||
             w/2+(polygon.minLon-centerLon+shift)*scale>right) continue;
          ctx.beginPath();
          for(const ring of polygon.rings){
            for(let i=0;i<ring.length;i++){
              const [lon,lat]=ring[i], x=w/2+(lon-centerLon+shift)*scale, y=h/2-(lat-centerLat)*scale;
              if(i===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);
            }
            ctx.closePath();
          }
          ctx.fill('evenodd');ctx.stroke();
        }
      }
    }
    const step = [1,2,5,10,15,30,45,90].find(value => value*scale >= 52) || 90;
    ctx.lineWidth=1; ctx.font='11px monospace';
    for (let lat=-90;lat<=90;lat+=step) {
      const y=h/2-(lat-centerLat)*scale;
      if (y<top||y>bottom) continue;
      ctx.strokeStyle=lat===0?'#557e8d':'#25364d';
      ctx.beginPath(); ctx.moveTo(left,y); ctx.lineTo(right,y); ctx.stroke();
      ctx.fillStyle='#95acc6'; ctx.fillText(lat+'°',left+6,y-4);
    }
    for (let lon=-180;lon<180;lon+=step) {
      const x=w/2+wrap(lon-centerLon)*scale;
      if (x<left||x>right) continue;
      ctx.strokeStyle=lon===0?'#557e8d':'#25364d';
      ctx.beginPath(); ctx.moveTo(x,top); ctx.lineTo(x,bottom); ctx.stroke();
      ctx.fillStyle='#95acc6'; ctx.fillText(lon+'°',x+4, Math.min(bottom-4,top+13));
    }
    ctx.strokeStyle='#41546d'; ctx.strokeRect(left+0.5,top+0.5,Math.max(0,right-left-1),Math.max(0,bottom-top-1));
    projected = [];
    for (const point of markers) {
      const x=w/2+wrap(point.lon-centerLon)*scale, y=h/2-(point.lat-centerLat)*scale;
      if(x<left||x>right||y<top||y>bottom) continue;
      projected.push({point,x,y});
      const active=String(point.id)===marker.value;
      ctx.fillStyle=active?'#6df5d2':'#b5cfff';
      ctx.beginPath(); ctx.arc(x,y,active?6:4,0,Math.PI*2); ctx.fill();
      if(active){ctx.font='12px monospace'; ctx.fillText(point.name,x+10,y-9);}
    }
    ctx.restore();
    ctx.fillStyle='#95acc6';ctx.font='11px monospace';
    ctx.fillText('Center '+centerLat.toFixed(3)+'°, '+centerLon.toFixed(3)+'°',12,h-12);
  }
  function show(value) {
    panel.hidden=!value; button.setAttribute('aria-expanded',String(value));
    if(value){updateInspector();draw();get('maps-heading').focus();}
    else drag=null;
  }
  get('maps-add').onclick=()=>{
    const label=name.value.trim(), lat=latitude.valueAsNumber, lon=longitude.valueAsNumber;
    if(!label||label.length>80||!Number.isFinite(lat)||!Number.isFinite(lon)||lat<-90||lat>90||lon<-180||lon>180){
      status.textContent='Enter a name and valid latitude and longitude.';return;
    }
    if(markers.length>=128){status.textContent='Marker limit reached (128).'; return;}
    const point={id:nextId++,name:label,lat,lon};
    markers.push(point);refreshMarkers(point.id);
    status.textContent='Marker added. Not retained.';
  };
  marker.addEventListener('change',()=>{updateInspector();draw();});
  centerButton.onclick=()=>{
    const point=selected();if(!point)return;
    centerLat=point.lat;centerLon=wrap(point.lon);draw();
  };
  removeButton.onclick=()=>{
    const point=selected();if(!point)return;
    markers.splice(markers.indexOf(point),1);refreshMarkers();
    status.textContent='Marker removed.';
  };
  get('maps-reset').onclick=()=>{centerLat=centerLon=0;zoom.value='1';draw();};
  zoom.addEventListener('input',draw);
  land.addEventListener('change',draw);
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
    const scale=scaleFor(canvas.getBoundingClientRect());
    centerLon=wrap(centerLon-dx/scale);centerLat=clampLat(centerLat+dy/scale);
    drag.x=event.clientX;drag.y=event.clientY;draw();
  });
  canvas.addEventListener('pointerup',event=>{
    if(!drag||drag.id!==event.pointerId)return;
    if(!drag.moved){
      const rect=canvas.getBoundingClientRect(),scale=scaleFor(rect);
      const x=event.clientX-rect.left,y=event.clientY-rect.top;
      let nearest=null,best=12;
      for(const p of projected){
        const d=Math.hypot(p.x-x,p.y-y);
        if(d<best){nearest=p;best=d;}
      }
      if(nearest){marker.value=String(nearest.point.id);updateInspector();draw();}
      else{
        const lat=centerLat+(rect.height/2-y)/scale, offset=(x-rect.width/2)/scale;
        if(lat>=-90&&lat<=90&&Math.abs(offset)<=180){
          latitude.value=lat.toFixed(6);longitude.value=wrap(centerLon+offset).toFixed(6);
        }
      }
    }
    drag=null;
  });
  canvas.addEventListener('pointercancel',()=>{drag=null;});
  canvas.addEventListener('lostpointercapture',()=>{drag=null;});
  new ResizeObserver(draw).observe(canvas);
  return {panel,button,show};
})();
"""
