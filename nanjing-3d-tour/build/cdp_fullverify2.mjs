
const BASE='http://127.0.0.1:9222';
const fs=await import('node:fs');
async function connect(){
  const list=await (await fetch(BASE+'/json/list')).json();
  const page=list.find(t=>t.type==='page' && t.url.includes('127.0.0.1')) || list.find(t=>t.type==='page');
  if(!page) throw new Error('no page');
  const ws=new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res,rej)=>{ws.onopen=res;ws.onerror=rej;});
  let id=0; const pending=new Map(); const events=[];
  ws.onmessage=ev=>{const m=JSON.parse(ev.data); if(m.id&&pending.has(m.id)){const p=pending.get(m.id);pending.delete(m.id); if(m.error)p.rej(new Error(JSON.stringify(m.error))); else p.res(m.result);} else events.push(m);};
  const send=(method,params={})=>new Promise((res,rej)=>{const mid=++id;pending.set(mid,{res,rej});ws.send(JSON.stringify({id:mid,method,params}));});
  return {ws,send,events};
}
const {ws,send,events}=await connect();
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const evalv=async(expr,awaitPromise=false)=>{const r=await send('Runtime.evaluate',{expression:expr,returnByValue:true,awaitPromise});return r.result?r.result.value:undefined;};
await send('Page.enable'); await send('Runtime.enable'); await send('Log.enable');
await send('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
events.length=0;
await send('Page.navigate',{url:'http://127.0.0.1:8765/nanjing-3d-tour/index.html?v=10'});
let ready=false;
for(let i=0;i<50;i++){
  await sleep(250);
  const ok=await evalv("typeof window.__nanjing !== 'undefined'");
  if(ok===true){ready=true;break;}
}
if(!ready){
  const title=await evalv("document.title");
  const body=await evalv("document.body ? document.body.innerText.slice(0,300) : 'no body'");
  console.log('NOT_READY',title,body);
  process.exit(2);
}
console.log('READY');
fs.mkdirSync('nanjing-3d-tour/build/shots/stops',{recursive:true});
const results={};
function jget(v){ if(v===undefined||v===null) return undefined; try{return JSON.parse(v);}catch(e){return undefined;} }
// auto tour
await evalv("window.__nanjing.start(0)"); await sleep(300);
results.tourStart=jget(await evalv("JSON.stringify(window.__nanjing.state())"));
await evalv("window.__nanjing.advance(2.0)"); await sleep(150);
results.tourDwell=jget(await evalv("JSON.stringify(window.__nanjing.state())"));
await evalv("window.__nanjing.advance(7.0)"); await sleep(150);
results.tourNextStop=jget(await evalv("JSON.stringify(window.__nanjing.state())"));
await evalv("window.__nanjing.next()"); await sleep(150);
results.tourManualNext=jget(await evalv("JSON.stringify(window.__nanjing.state())"));
await evalv("window.__nanjing.pause()"); await sleep(100);
results.tourPaused=jget(await evalv("JSON.stringify(window.__nanjing.state())"));
await evalv("window.__nanjing.resume()"); await sleep(100);
results.tourResumed=jget(await evalv("JSON.stringify(window.__nanjing.state())"));
await evalv("window.__nanjing.pause()");
// collapse
await evalv("document.getElementById('collapseBtn').click()"); await sleep(700);
results.collapsed=jget(await evalv("JSON.stringify({state:window.__nanjing.state(),area:document.getElementById('mapArea').getBoundingClientRect().width})"));
let shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
fs.writeFileSync('nanjing-3d-tour/build/shots/11_collapsed.png',Buffer.from(shot.data,'base64'));
const beforeWheel=await evalv("JSON.stringify(window.__nanjing.state().goal)");
await send('Input.dispatchMouseEvent',{type:'mouseWheel',x:720,y:450,deltaX:0,deltaY:-420});
await sleep(700);
results.wheel=jget(await evalv("JSON.stringify({before:"+beforeWheel+",after:window.__nanjing.state().goal})"));
const beforeDrag=await evalv("JSON.stringify(window.__nanjing.state().goal)");
await send('Input.dispatchMouseEvent',{type:'mousePressed',x:700,y:520,button:'left',clickCount:1});
await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:820,y:520,button:'left',buttons:1});
await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:820,y:520,button:'left',clickCount:1});
await sleep(700);
results.drag=jget(await evalv("JSON.stringify({before:"+beforeDrag+",after:window.__nanjing.state().goal})"));
await evalv("document.querySelector('.poi-label[data-id=\"zhongshan\"]').click()"); await sleep(1200);
results.clickAfterCollapse=jget(await evalv("JSON.stringify({state:window.__nanjing.state(),area:document.getElementById('mapArea').getBoundingClientRect().width,detail:document.getElementById('detailName').textContent})"));
// credits
await evalv("document.getElementById('creditsBtn').click()"); await sleep(100);
results.creditsOpen=await evalv("document.getElementById('creditsModal').getAttribute('aria-hidden')");
await evalv("document.getElementById('closeCredits').click()");
results.creditsClosed=await evalv("document.getElementById('creditsModal').getAttribute('aria-hidden')");
// stops
await evalv("window.__nanjing.pause()");
const picks=[];
const kmLon=111.32*Math.cos(32.04*Math.PI/180);
const mapW=(119.00-118.60)*kmLon, mapH=(32.20-31.88)*111.32;
const list=jget(await evalv("JSON.stringify(window.__nanjing.list)"));
for(let i=0;i<18;i++){
  await evalv("window.__nanjing.goto("+i+"); window.__nanjing.snap();");
  await sleep(1600);
  const st=jget(await evalv("JSON.stringify(window.__nanjing.state())"));
  const d=jget(await evalv("JSON.stringify({name:document.getElementById('detailName').textContent,index:document.getElementById('detailIndex').textContent,photoW:document.getElementById('detailPhoto').naturalWidth,srcStart:document.getElementById('detailPhoto').src.slice(0,22),activeLabel:document.querySelector('.poi-label.is-active')?document.querySelector('.poi-label.is-active').dataset.id:null,activeHidden:document.querySelector('.poi-label.is-active')?document.querySelector('.poi-label.is-active').classList.contains('is-hidden'):null,visibleLabels:[...document.querySelectorAll('.poi-label:not(.is-hidden)')].map(e=>e.dataset.id)})"));
  if(!st||!d){ picks.push({i,error:'state missing'}); continue; }
  const poi=list[i];
  const ex=(poi.lon-118.60)*kmLon-mapW/2;
  const ez=-(poi.lat-31.88)*111.32+mapH/2;
  const tgt=st.camera.target.map(Number);
  const okPos=Math.abs(tgt[0]-ex)<0.06 && Math.abs(tgt[2]-ez)<0.06;
  const okHighlight=st.highlight && Number(st.highlight.haloOpacity)>0.5 && Number(st.highlight.gemEmissive)>0.9 && Number(st.highlight.beamOpacity)>0.15;
  const okPhoto=d.photoW>=900 && d.srcStart==='data:image/jpeg;base64';
  const okActive=d.activeLabel===poi.id && d.activeHidden===false;
  const okDetail=d.name===poi.name;
  shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
  fs.writeFileSync('nanjing-3d-tour/build/shots/stops/'+i+'.png',Buffer.from(shot.data,'base64'));
  picks.push({i,id:poi.id,name:poi.name,tier:poi.tier,okPos,okHighlight,okPhoto,okActive,okDetail,expected:[+ex.toFixed(2),+ez.toFixed(2)],target:st.camera.target,highlight:st.highlight,labels:d.visibleLabels.length});
}
results.stops=picks;
results.errors=events.filter(e=>e.method==='Runtime.exceptionThrown'||(e.method==='Log.entryAdded'&&e.params.entry.level==='error')).map(e=>e.params.exceptionDetails?e.params.exceptionDetails.exception.description:e.params.entry.text);
console.log(JSON.stringify(results,null,1));
ws.close();
