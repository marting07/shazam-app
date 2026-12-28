'use strict';
const el=id=>document.getElementById(id);
const fmt=n=>n.toLocaleString('es-MX',{maximumFractionDigits:2});
const blue='#91baff', mint='#5de4c3', coral='#ff8256', gold='#ffda65';
let defaults,cfg,shown,result,heat,layer='both',anchor=0,target=0;
let timer,busy=false,revision=0;
const numberOptions=values=>values.map(n=>[n,fmt(n)]);
const controls=[
 ['dsp','frequency','Frecuencia',40,16000,1,' Hz'],
 ['dsp','spacing','Separación',1,2000,1,' Hz'],
 ['dsp','phase','Fase',-180,180,1,'°'],
 ['dsp','amplitude','Amplitud',0,1,.01,''],
 ['dsp','rate','Muestreo (Hz)',numberOptions([8000,16000,22050,44100])],
 ['dsp','window','Ventana',[['boxcar','Rectangular'],['hann','Hann'],['hamming','Hamming'],['blackman','Blackman']]],
 ['dsp','size','Longitud N',numberOptions([256,512,1024,2048,4096])],
 ['dsp','padding','FFT / N',[[1,'×1'],[2,'×2'],[4,'×4']]],
 ['dsp','hop','Salto',32,4096,1,''],
 ['dsp','overlap','Solapamiento',0,87.5,.1,' %'],
 ['dsp','noise','Ruido (σ)',0,200,1,''],
 ['selection','method','Selección',[['fixed','Umbral fijo'],['adaptive','Adaptativa'],['regions','Por regiones'],['prominence','Prominencia'],['suppress','Supresión']]],
 ['selection','threshold','Umbral',-100,-10,1,' dB'],
 ['selection','margin','Contraste',1,50,1,' dB'],
 ['selection','quota','Picos por región',1,20,1,''],
 ['selection','radius','Radio',1,12,1,' celdas'],
 ['selection','noiseCopy','Ruido (σ)',0,200,1,''],
 ['pairing','fan','Destinos por ancla',1,20,1,''],
 ['pairing','minimum','Espera mínima',0,200,1,''],
 ['pairing','maximum','Espera máxima',0,200,1,''],
 ['pairing','band','Banda ±',0,2048,1,''],
 ['pairing','freq_step','Agrupar filas',numberOptions([1,2,4,8,16])],
 ['pairing','time_step','Agrupar saltos',numberOptions([1,2,4,8,16])]
];
const notes={
 fixed:'Conserva los máximos sobre el umbral y elimina el interior de las mesetas.',
 adaptive:'Exige también superar la mediana de cada columna por el contraste indicado.',
 regions:'Conserva los puntos más intensos por región de 8 saltos × 32 filas.',
 prominence:'Aproximación local: el pico debe sobresalir respecto al promedio de 9 × 9 celdas en dB.',
 suppress:'Por orden de intensidad, descarta vecinos dentro del radio cuadrado seleccionado.'
};
const presets={
 alias:[{source:'tone',rate:8000,frequency:6000},'Un tono de 6 kHz muestreado a 8 kHz aparece en 2 kHz. Sube el muestreo a 16 kHz para recuperar la frecuencia original.'],
 leak:[{source:'tone',window:'boxcar',frequency:945,size:1024},'El tono no completa un número entero de ciclos. Compara los lóbulos laterales de la ventana rectangular con los de Hann.'],
 resolve:[{source:'tones',frequency:880,spacing:65,size:512},'Dos tonos separados por 65 Hz se confunden con 512 muestras. Cambia la longitud a 4096 y observa los dos máximos.'],
 time:[{source:'pulses',size:4096,hop:1024},'Los pulsos están separados por 50 ms. Reduce la ventana a 512 muestras y el salto a 64. Observa la separación en el espectrograma de la fase 02.'],
 pad:[{source:'tones',size:512,padding:4,spacing:55},'Alterna ×1 y ×4. Rellenar con ceros añade puntos al espectro, pero no alarga la observación ni separa por sí solo dos tonos cercanos.']
};
function buildControls(){
 for(const [group,id,title,options,max,step] of controls){
  const label=document.createElement('label'),select=Array.isArray(options);
  const input=document.createElement(select?'select':'input');
  input.id=id;label.append(title);
  if(select){
   for(const [value,text] of options)input.add(new Option(text,value));
  }else{
   Object.assign(input,{type:'range',min:options,max,step});
   const value=document.createElement('output');value.id=id+'Value';label.append(value);
  }
  label.append(input);
  el(group).insertBefore(label,group==='selection'?el('methodHelp'):null);
  input.oninput=()=>change(id,input.value);
 }
}
function change(id,value){
 if(id==='overlap')cfg.hop=Math.round(cfg.size*(1-Number(value)/100));
 else if(id==='noiseCopy')cfg.noise=Number(value);
 else cfg[id]=typeof cfg[id]==='number'?Number(value):value;
 if(id==='source')el('guide').textContent='';
 if(id==='minimum')cfg.maximum=Math.max(cfg.minimum,cfg.maximum);
 if(id==='maximum')cfg.minimum=Math.min(cfg.minimum,cfg.maximum);
 sync();
}
function sync(){
 cfg.hop=Math.min(cfg.size,Math.max(cfg.size/8,cfg.hop));
 cfg.padding=Math.min(cfg.padding,4096/cfg.size);
 cfg.band=Math.min(cfg.band,cfg.size*cfg.padding/2);
 el('source').value=cfg.source;
 const overlap=(1-cfg.hop/cfg.size)*100,values={...cfg,overlap,noiseCopy:cfg.noise};
 const visible={frequency:cfg.source!=='clip',phase:cfg.source!=='clip',amplitude:cfg.source!=='clip',
  spacing:cfg.source==='tones',margin:['adaptive','prominence'].includes(cfg.method),
  quota:cfg.method==='regions',radius:cfg.method==='suppress'};
 el('hop').min=cfg.size/8;el('hop').max=cfg.size;el('band').max=cfg.size*cfg.padding/2;
 for(const opt of el('padding').options)opt.disabled=opt.value*cfg.size>4096;
 for(const [,id,,,max,,unit] of controls){
  const input=el(id);input.parentElement.hidden=visible[id]===false;input.value=values[id];
  if(max!==undefined){
   let text=fmt(values[id])+unit;
   if(id==='noise'||id==='noiseCopy')text=(cfg.noise/1000).toFixed(3);
   if(id==='band')text=cfg.band+' · '+fmt(cfg.band*cfg.rate/(cfg.size*cfg.padding))+' Hz';
   if(id==='minimum'||id==='maximum')text=cfg[id]+' · '+fmt(cfg[id]*cfg.hop*1000/cfg.rate)+' ms';
   el(id+'Value').textContent=text;
  }
 }
 el('methodHelp').textContent=notes[cfg.method];
 revision++;clearTimeout(timer);timer=setTimeout(update,125);
 statusText('Calculando…');
}
function statusText(text,error=false){
 el('state').textContent=text;el('state').classList.toggle('error',error);
}
async function update(){
 if(busy)return;
 busy=true;
 const version=revision,params={...cfg};
 try{
  const response=await fetch('/api/experiment',{method:'POST',headers:{'Content-Type':'application/json','X-Lab':'1'},body:JSON.stringify(params)});
  if(!response.ok)throw Error(response.status);
  const data=await response.json();
  if(version!==revision)return;
  const sameGrid=shown&&['source','size','hop','padding','rate'].every(k=>shown[k]===params[k]);
  const old=sameGrid&&result.peaks[anchor];
  result=data;shown=params;
  anchor=Math.max(0,data.pairs.findIndex((group,i)=>group.length&&data.peaks[i][0]>=data.frames*.3));
  if(!data.pairs[anchor]?.length)anchor=Math.max(0,data.pairs.findIndex(group=>group.length));
  const match=old?data.peaks.findIndex(([t,f])=>t===old[0]&&f===old[1]):-1;
  if(match>=0)anchor=match;
  target=0;
  render();
  statusText('Local · '+fmt(data.peaks.length)+' picos · '+fmt(data.summary.total)+' pares');
 }catch(e){
  statusText('Sin actualizar. Revisa el servidor y vuelve a intentar.',true);
  console.error(e);
 }finally{
  busy=false;
  if(version!==revision){clearTimeout(timer);timer=setTimeout(update,40)}
 }
}
function surface(id){
 const c=el(id),w=c.clientWidth,h=c.clientHeight,r=Math.min(devicePixelRatio||1,2);
 c.width=Math.round(w*r);c.height=Math.round(h*r);
 const g=c.getContext('2d');g.scale(r,r);
 function dot(x,y,color,radius=2){
  g.fillStyle=color;g.beginPath();g.arc(x,y,radius,0,2*Math.PI);g.fill();
 }
 return {c,w,h,g,dot};
}
function ribbon(){
 const {w,h,g,dot}=surface('ribbon');
 g.scale(w/620,h/460);g.translate(313,230);g.rotate(-.27);
 const tau=2*Math.PI;
 for(let i=0;i<320;i++){
  const a=tau*i/320,r=205+70*Math.sin(i*47);
  dot(r*Math.cos(a),r*.75*Math.sin(a),'#91baff61',.85);
 }
 for(const tilt of [-.18,.76]){
  g.beginPath();g.ellipse(0,0,288,131,tilt,0,tau);
  g.strokeStyle='#91baff70';g.lineWidth=.85;g.stroke();
 }
 const wave=result.signal,scale=Math.max(.05,...wave.map(Math.abs));
 const grad=g.createLinearGradient(-260,0,260,0);
 for(const [pos,color] of [[0,'#4d89ff44'],[.32,'#4477ff'],[.57,'#a5c9ff'],[.76,'#386aff'],[1,'#2544ce33']])grad.addColorStop(pos,color);
 for(let i=0;i<=60;i++){
  const k=i/60;
  g.beginPath();
  for(let n=0;n<=380;n++){
   const u=n/380,p=Math.PI*u;
  const sample=wave[Math.floor(u*55)]/scale;
   const x=542*(u-.5)+Math.sin(p*3)*24*k;
   const y=Math.sin(p)*(133*Math.sin(p*2.35+k*3.1)+59*Math.sin(5*p-k*3)+sample*13);
   g.lineTo(x,y);
  }
  g.globalAlpha=.32+.55*k;g.strokeStyle=grad;g.lineWidth=1.1;g.stroke();
 }
 g.globalAlpha=1;
 for(const [x,y] of [[-245,-63],[248,26],[132,-140],[-104,141]]){
  g.shadowBlur=13;g.shadowColor='#679fff';dot(x,y,'#88b6ff',5);dot(x,y,'white',2.5);
 }
}
function axes(id,xmax,ymin,ymax,xunit,yunit,xmin=0){
 const {c,g,w,h,dot}=surface(id);
 const left=50,top=22,width=w-left-27,height=h-55;
 const x=v=>left+(v-xmin)*width/(xmax-xmin),y=v=>top+(ymax-v)*height/(ymax-ymin);
 g.font='11px Menlo,monospace';g.fillStyle='#d4e3ff';g.strokeStyle='#30487a';g.textAlign='right';
 g.fillText(yunit,left-7,13);
 for(let i=0;i<=4;i++){
  const v=ymin+(ymax-ymin)*i/4;
  g.fillText(fmt(yunit==='Hz'?Math.round(v):v),left-7,y(v)+4);
  g.beginPath();g.moveTo(left,y(v));g.lineTo(left+width,y(v));g.stroke();
 }
 const ticks=w<360?2:w<480?3:5;g.textAlign='center';
 for(let i=0;i<=ticks;i++){
  const v=xmin+(xmax-xmin)*i/ticks;
  g.fillText(fmt(v)+xunit,x(v),h-10);
 }
 return {c,g,x,y,left,top,width,height,dot};
}
const fold=(freq,rate)=>Math.abs((freq+rate/2)%rate-rate/2);
function plots(){
 const {rate,size,padding,source,frequency,spacing}=shown;
 const offset=result.start*1000/rate,span=1000*(result.signal.length-1)/rate;
 el('waveSpan').textContent=result.start?'256 muestras del primer pulso':'Primeras 256 muestras';
 const max=Math.max(1,...result.signal.map(Math.abs));
 const a=axes('wave',offset+span,-max,max,'ms','Amp.',offset);
 function line(axis,values,toX,toY,color){
  const {g,x,y,left,top,width,height}=axis;
  g.save();g.beginPath();g.rect(left,top,width,height);g.clip();
  g.beginPath();values.forEach((v,i)=>g.lineTo(x(toX(i)),y(toY(v))));
  g.lineWidth=1.7;g.strokeStyle=color;g.stroke();g.restore();
 }
 line(a,result.signal,i=>offset+i*1000/rate,v=>v,mint);
 const freqs=source==='tones'?[frequency,frequency+spacing]:[frequency];
 const aliases=freqs.map(f=>fold(f,rate));
 const detail=el('zoom').value==='focus'&&source!=='clip';
 const bin=rate/(size*padding),margin=Math.max(140,5*rate/size);
 const lo=detail?Math.max(0,Math.floor(Math.min(...aliases)-margin)):0;
 const hi=detail?Math.min(rate/2,Math.ceil(Math.max(...aliases)+margin)):rate/2;
 const b=axes('spectrum',hi,-100,0,'','dB',lo);
 line(b,result.spectrum,i=>i*bin,v=>Math.max(-100,v),blue);
 if(source!=='clip')for(const f of aliases){
  const k=Math.round(f/bin);b.dot(b.x(k*bin),b.y(Math.max(-100,result.spectrum[k])),coral,3);
 }
 el('alias').textContent=(['tone','tones'].includes(source)?'Ventana central':'Máximo entre ventanas')+' · Eje horizontal en Hz. Nyquist: '+fmt(rate/2)+' Hz. '+(source==='clip'?
  'El WAV se remuestrea con filtro antialias.':freqs.map((f,i)=>fmt(f)+' Hz → '+fmt(aliases[i])+' Hz'+(f>rate/2?' (alias)':'')).join(' · '))+
  ' La separación de filas no equivale a la capacidad de distinguir dos tonos.';
}

