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
 ['effects','reverb','Reflexiones',0,100,1,' %'],
 ['effects','cutoff','Paso bajo',0,3900,100,' Hz'],
 ['effects','clipping','Recorte del pico',0,95,1,' %'],
 ['effects','noiseStress','Ruido (σ)',0,200,1,''],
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
 else if(id==='noiseCopy'||id==='noiseStress')cfg.noise=Number(value);
 else cfg[id]=typeof cfg[id]==='number'?Number(value):value;
 if(id==='source')el('guide').textContent='';
 if(id==='minimum')cfg.maximum=Math.max(cfg.minimum,cfg.maximum);
 if(id==='maximum')cfg.minimum=Math.min(cfg.minimum,cfg.maximum);
 sync();
}
function sync(){
 pause();
 cfg.hop=Math.min(cfg.size,Math.max(cfg.size/8,cfg.hop));
 cfg.padding=Math.min(cfg.padding,4096/cfg.size);
 cfg.band=Math.min(cfg.band,cfg.size*cfg.padding/2);
 el('source').value=cfg.source;
 const overlap=(1-cfg.hop/cfg.size)*100,values={...cfg,overlap,noiseCopy:cfg.noise,noiseStress:cfg.noise};
 const visible={frequency:cfg.source!=='clip',phase:cfg.source!=='clip',amplitude:cfg.source!=='clip',
  spacing:cfg.source==='tones',margin:['adaptive','prominence'].includes(cfg.method),
  quota:cfg.method==='regions',radius:cfg.method==='suppress'};
 el('hop').min=cfg.size/8;el('hop').max=cfg.size;el('band').max=cfg.size*cfg.padding/2;
 for(const opt of el('padding').options)opt.disabled=opt.value*cfg.size>4096;
 for(const [,id,,,max,,unit] of controls){
  const input=el(id);input.parentElement.hidden=visible[id]===false;input.value=values[id];
  if(max!==undefined){
   let text=fmt(values[id])+unit;
   if(id.startsWith('noise'))text=(cfg.noise/1000).toFixed(3);
   if(id==='cutoff'&&!cfg.cutoff)text='Apagado';
   if(id==='band')text=cfg.band+' · '+fmt(cfg.band*cfg.rate/(cfg.size*cfg.padding))+' Hz';
   if(id==='minimum'||id==='maximum')text=cfg[id]+' · '+fmt(cfg[id]*cfg.hop*1000/cfg.rate)+' ms';
   el(id+'Value').textContent=text;
  }
 }
 el('methodHelp').textContent=notes[cfg.method];
 revision++;clearTimeout(timer);timer=setTimeout(update,125);
 el('seeVotes').hidden=true;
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
  el('seeVotes').hidden=false;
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
  g.fillText(fmt(['Hz','Votos'].includes(yunit)?Math.round(v):v),left-7,y(v)+4);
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
// Each query pair references a single posting list, including repeated occurrences.
let stream=[],lists={},position=0,page=0,processed=0,limit=0,tallies=[],clock=null;
const pageSize=5, voteBudget=200000;
const seconds=t=>t*shown.hop/shown.rate;
const stamp=t=>seconds(t).toFixed(3)+' s';
const trackName=id=>(id+1)+' · '+result.index.catalog[id].name;
function tableRow(values){
 const tr=document.createElement('tr');
 for(const value of values){
  const cell=document.createElement('td');cell.textContent=value;tr.append(cell);
 }
 return tr;
}
function resetIndex(){
 pause();
 stream=[];
 const {index,pairs,peaks}=result,exclude=el('exclude').checked;
 lists={};
 for(const [key,hits] of Object.entries(index.postings)){
  lists[key]=exclude?hits.filter(([id])=>id!==0):hits;
 }
 for(const [i,group] of pairs.entries()){
  for(const [j,[,key]] of group.entries()){
   stream.push({i,j,key,time:peaks[i][0],hits:lists[key]||[]});
  }
 }
 let work=0;limit=0;
 for(const item of stream){
  work+=item.hits.length;
  if(work>voteBudget)break;
  limit++;
 }
 const size=index.catalog.reduce((sum,c)=>sum+c.count,0);
 el('indexInfo').textContent='Índice completo: '+fmt(index.keys)+' claves distintas · '+fmt(size)+
  ' apariciones · '+fmt(5*index.keys+4*size)+' bytes mínimos en un esquema de 5 bytes por clave y 4 por aparición, sin punteros ni objetos. '+
  (index.catalog.some(c=>c.limited)?'Alguna referencia se limitó a 1.500 picos.':'');
 el('budget').textContent=limit<stream.length?'Recorrido parcial: hasta '+fmt(limit)+' de '+fmt(stream.length)+
  ' huellas para no superar '+fmt(voteBudget)+' votos. Reduce la agrupación o el número de destinos.':'';
 el('lookup').max=Math.max(1,stream.length);el('lookup').disabled=!stream.length;
 el('matchKey').disabled=!stream.some(item=>item.hits.length);
 el('track').replaceChildren(new Option('Seguir al líder','leader'));
 index.catalog.forEach((_,id)=>{
  if(!exclude||id!==0)el('track').add(new Option(trackName(id),id));
 });
 el('progress').max=limit;el('progress').disabled=!limit;
 processed=0;tallies=[];
 seek(0);
}
function fromPair(){
 position=stream.findIndex(item=>item.i===anchor&&item.j===target);
 page=0;drawLookup();
}
function pickKey(n){
 const item=stream[n];
 if(!item)return;
 anchor=item.i;inspect();
 target=item.j;el('pair').value=target;drawPair();
}
function drawLookup(){
 const item=stream[position],hits=item?.hits||[],n=hits.length;
 el('lookup').value=Math.max(1,position+1);
 el('lookupTitle').textContent=item?'Huella '+fmt(position+1)+' / '+fmt(stream.length)+' · índice['+
  item.key+'] · ancla en '+item.time+' saltos ('+stamp(item.time)+')':'Elige un ancla con destinos en la fase 03.';
 const counts=new Map();
 for(const [id] of hits)counts.set(id,(counts.get(id)||0)+1);
 const tracks=result.index.catalog.length-Number(el('exclude').checked);
 metrics('indexMetrics',[['Apariciones',fmt(n)],['Pistas con esta clave',counts.size+' / '+tracks],
  ['Cobertura de la clave',tracks?fmt(100*counts.size/tracks)+' %':'Sin pistas']]);
 const body=el('postings');body.replaceChildren();
 for(const [id,time] of hits.slice(page*pageSize,(page+1)*pageSize)){
  body.append(tableRow([trackName(id)+' ('+fmt(counts.get(id))+')',stamp(time),
   time+' − '+item.time+' = '+(time-item.time),stamp(time-item.time)]));
 }
 if(!n){
  const row=tableRow([item?'Sin apariciones en las pistas incluidas.':'Sin clave seleccionada.']);
  row.cells[0].colSpan=4;body.append(row);
 }
 el('pageCount').textContent=n?'Página '+(page+1)+' de '+Math.ceil(n/pageSize):'Sin resultados';
 el('earlier').disabled=page===0;el('later').disabled=(page+1)*pageSize>=n;
 el('traceTo').disabled=!item||position>=limit;
}
function pause(){
 clearInterval(clock);clock=null;el('play').textContent='Reproducir';
}
function seek(n){
 n=Math.max(0,Math.min(limit,n));
 if(!tallies.length||n<processed){
  processed=0;
  tallies=result.index.catalog.map((_,id)=>({id,hist:new Map(),points:new Map(),total:0,score:0,offset:null}));
 }
 while(processed<n){
  const {hits,time}=stream[processed++];
  for(const [id,t] of hits){
   const row=tallies[id],delta=t-time,count=(row.hist.get(delta)||0)+1;
   row.total++;row.hist.set(delta,count);
   if(count>row.score){row.score=count;row.offset=delta}
   // Only the drawing coalesces overlapping coordinates, not the vote count.
   if(!row.points.has(time))row.points.set(time,new Set());
   row.points.get(time).add(t);
  }
 }
 if(processed===limit)pause();
 drawReplay();
}
function drawReplay(){
 const included=tallies.filter(row=>!el('exclude').checked||row.id!==0);
 included.sort((a,b)=>b.score-a.score||a.id-b.id);
 const leader=included[0],current=stream[processed-1];
 const row=el('track').value==='leader'?leader:tallies[Number(el('track').value)];
 el('progress').value=processed;
 el('progressText').textContent=fmt(processed)+' / '+fmt(limit)+' huellas'+(current?
  ' · '+current.key+' · ancla '+stamp(current.time)+' · +'+fmt(current.hits.length)+' votos':'');
 el('stepBack').disabled=el('restart').disabled=el('inspectKey').disabled=!processed;
 el('stepNext').disabled=el('finish').disabled=processed===limit;
 el('play').disabled=!limit;
 const rank=el('ranking');rank.replaceChildren();
 for(const c of included){
  const tr=tableRow([trackName(c.id),fmt(c.total),fmt(c.score),c.offset===null?'—':stamp(c.offset)]);
  tr.classList.toggle('active',c===row);rank.append(tr);
 }
 const best=leader?.score||0,tie=best>0&&best===included[1]?.score;
 const state=processed<limit?'Provisional':limit<stream.length?'Parcial':'Final';
 let verdict=!limit?'Sin huellas para procesar.':!processed?'Pulsa Reproducir o avanza una huella.':
  !best?'Sin coincidencias.':tie?'Empate en el máximo.':best<5?'No alcanza el umbral de 5 votos.':
  'Lidera '+trackName(leader.id)+' con '+fmt(best)+' votos alineados.';
 if(processed&&best>=5&&el('exclude').checked)verdict+=' El origen está excluido. Aceptar otra pista por superar 5 votos sería un posible falso positivo.';
 el('verdict').textContent=state+' · '+verdict;
 const duration=Math.max(1,...result.index.catalog.map(c=>c.seconds))+seconds(1);
 const queryLength=seconds(result.frames-1);
 const scatter=axes('diagonal',queryLength,0,duration,'s','s');
 const chart=axes('votes',duration,0,Math.max(4,row?.score||0),'s','Votos',-queryLength);
 if(!row){el('selectedTrack').textContent='No quedan pistas incluidas.';return}
 const ties=Array.from(row.hist.values()).filter(v=>v===row.score).length;
 el('selectedTrack').textContent=trackName(row.id)+(row.offset===null?' · sin votos':
  ' · '+row.offset+' saltos ('+stamp(row.offset)+')'+(ties>1?' · '+ties+' máximos empatados':''))+
  (row.id===0?' · inicio real en la referencia: '+result.index.originSeconds.toFixed(3)+' s':'');
 for(const [q,times] of row.points){
  for(const t of times){
   const aligned=t-q===row.offset;
   scatter.dot(scatter.x(seconds(q)),scatter.y(seconds(t)),aligned?coral:'#91baff94',aligned?2.6:1.6);
  }
 }
 function bar(delta,count,color,width){
  chart.g.fillStyle=color;
  chart.g.fillRect(chart.x(seconds(delta))-width/2,chart.y(count),width,Math.max(1,chart.y(0)-chart.y(count)));
 }
 for(const [delta,count] of row.hist)bar(delta,count,blue,1.5);
 if(row.score)bar(row.offset,row.score,coral,4);
}
function replay(){
 pause();
 if(processed===limit)seek(0);
 let last=performance.now(),carry=0;
 el('play').textContent='Pausar';
 clock=setInterval(()=>{
  const now=performance.now();carry+=Math.min(250,now-last)*Number(el('speed').value)/1000;
  last=now;
  if(carry>=1){seek(processed+Math.floor(carry));carry%=1}
 },40);
}
function initReplay(){
 el('lookup').oninput=e=>pickKey(Number(e.target.value)-1);
 el('matchKey').onclick=()=>{
  for(let i=1;i<=stream.length;i++){
   const n=(position+i)%stream.length;
   if(stream[n].hits.length){pickKey(n);break}
  }
 };
 el('earlier').onclick=()=>{page--;drawLookup()};
 el('later').onclick=()=>{page++;drawLookup()};
 el('exclude').onchange=()=>{if(result){resetIndex();fromPair()}};
 el('traceTo').onclick=()=>{pause();seek(position+1);el('recognition').scrollIntoView()};
 el('inspectKey').onclick=()=>{pause();pickKey(processed-1);el('index').scrollIntoView()};
 el('play').onclick=()=>clock===null?replay():pause();
 el('progress').oninput=e=>{pause();seek(Number(e.target.value))};
 el('restart').onclick=()=>{pause();seek(0)};
 el('stepBack').onclick=()=>{pause();seek(processed-1)};
 el('stepNext').onclick=()=>{pause();seek(processed+1)};
 el('finish').onclick=()=>{pause();seek(limit)};
 el('track').onchange=drawReplay;
 document.addEventListener('visibilitychange',()=>{if(document.hidden)pause()});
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
 fromPair();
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
function drawStress(){
 const {stress:s,stats}=result;
 const a=axes('envelope',1,0,Math.max(.01,...s.before,...s.after)*1.1,'s','RMS');
 for(const [points,color,width] of [[s.before,blue,5],[s.after,coral,2]]){
  a.g.beginPath();
  points.forEach((v,i)=>a.g.lineTo(a.x((i+.5)/points.length),a.y(v)));
  a.g.strokeStyle=color;a.g.lineWidth=width;a.g.stroke();
 }
 const saved=(n,total)=>total?fmt(100*n/total)+' %':'Sin base';
 metrics('retention',[['Picos conservados',saved(stats.survived,stats.clean)],
  ['Huellas conservadas',saved(s.retained,s.original)],['Huellas nuevas',fmt(result.summary.total-s.retained)]]);
 el('retentionNote').textContent=fmt(s.retained)+' de '+fmt(s.original)+
  ' huellas limpias conservan clave y tiempo de ancla. Cada repetición cuenta una vez.'+
  (stats.limited||stats.cleanLimited?' Selección limitada a 1.500 picos.':'');
}
function initStress(){
 for(const [id,reverb,cutoff,clipping,noise] of [['dry',0,0,0,0],['room',85,0,0,12],['phone',0,2400,75,30]]){
  el(id).onclick=()=>{Object.assign(cfg,{reverb,cutoff,clipping,noise});sync()};
 }
 el('seeChanges').onclick=()=>setLayer('noise');
 el('seeVotes').onclick=()=>{pause();seek(limit)};
}

let report;
function drawDecision(){
 const {curve}=report,p=curve[Number(el('decision').value)];
 const tpr=r=>100*r.tp/(r.tp+r.fn),fpr=r=>100*r.fp/(r.fp+r.tn);
 const a=axes('roc',100,0,100,'%','VP %'),g=a.g;
 g.strokeStyle='#7789ae';g.setLineDash([4,5]);g.beginPath();
 g.moveTo(a.x(0),a.y(0));g.lineTo(a.x(100),a.y(100));g.stroke();g.setLineDash([]);
 g.strokeStyle=mint;g.lineWidth=2;g.beginPath();
 for(const row of curve)g.lineTo(a.x(fpr(row)),a.y(tpr(row)));
 g.stroke();
 for(const row of curve)a.dot(a.x(fpr(row)),a.y(tpr(row)),mint,3);
 a.dot(a.x(fpr(p)),a.y(tpr(p)),coral,6);
 el('cut').textContent='≥ '+fmt(p.threshold)+' votos';
 el('decision').setAttribute('aria-valuetext',el('cut').textContent);
 el('confusion').replaceChildren(tableRow(['Conocida',p.tp,p.fn]),tableRow(['Desconocida',p.fp,p.tn]));
 metrics('rates',[['Sensibilidad',fmt(tpr(p))+' %'],['Falsos positivos',fmt(fpr(p))+' %'],
  ['Precisión',p.tp+p.fp?fmt(100*p.tp/(p.tp+p.fp))+' %':'Sin datos']]);
 el('identities').textContent='Detectar presencia no verifica la identidad. De '+p.tp+
  ' conocidas aceptadas, '+p.correct+' tienen la ID correcta y '+(p.tp-p.correct)+' no.';
}
function showReport(data){
 report=data;
 const {curve,recommended,test,levels}=data;
 el('report').hidden=false;
 el('calStatus').textContent=(data.localWav?'24 WAV locales':'24 señales sintéticas')+' · 48 consultas de ajuste y 48 de prueba';
 const slider=el('decision');
 slider.max=curve.length-1;slider.oninput=drawDecision;
 function select(value){
  slider.value=curve.findIndex(row=>row.threshold===value);drawDecision();
 }
 el('usual').onclick=()=>select(5);
 el('optimal').textContent='Sugerido: '+recommended;
 el('optimal').onclick=()=>select(recommended);
 el('heldOut').textContent='Umbral fijo: '+recommended+' votos. Minimiza falsos positivos y negativos en ajuste. '+
  'En prueba se aceptaron '+test.tp+' de 24 conocidas y '+test.fp+' de 24 desconocidas. Mover el control no cambia esta prueba.';
 function row(name,r){
  return tableRow([name,r.correct+' / '+(r.tp+r.fn),r.fp+' / '+(r.fp+r.tn),r.fn+' / '+(r.tp+r.fn)]);
 }
 el('conditions').replaceChildren(...levels.map(r=>row(r.snr===null?'Limpia':r.snr+' dB',r)),row('Total',test));
 select(recommended);
}
async function runCalibration(){
 const button=el('calibrate');
 button.disabled=true;el('calStatus').textContent='Analizando dos grupos de pistas…';
 try{
  const response=await fetch('/api/calibration',{method:'POST',headers:{'Content-Type':'application/json','X-Lab':'1'},body:'{}'});
  if(!response.ok)throw Error(response.status);
  showReport(await response.json());button.hidden=true;
 }catch(e){
  button.disabled=false;
  el('calStatus').textContent=e.message==='422'?'Límite de cálculo excedido. Prueba otras pistas.':'No se pudo calibrar. Inténtalo de nuevo.';
 }
}
let liveInfo,liveFrame,capture,catalogReport;
function plotCandidates(rows,threshold){
 const {g,w,h}=surface('catalogBars');
 const width=w-48,step=(h-32)/5;
 const x=v=>24+width*Math.log1p(v)/Math.log1p(Math.max(threshold,rows[0]?.score||0));
 g.font='12px Menlo,monospace';
 rows.slice(0,5).forEach((r,i)=>{
  const y=22+i*step;
  g.fillStyle='#e4edff';g.textAlign='left';g.fillText(r.name,24,y,w-130);
  g.textAlign='right';g.fillText(fmt(r.score),w-24,y);
  g.fillStyle=i?blue:mint;g.fillRect(24,y+7,x(r.score)-24,8);
 });
 g.strokeStyle=coral;g.setLineDash([4,4]);g.beginPath();
 g.moveTo(x(threshold),10);g.lineTo(x(threshold),h-10);g.stroke();
}
function plotProfile(id,row){
 el(id+'Name').textContent=(id==='first'?'1 · ':'2 · ')+(row?.name||'Sin candidato');
 el(id+'Stats').textContent=row?fmt(row.score)+' de '+fmt(row.votes)+' votos · '+fmt(100*row.score/row.votes)+' % alineados':'Sin votos';
 const {profileStart,profileStep}=catalogReport,step=liveInfo.hop/liveInfo.rate;
 const chart=axes(id+'Peak',60,0,Math.max(4,row?.score||0),'s','Votos',-5);
 if(!row)return;
 const peak=Math.floor((row.offset-profileStart)/profileStep);
 row.profile.forEach((n,i)=>{
  if(!n)return;
  const start=step*(profileStart+i*profileStep);
  chart.g.fillStyle=i===peak?coral:blue;
  chart.g.fillRect(chart.x(start),chart.y(n),Math.max(1,chart.width*step*profileStep/65),Math.max(1,chart.y(0)-chart.y(n)));
 });
}
function judge(){
 if(!catalogReport)return;
 const {candidates,expected}=catalogReport,removed=el('catalogExclude').checked&&expected!==null;
 const [best,next]=removed?candidates.filter(r=>r.id!==expected):candidates;
 el('judgePanel').hidden=false;
 el('judgeStatus').textContent=removed?'Origen retirado: una aceptación sería un falso positivo por ID.':
  expected===null?'Sin etiqueta de origen verificada.':'El origen esperado es '+liveInfo.tracks[0].name+'.';
 plotProfile('first',best);plotProfile('second',next);
 const score=best?.score||0,diff=score-(next?.score||0),votes=best?.votes||0;
 const margin=el('lead').valueAsNumber,focus=el('focusVotes').valueAsNumber;
 el('leadValue').textContent=fmt(margin)+' %';el('focusValue').textContent=fmt(focus)+' %';
 metrics('judgeMetrics',[['Máximo',fmt(score)],['Ventaja',score?fmt(100*diff/score)+' %':'Sin datos'],
  ['Concentración',votes?fmt(100*score/votes)+' %':'Sin datos']]);
 const reasons=[];
 if(score<5)reasons.push('menos de 5 votos');
 if(score&&100*diff<margin*score)reasons.push('ventaja insuficiente');
 if(votes&&100*score<focus*votes)reasons.push('votos dispersos');
 const accepted=diff?'Aceptar '+best?.name:'Aceptar en empate';
 el('decisions').replaceChildren(tableRow(['Original',score>=5?accepted:'Rechazar']),
  tableRow(['Experimental',reasons.length?'Rechazar':accepted]));
 el('reason').textContent=reasons.length?'Motivo del rechazo: '+reasons.join(', ')+'.':'Se cumplen los tres mínimos.';
}
function initJudge(){
 const {confidence:r,pair}=liveInfo;
 el('lead').oninput=el('focusVotes').oninput=judge;
 el('resetJudge').onclick=()=>{
  el('lead').value=r?.margin??25;el('focusVotes').value=r?.concentration??1;judge();
 };
 el('resetJudge').onclick();
 if(r){
  el('study').hidden=false;
  el('studyInfo').textContent='Cada grupo incluye '+r.size+' pistas conocidas y '+r.size+
   ' ausentes por ID. La regla ajustada exige 5 votos, '+fmt(r.margin)+' % de ventaja y '+
   fmt(r.concentration)+' % de concentración. Semilla: '+r.seed+'.';
  for(const [label,stats] of [['Ajuste',r.training],['Prueba',r.test]]){
   stats.forEach((s,i)=>el('studyRows').append(tableRow([label+' · '+(i?'Experimental':'Original'),
    s.correct,s.wrong,s.missed,s.falseAccept+' / '+r.size])));
  }
 }
 if(pair){
  el('overlapCase').hidden=false;
  el('overlapInfo').textContent='Caso independiente: '+pair.source+' frente a '+pair.other+'. '+
   (pair.identical?'Las 220,500 muestras del fragmento alineado son idénticas.':
    'Las muestras alineadas no son idénticas, incluso si la similitud redondeada se acerca a 1.');
  metrics('overlapMetrics',[[pair.source,pair.start.toFixed(4)+' s'],[pair.other,pair.match.toFixed(4)+' s'],
   ['Similitud coseno',pair.cosine.toFixed(6)]]);
 }
}
const fieldCases={
 clean:['Limpia','Los cinco segundos de referencia sin cambios.'],
 ambient:['Ambiente','Ruido aleatorio filtrado a 900 Hz. Relación señal/ruido: 10 dB.'],
 speech:['Voces','Se mezcla un fragmento de voz local a 5 dB de relación señal/ruido.'],
 mp3:['MP3','Codificación MP3 mono a 64 kb/s y decodificación con compensación del retardo.'],
 distance:['Distancia','Simulación: amplitud dividida por cuatro, reflejos, filtro a 3.500 Hz y ruido a 10 dB. No mide metros.'],
 speed:['Velocidad','Reproducción un 2 % más rápida, con cambio de tono. Se completa el final con silencio.']
};
const fieldDefinitions={
 correct:'Conocidas aceptadas con la ID correcta. Más alto es mejor.',
 falseAccept:'Pistas ausentes por ID que el sistema aceptó. Más bajo es mejor.',
 missed:'Pistas conocidas que no se aceptaron. Más bajo es mejor.',
 wrong:'Conocidas aceptadas con otra ID. Más bajo es mejor.'
};
let fieldMetric='correct';
function wilson(count,n){
 const z=1.96,p=count/n,denom=1+z*z/n;
 const mid=(p+z*z/(2*n))/denom,half=z*Math.sqrt(p*(1-p)/n+z*z/(4*n*n))/denom;
 return fmt(100*Math.max(0,mid-half))+' a '+fmt(100*Math.min(1,mid+half))+' %';
}
function drawField(){
 const study=liveInfo?.robustness;
 if(!study)return;
 const {size,outcomes}=study,selected=el('fieldCase').value;
 const {g,w,h}=surface('fieldChart'),left=w<420?82:104,right=w-46;
 const yStep=(h-38)/6;
 g.font='12px Menlo,monospace';g.textAlign='center';
 for(const tick of [0,25,50,75,100]){
  const x=left+(right-left)*tick/100;
  g.fillStyle='#d4e3ff';g.fillText(tick+'%',x,21);
  g.strokeStyle='#30487a';g.beginPath();g.moveTo(x,30);g.lineTo(x,h-10);g.stroke();
 }
 const rows=Object.entries(fieldCases).map(([key,[label]],i)=>{
  const y=30+(i+.5)*yStep,active=key===selected;
  if(active){g.fillStyle='#ffffff12';g.fillRect(0,y-yStep/2,w,yStep)}
  g.fillStyle=active?gold:'#e4edff';g.textAlign='left';g.fillText(label,10,y+4,left-16);
  const values=outcomes[key].map(r=>r[fieldMetric]);
  values.forEach((n,j)=>{
   const width=(right-left)*n/size,top=y+(j?3:-13);
   g.fillStyle=j?mint:blue;g.fillRect(left,top,width,10);
   g.fillText(String(n),left+width+6,top+10);
  });
  const row=tableRow([label,...values.map(v=>v+' / '+size)]);
  row.classList.toggle('active',active);return row;
 });
 el('fieldCounts').replaceChildren(...rows);
 el('fieldDefinition').textContent=fieldDefinitions[fieldMetric]+' Los números junto a las barras son recuentos de '+size+'.';
 el('fieldEffect').textContent=fieldCases[selected][1];
 const counts=outcomes[selected].map(r=>r[fieldMetric]);
 el('fieldEstimate').replaceChildren(...counts.map((n,i)=>tableRow([
  i?'Experimental':'Original',fmt(100*n/size)+' %',wilson(n,size)])));
 const delta=100*(counts[1]-counts[0])/size;
 el('fieldDelta').textContent='Experimental menos original: '+(delta>0?'+':'')+fmt(delta)+' puntos porcentuales.';
}
function initField(){
 if(liveInfo.demos?.length>1){
  el('demoMode').hidden=false;
  el('fieldTry').hidden=!Object.keys(fieldCases).every(k=>liveInfo.demos.includes(k));
  for(const key of liveInfo.demos)el('demoCase').add(new Option(fieldCases[key][0],key));
 }
 const r=liveInfo.robustness;
 if(!r)return;
 el('fieldReport').hidden=false;
 el('fieldIntro').textContent='Compara las dos reglas sobre '+r.size+' pistas conocidas y '+r.size+
  ' ausentes del catálogo de '+fmt(liveInfo.catalogSize)+'. Cada fragmento de cinco segundos se probó en seis condiciones.';
 el('fieldMethod').textContent=fmt(12*r.size)+' consultas · semilla '+r.seed+
  '. Umbral fijo de 5 votos. La regla experimental exige además '+fmt(r.margin)+' % de ventaja y '+
  fmt(r.concentration)+' % de concentración. No se reajustó con esta muestra.';
 for(const [key,[name]] of Object.entries(fieldCases))el('fieldCase').add(new Option(name,key));
 el('fieldCase').onchange=drawField;
 const link=el('fieldTry').querySelector('a');
 link.textContent='Probar la condición seleccionada en la demo de la fase 08 ↑';
 link.onclick=()=>{if(!capture)el('demoCase').value=el('fieldCase').value};
 for(const button of el('fieldTabs').children)button.onclick=()=>{
  fieldMetric=button.dataset.key;
  for(const b of el('fieldTabs').children)b.setAttribute('aria-pressed',b===button);
  drawField();
 };
 drawField();
}
function drawWarp(){
 if(!liveInfo?.demoPeaks?.speed||el('warp').hidden)return;
 const {demoPeaks:{clean,speed},rate,size,hop}=liveInfo;
 const percent=el('warpRate').valueAsNumber,factor=1+percent/100;
 const dt=el('warpTime').valueAsNumber,df=el('warpFreq').valueAsNumber;
 const seconds=hop/rate,hz=rate/size;
 el('warpValue').textContent=fmt(percent)+' %';
 el('warpTimeValue').textContent='±'+fmt(1000*dt*seconds)+' ms';
 el('warpFreqValue').textContent='±'+fmt(df*hz)+' Hz';
 const ceiling=Math.max(1000,...clean.map(([,f])=>f*hz*1.05),...speed.map(([,f])=>f*hz));
 const map=axes('warpMap',5,0,ceiling,'s','Hz');
 for(const [t,f] of speed)map.dot(map.x(t*seconds),map.y(f*hz),blue,1.4);
 let hits=0,visible=0;
 for(const [t,f] of clean){
  const time=t/factor,bin=f*factor;
  if(time*seconds>5||bin>size/2)continue;
  visible++;
  const hit=speed.some(([a,b])=>Math.abs(a-Math.round(time))<=dt&&Math.abs(b-Math.round(bin))<=df);
  if(hit)hits++;
  map.dot(map.x(time*seconds),map.y(bin*hz),hit?mint:coral,2.6);
 }
 el('warpCount').textContent=hits+' de '+visible+' picos previstos tienen un vecino entre los picos mostrados.';
}
function initAdaptive(){
 const r=liveInfo.adaptive;
 if(!r)return;
 el('adaptiveBody').hidden=el('toAdaptive').hidden=false;
 el('adaptiveIntro').textContent='Al reproducir a velocidad relativa v, un pico en (t, f) se desplaza hacia (t / v, f × v). Cambian las dos frecuencias y el intervalo que forman cada huella.';
 if(liveInfo.demoPeaks.speed){
  el('warp').hidden=el('speedDemo').hidden=false;
  for(const key of ['warpRate','warpTime','warpFreq'])el(key).oninput=drawWarp;
  el('speedDemo').onclick=()=>startLive(true,'speed');
  drawWarp();
 }
 el('adaptiveRule').textContent='Sin corregir: 5 votos, '+fmt(r.margin)+' % de ventaja y '+fmt(r.concentration)+
  ' % de concentración, o 40 votos, 50 % y 0.5 %. Si hay votos pero no basta, se invierten dos velocidades posibles (−2 % y +2 %). Solo se acepta una única corrección con 40 votos, 50 % de ventaja y 1 % de concentración. Se usa el catálogo completo, sin los filtros anteriores.';
 el('adaptiveMethod').textContent=fmt(r.size)+' conocidas y '+fmt(r.size)+' ausentes por ID. Seis versiones por pista, semilla '+r.seed+'. Son recuentos de una muestra, no una estimación del catálogo completo.';
 const select=el('adaptiveMetric');
 select.onchange=()=>el('adaptiveRows').replaceChildren(...Object.entries(fieldCases).map(([key,[label]])=>
  tableRow([label,...r.outcomes[key].map(row=>row[select.value]+' / '+r.size)])));
 select.onchange();
}
function showAdaptive(data){
 if(!liveInfo.adaptive)return;
 el('trials').hidden=!data?.trials;
 const state=el('adaptiveState');
 if(!data?.trials){
  el('trialRows').replaceChildren();
  state.textContent=data?.error||'Completa cinco segundos en la fase 08 para ver los intentos.';
  return;
 }
 const winner=data.trials.find(t=>t.percent===data.selected);
 const label=p=>(p>0?'+':'')+p+' %';
 state.textContent=winner?'Aceptar '+winner.leader+' · hipótesis '+label(winner.percent)+'.':
  'Rechazar: no hay una única hipótesis con evidencia suficiente.';
 el('trialRows').replaceChildren(...data.trials.map(t=>{
  const row=tableRow([label(t.percent),t.leader??'Sin votos',fmt(t.score),fmt(t.second),
   t.votes?fmt(100*t.score/t.votes)+' %':'Sin votos']);
  row.classList.toggle('active',t===winner);return row;
 }));
}
const scaleNames={...Object.fromEntries(Object.entries(fieldCases).map(([k,[label]])=>[k,label])),
 speed:'Velocidad +2 %',slow1:'Velocidad −1 %',fast1:'Velocidad +1 %',pitchDown:'Tono −1 semitono',pitchUp:'Tono +1 semitono'};
async function refreshScale(){
 const button=el('scaleRefresh'),state=el('scaleState'),body=el('scaleBody');
 button.disabled=true;
 try{
  const response=await fetch('/api/scale');
  if(!response.ok)throw Error('report');
  const r=await response.json();
  if(!r){
   body.hidden=true;state.textContent='Aún no hay un par completo en el informe local.';return;
  }
  const label=r.size===r.target?'Estudio completo':'Resultado parcial';
  state.textContent=label+' · '+fmt(2*r.size)+' de '+fmt(2*r.target)+' pistas · '+fmt(20*r.size)+
   ' consultas. Pistas por clase: '+r.size+'.';
  el('scaleProgress').max=r.target;el('scaleProgress').value=r.size;
  const metric=el('scaleMetric');
  metric.onchange=()=>el('scaleRows').replaceChildren(...Object.entries(scaleNames).map(([k,name])=>
   tableRow([name,...r.outcomes[k].map(x=>fmt(100*x[metric.value]/r.size)+' %')])));
  metric.onchange();
  el('scaleTimes').replaceChildren(...['firstMs','totalMs'].map((k,i)=>
   tableRow([i?'Total':'Primer intento',...r.latency[k].map(ms=>fmt(ms)+' ms')])));
  body.hidden=false;
 }catch(e){
  body.hidden=true;state.textContent='Informe no disponible. Comprueba el catálogo y los parámetros.';
 }finally{button.disabled=false}
}
let tuningResult=null,tuningMode='pitch',tuningRevision=0;
function drawTuning(){
 if(!liveInfo?.tuning)return;
 const {g,w,h}=surface('tunePlot'),left=w<400?70:108,span=w-left-56;
 const rows=tuningResult?.candidates||[];
 g.font='12px Menlo,monospace';g.textAlign='center';
 for(const value of [0,.2,.4,.6,.8,1]){
  const x=left+span*value;
  g.fillStyle=value===.4?gold:'#d4e3ff';g.fillText(fmt(value),x,22);
  g.strokeStyle=value===.4?gold:'#30487a';
  g.beginPath();g.moveTo(x,32);g.lineTo(x,h-12);g.stroke();
 }
 if(!rows.length){
  g.fillStyle='#d4e3ff';g.fillText(tuningResult?'Sin candidatos':'Analiza el fragmento',w/2,h/2);return;
 }
 g.textAlign='left';
 rows.forEach((row,i)=>{
  const y=54+i*43,width=span*Math.max(0,row.score);
  g.fillStyle='#e4edff';g.fillText(row.name,10,y+4,left-16);
  g.fillStyle=i?blue:tuningResult.accepted?mint:coral;
  g.fillRect(left,y-9,width,18);g.fillText(row.score.toFixed(3),left+width+5,y+4);
 });
}
function showTuning(data,label){
 if(!liveInfo?.tuning)return;
 tuningResult=data;
 drawTuning();
 const best=data?.candidates[0];
 el('tuneEvidence').hidden=!best;
 el('tuneState').textContent=label+(data?(data.accepted?' · Aceptar '+best.name:' · Rechazar'):'');
 el('tuneTiming').textContent=data?'Selección: '+fmt(data.shortlistMs)+' ms · Total: '+fmt(data.totalMs)+' ms.':'';
 metrics('tuneMetrics',best?[
  ['Velocidad estimada',best.speed.toFixed(2)+' %'],['Tono en semitonos',best.semitones.toFixed(2)],
  ['Inicio estimado',fmt(best.offset)+' s'],['Puntuación',best.score.toFixed(3)],['Ventaja',data.gap.toFixed(3)]
 ]:[]);
}
function initTuning(){
 if(!liveInfo.tuning)return;
 el('tuneBody').hidden=el('toTuning').hidden=false;
 el('tuneIntro').textContent='El índice compara un segundo a la vez en '+fmt(liveInfo.catalogSize)+
  ' pistas y alinea hasta seis candidatas. Prueba el WAV '+liveInfo.tracks[0].name+' sin micrófono. El buscador solo recibe el audio modificado.';
 const amount=el('tuneAmount'),button=el('tuneRun');
 amount.oninput=()=>{
  tuningRevision++;
  const value=amount.valueAsNumber/10;
  el('tuneValue').textContent=fmt(value)+(tuningMode==='speed'?' %':Math.abs(value)===1?' semitono':' semitonos');
  showTuning(null,'Pulsa Identificar fragmento para probar el ajuste.');
 };
 for(const b of el('tuneMode').children)b.onclick=()=>{
  tuningMode=b.dataset.mode;
  for(const other of el('tuneMode').children)other.setAttribute('aria-pressed',b===other);
  amount.max=tuningMode==='pitch'?10:40;amount.min=-Number(amount.max);
  amount.value=tuningMode==='pitch'?10:15;amount.oninput();
 };
 amount.oninput();
 button.onclick=async()=>{
  const version=++tuningRevision;
  button.disabled=true;showTuning(null,'Buscando…');
  try{
   const response=await fetch('/api/tuning',{method:'POST',headers:{'Content-Type':'application/json','X-Lab':'1'},
    body:JSON.stringify({kind:tuningMode,tenths:amount.valueAsNumber})});
   const data=await response.json();
   if(version===tuningRevision)showTuning(response.ok?data:null,response.ok?'Demo':data.error||'No disponible');
  }catch(e){if(version===tuningRevision)showTuning(null,'No se pudo analizar la demo.')}
  finally{button.disabled=!!capture}
 };
 const r=liveInfo.tuningReport;
 if(!r)return;
 el('tuneStudy').hidden=false;
 el('tuneSample').textContent=fmt(20*r.size)+' consultas sobre '+r.size+' pistas conocidas y '+r.size+' ausentes. Cada pista se prueba en diez condiciones.';
 const metric=el('tuneMetric');
 metric.onchange=()=>el('tuneRows').replaceChildren(...Object.entries(scaleNames).map(([k,name])=>
  tableRow([name,...[r.baseline.outcomes[k][2],r.outcomes[k]].map(x=>fmt(100*x[metric.value]/r.size)+' %')])));
 metric.onchange();
 el('tuneTimes').replaceChildren(...[r.baseline.latency.totalMs,r.latency].map((pair,i)=>
  tableRow([i?'Espectral':'Adaptativa',...pair.map(ms=>fmt(ms)+' ms')])));
}
const hybridReasons={
 spectral:'El espectro basta. Los votos no intervienen.',
 weak:'El espectro no alcanza los mínimos para pedir otra opinión.',
 confirmed:'Los votos superan los tres mínimos y confirman la misma ID.',
 votes:'La evidencia de las huellas no supera los tres mínimos.',
 conflict:'Las huellas favorecen otra ID. Se evita elegir entre las dos.',
 unavailable:'No se pudo consultar el catálogo de huellas.'
};
function showHybrid(frame,label){
 const d=frame?.hybrid,t=frame?.tuning,best=t?.candidates[0],v=frame?.catalog?.candidates?.[0];
 el('hybridSpectral').textContent=best?.name||(d?'Sin candidato':'Sin analizar');
 el('hybridScore').textContent=best?'Puntuación '+best.score.toFixed(3)+' · Ventaja '+t.gap.toFixed(3):'';
 el('hybridVotes').textContent=v?.name||(d?'Sin candidato':'Sin analizar');
 const e=d?.evidence;
 el('hybridMargin').textContent=e?.score?fmt(e.score)+' votos · Ventaja '+fmt(100*(e.score-e.second)/e.score)+
  ' % · Concentración '+fmt(100*e.score/e.votes)+' %':v?fmt(v.score)+' votos · Solo referencia':'';
 el('hybridVerdict').textContent=d?(d.accepted?'Aceptar '+best.name:'Rechazar'):'Pendiente';
 el('hybridReason').textContent=d?hybridReasons[d.reason]:'';
 el('hybridState').textContent=label;
}
function initHybrid(){
 if(!liveInfo.tuning||!liveInfo.catalogSize)return;
 el('hybridBody').hidden=el('toHybrid').hidden=false;
 el('hybridIntro').textContent='Compara cinco segundos de '+liveInfo.tracks[0].name+
  ' con '+fmt(liveInfo.catalogSize)+' pistas. Elige una condición y sigue la decisión del mismo fragmento en los dos índices.';
 const select=el('hybridCase');
 for(const key of liveInfo.demos)select.add(new Option(fieldCases[key][0],key));
 if(liveInfo.demos.includes('ambient'))select.value='ambient';
 select.onchange=()=>{el('hybridEffect').textContent=fieldCases[select.value][1]};
 select.onchange();
 el('hybridDemo').onclick=()=>startLive(true,select.value);
 if(!liveInfo.hybridReport)return;
 el('hybridStudy').hidden=false;
 const metric=el('hybridMetric'),sample=el('hybridSet');
 if(liveInfo.hybridValidation)sample.add(new Option('Validación independiente','fresh',true,true));
 for(const o of el('tuneMetric').options)metric.add(new Option(o.text,o.value));
 metric.onchange=sample.onchange=()=>{
  const h=sample.value==='fresh'?liveInfo.hybridValidation:liveInfo.hybridReport;
  const total=20*h.size,checks=total-(h.reasons.spectral||0)-(h.reasons.weak||0);
  const sum=key=>Object.values(h.outcomes).reduce((a,x)=>a+x[key],0);
  el('hybridSample').textContent=fmt(total)+' consultas · '+h.size+' conocidas y '+h.size+' ausentes por condición. Híbrido: '+
   fmt(sum('correct'))+' aciertos y '+fmt(sum('falseAccept'))+' falsos positivos.';
  el('hybridCount').textContent=fmt(checks)+' consultas necesitaron huellas. Se aceptaron '+fmt(h.reasons.confirmed||0)+' de ellas.';
  el('hybridRows').replaceChildren(...Object.entries(scaleNames).map(([k,name])=>
   tableRow([name,...[h.spectral,h.outcomes].map(x=>fmt(100*x[k][metric.value]/h.size)+' %')])));
  el('hybridTimes').replaceChildren(...[...h.latency,...h.tail].map((ms,i)=>
   tableRow([['Mediana','P95','P99','Máximo'][i],fmt(ms)+' ms'])));
 };
 metric.onchange();
}
let peakLayer='both';
function drawCoherence(){
 const r=liveInfo?.coherence;
 if(!r)return;
 const item=r.examples[el('coherenceCase').selectedIndex];
 if(!item)return;
 const map=axes('coherenceMap',5,0,240,'s','Banda');
 for(const [key,color] of [['reference',blue],['query',coral]]){
  if(peakLayer!=='both'&&peakLayer!==key)continue;
  for(const [t,f] of item[key])map.dot(map.x(t/20),map.y(f),color,key==='reference'?2.5:1.5);
 }
 const sample=el('rocSample').value,curve=r[sample],size=sample==='design'?300:r.perClass;
 const cut=el('coherenceCut').valueAsNumber,base=curve[0],chosen=curve[cut];
 el('rocNote').textContent=sample==='design'?'30 pistas conocidas y 30 ausentes. Estos errores sirvieron para diseñar el filtro.':
  '100 pistas conocidas y 100 ausentes, distintas de las muestras anteriores.'+
  (base[2]===0?' La curva es vertical porque el híbrido ya rechazó todas las ausentes.':'');
 const rate=n=>100*n/size;
 const roc=axes('coherenceRoc',Math.max(1,Math.ceil(rate(base[2]))),0,100,'%','%');
 const point=([correct,wrong,fp])=>[roc.x(rate(fp)),roc.y(rate(correct+wrong))];
 roc.g.beginPath();
 for(const row of curve)roc.g.lineTo(...point(row));
 roc.g.lineWidth=2;roc.g.strokeStyle='#d4e3ff';roc.g.stroke();
 for(const [i,color,radius] of [[0,coral,8],[r.threshold,blue,6],[cut,mint,4]])
  roc.dot(...point(curve[i]),color,radius);
 el('cutValue').textContent=(cut/100).toFixed(2);
 el('pairTitle').textContent=item.source+' → '+item.target;
 el('pairTransform').textContent='Alineación estimada: '+fmt(item.speed)+' % de velocidad y '+fmt(item.semitones)+' semitonos.';
 el('pairReason').textContent='Ventaja: '+item.gap.toFixed(3)+'. Correlación tras restar la media de cada banda: '+
  item.correlation.toFixed(3)+'. Evidencia: el mayor valor entre la ventaja y la mitad de la correlación, '+item.score.toFixed(3)+'.';
 const keep=item.confirmed||item.score>=cut/100;
 el('pairVerdict').textContent=(item.falseAccept?'Falso positivo':'Acierto')+' de fase 15 · '+
  (item.confirmed?'Se conserva por huellas.':keep?'Se acepta con este umbral.':'Se rechaza con este umbral.');
 el('coherenceRows').replaceChildren(...['ID correcta','ID errónea','Falso positivo'].map((name,i)=>
  tableRow([name,fmt(base[i]),fmt(chosen[i])])));
 el('cutSummary').textContent='Falsos positivos evitados: '+fmt(base[2]-chosen[2])+'. Aciertos perdidos: '+
  fmt(base[0]-chosen[0])+'. Simulación local: no cambia la regla fija de '+(r.threshold/100).toFixed(2)+'.';
}
function initCoherence(){
 const r=liveInfo.coherence;
 if(!r)return;
 el('coherenceBody').hidden=el('toCoherence').hidden=false;
 el('coherenceIntro').textContent='Dos pistas pueden compartir frecuencias sin compartir ritmo. Compara sus picos tras corregir el tiempo y el tono estimados.';
 const select=el('coherenceCase'),slider=el('coherenceCut');
 r.examples.forEach((item,i)=>select.add(new Option((item.falseAccept?'Error':'Control')+' · '+item.source+' · '+scaleNames[item.condition],i)));
 select.onchange=slider.oninput=el('rocSample').onchange=drawCoherence;
 for(const b of el('peakLayers').children)b.onclick=()=>{
  peakLayer=b.dataset.layer;
  for(const other of el('peakLayers').children)other.setAttribute('aria-pressed',b===other);
  drawCoherence();
 };
 el('cutOff').onclick=()=>{slider.value=0;drawCoherence()};
 el('cutReset').onclick=()=>{slider.value=r.threshold;drawCoherence()};
 el('cutReset').onclick();
}
let insertions=[],buildClock=null;
function pauseBuild(){
 clearInterval(buildClock);buildClock=null;
 el('buildPlay').textContent='Reproducir';
}
function drawBuild(follow=false){
 const study=liveInfo?.collisions;
 if(!study)return;
 const {rows,names,source,start}=study.demo,n=el('buildSeek').valueAsNumber;
 const select=el('bucketKey'),hide=el('hideSource').checked;
 if(follow)select.selectedIndex=n?insertions[n-1].row:0;
 const key=select.selectedIndex,entry=rows[key],buckets=rows.map(()=>[]),votes=new Map();
 for(const {row,id,time} of insertions.slice(0,n)){
  buckets[row].push([id,time]);
  if(hide&&id===source)continue;
  if(!votes.has(id))votes.set(id,new Map());
  const hist=votes.get(id),delta=time-rows[row].anchor;
  hist.set(delta,(hist.get(delta)||0)+1);
 }
 el('buildCount').textContent='Apariciones: '+n+' / '+insertions.length+' · Claves insertadas: '+buckets.filter(b=>b.length).length;
 const {g,w,h,dot}=surface('bucketPlot'),step=(h-24)/rows.length;
 const spacing=(w-68)/Math.max(...rows.map(r=>r.hits.length));
 g.font='11px Menlo,monospace';
 buckets.forEach((bucket,j)=>{
  const y=12+(j+.5)*step;
  if(j===key){g.fillStyle='#26467a';g.fillRect(0,y-step/2,w,step)}
  g.fillStyle='#d4e3ff';g.fillText('#'+(j+1),12,y+4);
  g.strokeStyle='#355180';g.beginPath();g.moveTo(46,y);g.lineTo(w-14,y);g.stroke();
  bucket.forEach(([id],i)=>dot(54+i*spacing,y,
   insertions[n-1]?.row===j&&i===bucket.length-1?coral:id===source?mint:blue,4));
 });
 const hits=buckets[key],anchor=entry.anchor;
 el('bucketLabel').textContent='Clave '+entry.key+' · Ancla '+anchor+' · '+new Set(hits.map(x=>x[0])).size+' pistas';
 el('bucketRows').replaceChildren(...hits.map(([id,t])=>{
  const row=tableRow([names[id],t,t-anchor]);
  row.classList.toggle('source',id===source);return row;
 }));
 const others=new Map(),origin=votes.get(source)||new Map();
 let best=0,leaders=[];
 for(const [id,hist] of votes){
  const score=Math.max(...hist.values());
  if(score>best){best=score;leaders=[]}
  if(score===best)leaders.push(id);
  if(id!==source)for(const [d,v] of hist)others.set(d,Math.max(others.get(d)||0,v));
 }
 const a=axes('collisionVotes',8.1,0,Math.max(4,Math.ceil(best/4)*4),'s','Votos',-3.1);
 for(const [hist,color] of [[others,blue],[origin,mint]]){
  a.g.fillStyle=color;
  for(const [d,v] of hist)a.g.fillRect(a.x(d*liveInfo.hop/liveInfo.rate)-1.5,a.y(v),3,a.y(0)-a.y(v));
 }
 const actual=start/liveInfo.rate;
 a.g.fillStyle=coral;a.g.fillRect(a.x(actual),a.top,1,a.height);
 let message='Aún no hay votos.';
 const label=best===1?' voto':' votos';
 if(leaders.length===1){
  const [winner]=leaders,hist=votes.get(winner);
  const offset=Math.min(...[...hist.keys()].filter(t=>hist.get(t)===best));
  message='Líder '+names[winner]+' · '+best+label+' a '+(offset*liveInfo.hop/liveInfo.rate).toFixed(3)+' s'+
   (best<5?' · Bajo el mínimo.':'.');
 }else if(leaders.length)message='Empate entre '+leaders.length+' pistas con '+best+label+'.';
 el('offsetSummary').textContent=message+' Inicio real: '+actual.toFixed(3)+' s.';
 el('buildStep').disabled=n===insertions.length;
 if(n===insertions.length)pauseBuild();
}
function initCollisions(){
 const study=liveInfo.collisions;
 if(!study)return;
 const {demo,densities,total,sample,statuses}=study;
 el('collisionBody').hidden=el('toCollisions').hidden=false;
 el('collisionIntro').textContent='Sigue '+demo.rows.length+' claves de una consulta de tres segundos de '+demo.names[demo.source]+
  '. Todas aparecen en el origen y en otras pistas. Recreamos la inserción por clave con el tope de 48 picos/s.';
 demo.rows.forEach(({hits},row)=>{
  el('bucketKey').add(new Option('Clave #'+(row+1),row));
  for(const [id,time] of hits)insertions.push({row,id,time});
 });
 const slider=el('buildSeek'),playButton=el('buildPlay');
 slider.max=insertions.length;
 function moveTo(n){slider.value=n;drawBuild(true)}
 for(const [id,position] of [['buildStart',0],['buildEnd',insertions.length]])
  el(id).onclick=()=>{pauseBuild();moveTo(position)};
 el('buildStep').onclick=()=>{pauseBuild();moveTo(slider.valueAsNumber+1)};
 slider.oninput=()=>{pauseBuild();drawBuild(true)};
 el('bucketKey').onchange=()=>{pauseBuild();drawBuild()};
 el('hideSource').onchange=()=>drawBuild();
 playButton.onclick=()=>{
  if(buildClock!==null){pauseBuild();return}
  if(slider.valueAsNumber===insertions.length)moveTo(0);
  playButton.textContent='Pausar';
  buildClock=setInterval(()=>moveTo(slider.valueAsNumber+1),110);
 };
 document.addEventListener('visibilitychange',()=>{if(document.hidden)pauseBuild()});
 moveTo(insertions.length);
 const size=el('densitySize'),condition=el('densityCase');
 densities[0].sizes.forEach(({size:n},i)=>size.add(new Option(fmt(n),i)));
 size.selectedIndex=size.options.length-1;
 el('densityIntro').textContent='Primeros ocho segundos de '+fmt(total)+' archivos. Sin procesar por duración: '+
  fmt(statuses.short||0)+'; por decodificación: '+fmt(statuses.decode||0)+'; sin huellas: '+fmt(statuses.silent||0)+
  '. Comparamos las mismas '+sample+' consultas de tres segundos en cada catálogo.';
 size.onchange=condition.onchange=()=>el('densityRows').replaceChildren(...densities.map(d=>{
  const group=d.sizes[size.selectedIndex],r=group[condition.value];
  return tableRow([d.quota*4,fmt(group.indexed),fmt(group.postings),fmt(group.postings/131072),
   r.correct+' %',r.wrong+' %',r.missed+' %',r.falseAccept+' %']);
 }));
 size.onchange();
 metrics('sharedKeys',densities.map(d=>[d.quota*4+' picos/s · '+fmt(d.distinct)+' claves',fmt(100*d.shared/d.distinct)+' %']));
}
let physicalResult=null;
function checkPhysical(){
 const absent=el('physicalAbsent').checked,input=el('physicalId'),state=el('physicalState');
 input.disabled=absent;
 if(!physicalResult){state.textContent='Se necesita una captura de cinco segundos, no una demo.';return}
 if(!absent&&!input.value.trim()){state.textContent='Indica la etiqueta para comprobar el resultado.';return}
 const verdict=name=>!name?(absent?'Rechazo correcto':'Rechazo de conocida'):
  (absent?'Falso positivo':input.value.trim()===name?'Acierto':'ID errónea')+' ('+name+')';
 const {adaptive,tuning,hybrid,coherence}=physicalResult,lines=[];
 if(adaptive?.trials)lines.push('Adaptativa: '+verdict(adaptive.trials.find(t=>t.percent===adaptive.selected)?.leader));
 if(tuning)lines.push('Espectral: '+verdict(tuning.accepted&&tuning.candidates[0].name));
 if(hybrid)lines.push('Híbrida: '+verdict(hybrid.accepted&&tuning.candidates[0].name));
 if(coherence)lines.push('Coherencia: '+verdict(coherence.accepted&&tuning.candidates[0].name));
 state.textContent=lines.join(' · ');
}
function initScale(){
 if(liveInfo.scale){
  el('scaleRefresh').hidden=false;
  el('scaleRefresh').onclick=refreshScale;
  refreshScale();
 }
 if(liveInfo.adaptive||liveInfo.tuning){
  el('physical').hidden=el('toScale').hidden=false;
  el('physicalId').oninput=el('physicalAbsent').onchange=checkPhysical;
 }
}
function drawCatalog(){
 if(!catalogReport)return;
 const {candidates,expected,count,ms,empty}=catalogReport;
 const remove=el('catalogExclude').checked&&expected!==null;
 judge();
 const rows=remove?candidates.filter(r=>r.id!==expected):candidates;
 const threshold=el('catalogThreshold').valueAsNumber;
 if(!el('catalogThreshold').checkValidity()||!Number.isInteger(threshold)){
  el('catalogVerdict').textContent='Introduce un número entero de votos entre 1 y 50,000,001.';
  return;
 }
 const best=rows[0],score=best?.score||0,margin=score-(rows[1]?.score||0);
 let verdict;
 if(score<threshold)verdict=remove?'Rechazo correcto: el origen está fuera del catálogo.':'Ninguna pista alcanza el umbral.';
 else if(remove&&!margin)verdict='Falso positivo por ID: empate con '+fmt(score)+' votos sin la pista de origen.';
 else if(remove)verdict='Falso positivo por ID: '+best.name+' alcanza el umbral sin la pista de origen.';
 else if(!margin)verdict='Empate en el primer lugar. La identidad es ambigua.';
 else if(expected===null)verdict='Candidata: '+best.name+'. No hay identidad verificada para esta consulta.';
 else if(best.id===expected)verdict='Coincide con la pista de la demo: '+best.name+'.';
 else verdict='Identificación incorrecta: '+best.name+' supera a la pista de la demo.';
 el('catalogVerdict').textContent=verdict;
 metrics('catalogMetrics',[['Pistas con votos',fmt(rows.length)+' / '+fmt(count-Number(remove))],
  ['Margen en votos',rows.length>1?fmt(margin):'Sin rival'],['Búsqueda completa',fmt(ms)+' ms']]);
 plotCandidates(rows,threshold);
 const sizes=[300,500,count].filter((n,i,a)=>n<=count&&a.indexOf(n)===i);
 el('catalogGrowth').replaceChildren(...sizes.map(n=>{
  const group=rows.filter(r=>r.id<n);
  return tableRow([fmt(n-Number(remove&&expected<n)),fmt(group.length),
   fmt(group.reduce((sum,r)=>sum+r.votes,0)),fmt(group[0]?.score||0)]);
 }));
 el('catalogTop').replaceChildren(...rows.slice(0,5).map(r=>tableRow([
  r.name,fmt(r.votes),fmt(r.score),fmt(r.offset*liveInfo.hop/liveInfo.rate)+' s'])));
 el('catalogDetails').textContent='Tiempo de una búsqueda sobre '+fmt(count)+
  ' pistas, sin extracción de huellas. '+fmt(count-empty.length)+' tienen huellas. Los filtros se aplican después. '+
  (expected===null?'No se conoce el origen en el índice.':'Origen según el nombre del WAV: '+liveInfo.tracks[0].name+'.');
}
function showCatalog(data){
 catalogReport=data&&!data.error?data:null;
 el('judgePanel').hidden=!catalogReport;
 el('judgeStatus').textContent=data?.error||(liveInfo.catalogSize?'Usa la demo o completa una captura en vivo.':'Se necesita un catálogo compacto para comparar candidatos.');
 el('catalogReport').hidden=!catalogReport;
 el('catalogExclude').checked=false;
 el('catalogExclude').disabled=data?.expected==null;
 el('catalogThreshold').value=5;
 el('catalogStatus').textContent=data?.error||(liveInfo.catalogSize?
  fmt(liveInfo.catalogSize)+' pistas indexadas. '+(data?'Resultados del último corte completo de la fase 08.':
   'Ejecuta la demo o completa una captura de cinco segundos en la fase 08.'):
  'Sin índice compacto. Inicia el laboratorio con --catalog para comparar el catálogo completo.');
 drawCatalog();
}
function drawLive(){
 if(!liveInfo)return;
 const {rate,hop,size,tracks}=liveInfo,r=liveFrame,seconds=t=>t*hop/rate;
 const highest=r?.peaks.reduce((max,[,f])=>Math.max(max,f*rate/size),0)||0;
 const ceiling=highest?Math.min(rate/2,Math.ceil((highest+100)/2000)*2000):rate/2;
 const map=axes('micMap',5,0,ceiling,'s','Hz');
 const leader=tracks[r?.leader],best=r?.scores[r.leader]||0;
 const chart=axes('micHist',leader?Math.ceil(leader.end-leader.start):30,0,Math.max(4,best),'s','Votos',-5);
 if(!r)return;
 for(const [t,f] of r.peaks){
  const time=Math.min(seconds(t),r.seconds);
  map.dot(map.x(time),map.y(f*rate/size),time>r.seconds-.5?coral:blue,1.7);
 }
 for(const [delta,n] of r.histogram){
  const win=delta===r.offset;
  chart.g.fillStyle=win?coral:blue;
  chart.g.fillRect(chart.x(seconds(delta))-(win?2:1),chart.y(n),win?4:2,chart.y(0)-chart.y(n));
 }
}
function liveResults(frame,final=false){
 liveFrame=frame;
 const {tracks,hop,rate}=liveInfo;
 const best=frame?.scores[frame.leader]||0,leader=tracks[frame?.leader];
 el('micTracks').replaceChildren(...tracks.map(({name,start,end},i)=>{
  const row=tableRow([name,fmt(start)+' a '+fmt(end)+' s',frame?fmt(frame.scores[i]):'Sin datos']);
  row.classList.toggle('active',i===frame?.leader);
  return row;
 }));
 metrics('micMetrics',[['Picos',fmt(frame?.peakCount||0)],['Huellas',fmt(frame?.pairs||0)],['Votos alineados',fmt(best)]]);
 el('micOffset').textContent=leader?'Inicio estimado en '+leader.name+': '+fmt(leader.start+frame.offset*hop/rate)+' s.':'Sin desfase todavía.';
 el('micNote').textContent=frame&&frame.peaks.length<frame.peakCount?
  'Se dibujan '+fmt(frame.peaks.length)+' picos. La búsqueda usa todos.':'';
 let verdict='Esperando señal.';
 if(frame){
  const tie=frame.scores.filter(n=>n===best).length>1;
  verdict=(final?'Final':'Provisional')+' · '+fmt(frame.seconds)+' s · '+
   (best<5?'Sin coincidencia suficiente.':tie?'Empate entre pistas.':'Candidata: '+leader.name+' con '+fmt(best)+' votos.');
 }
 el('micResult').textContent=verdict;
 drawLive();
}
function releaseMic(session){
 clearTimeout(session.timeout);
 clearInterval(session.tick);
 session.stream?.getTracks().forEach(track=>track.stop());
 if(session.node){session.node.port.onmessage=null;session.node.disconnect()}
 if(session.context?.state!=='closed')session.context?.close().catch(()=>{});
 session.context=null;
 el('micEmergency').hidden=true;
 el('micLine').classList.remove('recording');
}
function stopLive(message){
 if(capture){
  const session=capture;capture=null;
  session.controller.abort();releaseMic(session);
  session.pcm?.fill(0);
 }
 el('micStart').disabled=el('micDemo').disabled=false;
 el('demoCase').disabled=false;
 el('speedDemo').disabled=false;
 el('tuneRun').disabled=false;
 el('hybridDemo').disabled=el('hybridCase').disabled=false;
 if(!liveFrame?.hybrid)showHybrid(null,message);
 el('judgeDemo').disabled=el('catalogDemo').disabled=!liveInfo.catalogSize;
 if(!liveFrame?.catalog)showCatalog(null);
 if(liveInfo.adaptive&&!liveFrame?.adaptive)showAdaptive({error:message});
 el('micStop').disabled=true;el('micClear').disabled=false;
 el('micState').textContent=message;
}
async function sendLive(session){
 if(session.busy||capture!==session)return;
 const n=session.steps;
 session.busy=true;
 try{
  const body=session.demo?'{}':session.pcm.slice(0,n*liveInfo.rate/2);
  const response=await fetch(session.demo?'/api/live/demo?steps='+n+'&condition='+session.condition:'/api/live',{
   method:'POST',signal:session.controller.signal,body,
   headers:{'X-Lab':'1','Content-Type':session.demo?'application/json':'application/octet-stream'}
  });
  if(!response.ok)throw Error(response.status);
  const data=await response.json();
  if(capture!==session)return;
  liveResults(data,n===session.total);
  if(data.tuning)showTuning(data.tuning,session.demo?'Demo de la fase 08':'Micrófono');
  if(data.hybrid)showHybrid(data,session.demo?'Demo · '+fieldCases[session.condition][0]:'Micrófono · 5 s');
  if(data.coherence)el('coherenceLive').textContent=(session.demo?'Demo':'Micrófono')+' · Regla fija: '+
   (data.coherence.accepted?'aceptar '+data.tuning.candidates[0].name:'rechazar')+
   ' · '+(!data.hybrid.accepted?'El híbrido ya rechazó.':data.hybrid.reason==='confirmed'?'Confirmación por huellas.':
    'Evidencia '+data.coherence.score.toFixed(3)+'.');
  if(data.catalog){
   showCatalog(data.catalog);
   showAdaptive(data.adaptive||{error:data.catalog.error});
   if(!session.demo&&(data.adaptive?.trials||data.hybrid)){
    physicalResult={adaptive:data.adaptive,tuning:data.tuning,hybrid:data.hybrid,coherence:data.coherence};checkPhysical();
   }
   if(session.demo)el('catalogStatus').textContent+=' Demo: '+fieldCases[session.condition][0]+'.';
  }
  session.busy=false;
  if(n===session.total)stopLive(session.demo?'Demo terminada: '+fieldCases[session.condition][0]+'.':'Micrófono apagado. Análisis terminado.');
  else if(n<session.steps)sendLive(session);
 }catch(e){
  if(capture===session)stopLive(e.message==='422'?'Límite de picos o votos excedido.':'No se pudo analizar. Vuelve a intentarlo.');
 }
}
function receiveBlock(session,block){
 if(capture!==session||session.steps>=session.total)return;
 if(!session.demo)session.pcm.set(block,session.steps*liveInfo.rate/2);
 session.steps++;
 el('micProgress').value=session.steps/2;
 el('micTime').textContent=fmt(session.steps/2)+' / '+fmt(session.total/2)+' s';
 if(session.steps===session.total){
  releaseMic(session);
  el('micState').textContent='Captura terminada. Calculando resultado…';
  if(liveInfo.catalogSize)el('catalogStatus').textContent='Buscando en '+fmt(liveInfo.catalogSize)+' pistas. La primera lectura del índice puede tardar.';
 }
 sendLive(session);
}
function clearLive(){
 el('coherenceLive').textContent='Sin consulta de la fase 08.';
 showHybrid(null,'Elige una demo o inicia una captura en la fase 08.');
 tuningRevision++;showTuning(null,'Pulsa Identificar fragmento para probar el ajuste.');
 physicalResult=null;checkPhysical();
 el('micTime').textContent='0 / 5 s';el('micProgress').value=0;
 el('micState').textContent='Micrófono apagado.';el('micClear').disabled=true;
 liveResults(null);
 showCatalog(null);
 showAdaptive(null);
}
async function startLive(demo,condition='clean'){
 if(capture||document.hidden)return;
 clearLive();
 const s={demo,condition,controller:new AbortController(),steps:0,total:demo?liveInfo.demoSteps:10};
 capture=s;
 el('demoCase').disabled=true;
 el('speedDemo').disabled=true;
 el('tuneRun').disabled=true;
 el('hybridDemo').disabled=el('hybridCase').disabled=true;
 showHybrid(null,'Analizando los cinco segundos de la fase 08…');
 if(liveInfo.adaptive)el('adaptiveState').textContent='Analizando la consulta de la fase 08…';
 el('judgeDemo').disabled=el('catalogDemo').disabled=true;
 el('judgeStatus').textContent='Procesando la consulta…';
 if(liveInfo.catalogSize)el('catalogStatus').textContent='Esperando el último corte de la fase 08…';
 el('micStart').disabled=el('micDemo').disabled=true;el('micStop').disabled=false;
 if(demo){
  el('demoCase').value=condition;
  el('micState').textContent='Demo con '+liveInfo.tracks[0].name+' · '+fieldCases[condition][0]+' · micrófono apagado';
  s.tick=setInterval(()=>receiveBlock(s),500);
  return;
 }
 el('micState').textContent='Esperando permiso del navegador…';
 try{
  s.context=new AudioContext({sampleRate:liveInfo.rate});
  await s.context.resume();
  if(capture!==s)return;
  if(s.context.sampleRate!==liveInfo.rate)throw Error('rate');
  await s.context.audioWorklet.addModule('/lab-mic.js');
  if(capture!==s)return;
  const stream=await navigator.mediaDevices.getUserMedia({audio:{
   channelCount:1,echoCancellation:false,noiseSuppression:false,autoGainControl:false
  }});
  if(capture!==s){stream.getTracks().forEach(t=>t.stop());return}
  s.stream=stream;s.pcm=new Int16Array(5*liveInfo.rate);
  el('micEmergency').hidden=false;
  stream.getAudioTracks()[0].onended=()=>{if(capture===s)stopLive('Se desconectó el micrófono.')};
  s.node=new AudioWorkletNode(s.context,'lab-mic',{channelCount:1,channelCountMode:'explicit'});
  s.node.port.onmessage=e=>receiveBlock(s,e.data);
  s.source=s.context.createMediaStreamSource(stream);
  s.source.connect(s.node).connect(s.context.destination);
  s.timeout=setTimeout(()=>{if(capture===s)stopLive('Captura interrumpida. Comprueba el dispositivo.')},7500);
  el('micState').textContent='Micrófono activo · escuchando';
  el('micLine').classList.add('recording');
 }catch(e){
  if(capture===s)stopLive(e.name==='NotAllowedError'?'Permiso denegado. Puedes usar la demo.':'Micrófono no disponible. Prueba la demo.');
 }
}
async function initLive(){
 try{
  const response=await fetch('/api/live');
  if(!response.ok)throw Error(response.status);
  liveInfo=await response.json();
  initJudge();
  initField();
  initAdaptive();
  initScale();
  initTuning();
  initHybrid();
  initCoherence();
  initCollisions();
  clearLive();
  el('micStart').disabled=el('micDemo').disabled=false;
  el('micStart').onclick=()=>startLive(false);
  el('micDemo').onclick=()=>startLive(true,el('demoCase').value||'clean');
  el('judgeDemo').disabled=el('catalogDemo').disabled=!liveInfo.catalogSize;
  el('judgeDemo').onclick=el('catalogDemo').onclick=()=>startLive(true);
  el('catalogExclude').onchange=drawCatalog;
  el('catalogThreshold').oninput=drawCatalog;
  el('micStop').onclick=()=>stopLive('Detenido. Se conserva el último análisis.');
  el('micEmergency').onclick=el('micStop').onclick;
  el('micClear').onclick=()=>{el('physicalId').value='';el('physicalAbsent').checked=false;clearLive()};
  const leave=()=>{if(capture)stopLive('Detenido al salir de la pestaña.')};
  document.addEventListener('visibilitychange',()=>{if(document.hidden)leave()});
  window.addEventListener('pagehide',leave);
 }catch(e){el('micState').textContent='Catálogo no disponible. Reinicia el servidor.'}
}
function render(){
 const p=shown,{reference:r,summary:s,stats,peaks}=result;
 el('live').textContent=fmt(p.rate)+' Hz · '+fmt(p.size*p.padding)+' FFT · '+fmt(peaks.length)+' picos';
 metrics('resolution',[['Ventana',fmt(1000*p.size/p.rate)+' ms'],['Entre columnas',fmt(p.hop*1000/p.rate)+' ms'],['Entre filas',fmt(p.rate/(p.size*p.padding))+' Hz']]);
 metrics('density',[['Máximos 3 × 3',fmt(stats.maxima)],['Sobre el umbral',fmt(stats.above)],['Seleccionados / s',fmt(peaks.length)]]);
 el('bands').textContent='Picos por cuarto del espectro, de graves a agudos: '+stats.bands.join(' · ')+'. '+(stats.clean?
  'Persisten '+fmt(stats.survived)+' de '+fmt(stats.clean)+' picos limpios en la misma celda ('+fmt(100*stats.survived/stats.clean)+' %).':'Sin picos en la señal limpia.');
 el('limit').textContent=stats.limited||stats.cleanLimited?'Vista limitada a los 1.500 picos más intensos por señal. Las métricas usan esa selección.':'';
 metrics('pairCollisions',[['Claves repetidas',fmt(s.repeated)],['Por agrupación',fmt(s.merged)],['Solo claves',fmt(s.packedBytes)+' B']]);
 const rows=[['Original',r.peaks,r.pairs,r.distinct],['Experimento',peaks.length,s.total,s.distinct]];
 el('baseline').replaceChildren(...rows.map(row=>{
  const tr=document.createElement('tr');
  for(const value of row){const td=document.createElement('td');td.textContent=typeof value==='number'?fmt(value):value;tr.append(td)}
  return tr;
 }));
 heat=makeHeat();ribbon();plots();resetIndex();inspect();drawStress();
}
function setLayer(value){
 layer=value;
 el('survival').hidden=value!=='noise';
 for(const b of el('layers').children)b.setAttribute('aria-pressed',b.dataset.layer===value);
 if(result)drawMap('stars');
}
function init(data){
 initReplay();
 initStress();initLive();el('calibrate').onclick=runCalibration;
 defaults=data;cfg={...data};buildControls();
 el('source').oninput=e=>change('source',e.target.value);
 for(const b of el('presets').children)b.onclick=()=>{
  const [params,note]=presets[b.dataset.case];
  cfg={...defaults,...params};el('zoom').value='focus';el('guide').textContent=note;
  setLayer('both');sync();
 };
 el('reset').onclick=()=>{cfg={...defaults};el('guide').textContent='';el('zoom').value='focus';el('mapRange').value='auto';el('exclude').checked=false;el('speed').value='250';setLayer('both');sync()};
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
  clearTimeout(resize);resize=setTimeout(()=>{
   if(result){ribbon();plots();drawMap('stars');drawMap('zone');drawReplay();drawStress()}
   if(report)drawDecision();
   drawLive();
   drawCatalog();
   drawField();
   drawWarp();
   drawTuning();
   drawCoherence();
   drawBuild();
  },80);
 });
 setLayer('both');sync();
}
fetch('/api/defaults').then(r=>{if(!r.ok)throw Error(r.status);return r.json()}).then(init)
 .catch(()=>statusText('No se pudo iniciar el laboratorio. Recarga la página.',true));