function makeHeat(){
 const canvas=document.createElement('canvas');
 const {width,height,image}=result;
 canvas.width=width;canvas.height=height;
 const ctx=canvas.getContext('2d'),img=ctx.createImageData(width,height),raw=atob(image);
 for(let i=0;i<raw.length;i++){
  const v=raw.charCodeAt(i)/255,j=4*((height-1-Math.floor(i/width))*width+i%width);
  img.data.set([10+240*v*v,24+205*v,53+200*Math.sin(v*1.8),255],j);
 }
 ctx.putImageData(img,0,0);return canvas;
}
function drawMap(id){
 const zone=id==='zone',p=shown,{peaks,pairs,frames,bins}=result;
 const dt=p.hop/p.rate,hz=p.rate/(p.size*p.padding);
 const topBin=el('mapRange').value==='full'||!peaks.length?bins-1:
  Math.min(bins-1,Math.ceil(Math.max(...peaks.concat(result.lost).map(point=>point[1]))*1.15)+5);
 const a=axes(id,(frames-1)*dt,0,topBin*hz,'s','Hz');
 const {c,g,x,y,left,top,width,height,dot}=a;
 const X=t=>x(t*dt),Y=f=>y(f*hz);
 if(!zone&&(layer==='heat'||layer==='both')){
  g.globalAlpha=layer==='both'?.78:1;
  const rows=heat.height*(topBin+1)/bins;
  g.drawImage(heat,0,heat.height-rows,heat.width,rows,left,top,width,height);g.globalAlpha=1;
 }
 const point=(i,color,r)=>dot(X(peaks[i][0]),Y(peaks[i][1]),color,r);
 if(zone||layer!=='heat'){
  peaks.forEach((_,i)=>point(i,zone?'#80adffa8':layer==='stars'?blue:mint,1.9));
 }
 if(peaks.length&&zone){
  const [t,f]=peaks[anchor],x0=X(t+p.minimum),x1=X(Math.min(frames-1,t+p.maximum));
  const y0=Y(Math.min(topBin,f+p.band)),y1=Y(Math.max(0,f-p.band));
  if(x0<=x1){
   g.fillStyle='#558cff45';g.strokeStyle=blue;g.setLineDash([5,3]);
   g.fillRect(x0,y0,Math.max(1,x1-x0),Math.max(1,y1-y0));
   g.strokeRect(x0,y0,Math.max(1,x1-x0),Math.max(1,y1-y0));g.setLineDash([]);
  }
  pairs[anchor].forEach(([i],n)=>{
   const [u,v]=peaks[i];
   g.beginPath();g.moveTo(X(t),Y(f));g.lineTo(X(u),Y(v));
   g.strokeStyle=n===target?'#fff':'#ffd862ab';g.lineWidth=n===target?2.8:1;g.stroke();
   point(i,gold,n===target?5:3);
  });
  point(anchor,coral,5);
 }
 if(!zone&&layer==='noise'){
  for(const [t,f] of result.lost)dot(X(t),Y(f),coral,2.2);
  for(const i of result.added)point(i,gold,2.2);
 }else if(!zone&&peaks.length&&layer!=='heat')point(anchor,coral,4);
 c.onclick=e=>{
  if(!peaks.length)return;
  let near=Infinity;
  peaks.forEach(([t,f],i)=>{
   const dist=Math.hypot(X(t)-e.offsetX,Y(f)-e.offsetY);
   if(dist<near){near=dist;anchor=i}
  });
  inspect();
 };
}
function inspect(){
 const {peaks,pairs}=result;
 el('previous').disabled=el('next').disabled=!peaks.length;
 el('anchor').textContent=peaks.length?'Ancla '+(anchor+1)+' / '+peaks.length:'Sin picos';
 const select=el('pair');select.replaceChildren();target=0;
 (pairs[anchor]||[]).forEach((_,i)=>select.add(new Option(i+1,i)));
 select.disabled=!select.length;
 drawMap('stars');drawPair();
}
function drawPair(){
 drawMap('zone');
 const {peaks,pairs}=result,p=shown;
 const coords=el('coords'),bits=el('bits'),out=el('token');
 bits.replaceChildren();out.textContent='';
 const pair=pairs[anchor]?.[target];
 if(!pair){
  coords.textContent=peaks.length?'Este punto no tiene destinos. Elige otro o amplía la zona.':'No hay picos. Baja el umbral o cambia la señal.';
  return;
 }
 const [t,f]=peaks[anchor],[u,v]=peaks[pair[0]];
 const fields=[Math.floor(f/p.freq_step),Math.floor(v/p.freq_step),Math.floor((u-t)/p.time_step)];
 coords.textContent='Filas '+f+' → '+v+' · Δt = '+(u-t)+(u-t===1?' salto':' saltos')+' ('+fmt((u-t)*p.hop*1000/p.rate)+' ms). División entera por grupo:';
 fields.forEach((value,i)=>{
  const div=document.createElement('div'),code=document.createElement('code');
  code.textContent=value.toString(2).padStart(12,'0');
  div.append(['f₁','f₂','Δt'][i]+' = '+value,code);bits.append(div);
 });
 out.textContent='Clave de 36 bits → '+pair[1];
}
function metrics(id,rows){
 el(id).replaceChildren(...rows.map(([label,value])=>{
  const div=document.createElement('div'),strong=document.createElement('b');
  strong.textContent=value;div.append(strong,label);return div;
 }));
}
function render(){
 const p=shown,{reference:r,summary:s,stats,peaks}=result;
 el('live').textContent=fmt(p.rate)+' Hz · '+fmt(p.size*p.padding)+' FFT · '+fmt(peaks.length)+' picos';
 metrics('resolution',[['Ventana',fmt(1000*p.size/p.rate)+' ms'],['Entre columnas',fmt(p.hop*1000/p.rate)+' ms'],['Entre filas',fmt(p.rate/(p.size*p.padding))+' Hz']]);
 metrics('density',[['Máximos 3 × 3',fmt(stats.maxima)],['Sobre el umbral',fmt(stats.above)],['Seleccionados / s',fmt(peaks.length)]]);
 el('bands').textContent='Picos por cuarto del espectro, de graves a agudos: '+stats.bands.join(' · ')+'. '+(stats.clean?
  'Persisten '+fmt(stats.survived)+' de '+fmt(stats.clean)+' picos limpios en la misma celda ('+fmt(100*stats.survived/stats.clean)+' %).':'Sin picos en la señal limpia.');
 el('limit').textContent=stats.limited||stats.cleanLimited?'Vista limitada a los 1.500 picos más intensos por señal. Las métricas usan esa selección.':'';
 metrics('collisions',[['Claves repetidas',fmt(s.repeated)],['Por agrupación',fmt(s.merged)],['Solo claves',fmt(s.packedBytes)+' B']]);
 const rows=[['Original',r.peaks,r.pairs,r.distinct],['Experimento',peaks.length,s.total,s.distinct]];
 el('baseline').replaceChildren(...rows.map(row=>{
  const tr=document.createElement('tr');
  for(const value of row){const td=document.createElement('td');td.textContent=typeof value==='number'?fmt(value):value;tr.append(td)}
  return tr;
 }));
 heat=makeHeat();ribbon();plots();inspect();
}
function setLayer(value){
 layer=value;
 el('survival').hidden=value!=='noise';
 for(const b of el('layers').children)b.setAttribute('aria-pressed',b.dataset.layer===value);
 if(result)drawMap('stars');
}
function init(data){
 defaults=data;cfg={...data};buildControls();
 el('source').oninput=e=>change('source',e.target.value);
 for(const b of el('presets').children)b.onclick=()=>{
  const [params,note]=presets[b.dataset.case];
  cfg={...defaults,...params};el('zoom').value='focus';el('guide').textContent=note;
  setLayer('both');sync();
 };
 el('reset').onclick=()=>{cfg={...defaults};el('guide').textContent='';el('zoom').value='focus';el('mapRange').value='auto';setLayer('both');sync()};
 el('mapRange').onchange=()=>{if(result){drawMap('stars');drawPair()}};
 el('zoom').onchange=()=>{if(result)plots()};
 for(const b of el('layers').children)b.onclick=()=>setLayer(b.dataset.layer);
 el('pair').onchange=e=>{target=Number(e.target.value);drawPair()};
 function move(delta){if(result?.peaks.length){anchor=(anchor+delta+result.peaks.length)%result.peaks.length;inspect()}}
 el('previous').onclick=()=>move(-1);el('next').onclick=()=>move(1);
 el('menu').onclick=()=>el('menu').setAttribute('aria-expanded',el('menu').getAttribute('aria-expanded')!=='true');
 el('links').onclick=()=>el('menu').setAttribute('aria-expanded','false');
 document.addEventListener('keydown',e=>{if(e.key==='Escape')el('menu').setAttribute('aria-expanded','false')});
 let resize;
 window.addEventListener('resize',()=>{
  clearTimeout(resize);resize=setTimeout(()=>{if(result){ribbon();plots();drawMap('stars');drawPair()}},80);
 });
 setLayer('both');sync();
}
fetch('/api/defaults').then(r=>{if(!r.ok)throw Error(r.status);return r.json()}).then(init)
 .catch(()=>statusText('No se pudo iniciar el laboratorio. Recarga la página.',true));
