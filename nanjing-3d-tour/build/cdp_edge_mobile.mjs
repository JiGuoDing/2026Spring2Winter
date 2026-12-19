
const BASE='http://127.0.0.1:9222';
const fs=await import('node:fs');
async function connect(){
  const list=await (await fetch(BASE+'/json/list')).json();
  const page=list.find(t=>t.type==='page' && t.url.includes('127.0.0.1'));
  const ws=new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res,rej)=>{ws.onopen=res;ws.onerror=rej;});
  let id=0; const pending=new Map(); const events=[];
  ws.onmessage=ev=>{const m=JSON.parse(ev.data); if(m.id&&pending.has(m.id)){const p=pending.get(m.id);pending.delete(m.id); if(m.error)p.rej(new Error(JSON.stringify(m.error))); else p.res(m.result);} else events.push(m);};
  const send=(method,params={})=>new Promise((res,rej)=>{const mid=++id;pending.set(mid,{res,rej});ws.send(JSON.stringify({id:mid,method,params}));});
  return {ws,send,events};
}
const {ws,send,events}=await connect();
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const evalv=async(expr)=>{const r=await send('Runtime.evaluate',{expression:expr,returnByValue:true});return r.result?r.result.value:undefined;};
await send('Page.enable'); await send('Runtime.enable'); await send('Log.enable');
events.length=0;
// desktop
await send('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
await send('Page.navigate',{url:'http://127.0.0.1:8765/nanjing-3d-tour/index.html?v=11'});
await sleep(4000);
await evalv("window.__nanjing.overview(); window.__nanjing.snap()");
await sleep(1000);
console.log('DESKTOP_INIT',await evalv("JSON.stringify(window.__nanjing.state())"));
// collapse then start tour and advance twice
await evalv("document.getElementById('collapseBtn').click()"); await sleep(500);
await evalv("window.__nanjing.start(0)"); await sleep(200);
await evalv("window.__nanjing.advance(7)"); await sleep(200);
await evalv("window.__nanjing.advance(7)"); await sleep(200);
console.log('TOUR_COLLAPSED',await evalv("JSON.stringify({state:window.__nanjing.state(),area:document.getElementById('mapArea').getBoundingClientRect().width})"));
await evalv("window.__nanjing.pause()");
// edge stops
for(const id of ['niushou','qixia']){
  await evalv("window.__nanjing.goto('"+id+"'); window.__nanjing.snap()"); await sleep(1500);
  const st=await evalv("JSON.stringify(window.__nanjing.state())");
  console.log('EDGE_'+id,st);
  const shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
  fs.writeFileSync('nanjing-3d-tour/build/shots/12_'+id+'.png',Buffer.from(shot.data,'base64'));
}
// mobile
await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
await send('Page.navigate',{url:'http://127.0.0.1:8765/nanjing-3d-tour/index.html?v=11m'});
await sleep(4200);
console.log('MOBILE_INIT',await evalv("JSON.stringify({state:window.__nanjing?window.__nanjing.state():null,area:document.getElementById('mapArea').getBoundingClientRect().width,sidebar:document.getElementById('sidebar').getBoundingClientRect().toJSON(),hud:document.getElementById('hud').getBoundingClientRect().toJSON(),dock:document.getElementById('tourDock').getBoundingClientRect().toJSON()})"));
let shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
fs.writeFileSync('nanjing-3d-tour/build/shots/13_mobile_map.png',Buffer.from(shot.data,'base64'));
await evalv("document.getElementById('sidebarTab').click()"); await sleep(700);
console.log('MOBILE_SIDEBAR',await evalv("JSON.stringify(window.__nanjing.state())"));
shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
fs.writeFileSync('nanjing-3d-tour/build/shots/14_mobile_sidebar.png',Buffer.from(shot.data,'base64'));
await evalv("document.getElementById('collapseBtn').click()"); await sleep(500);
await evalv("window.__nanjing.select('fuzimiao')"); await sleep(1800);
console.log('MOBILE_SELECT',await evalv("JSON.stringify({state:window.__nanjing.state(),area:document.getElementById('mapArea').getBoundingClientRect().width,sheetTop:document.getElementById('sidebar').getBoundingClientRect().top})"));
shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
fs.writeFileSync('nanjing-3d-tour/build/shots/15_mobile_detail.png',Buffer.from(shot.data,'base64'));
// auto tour on mobile
await evalv("window.__nanjing.start(0)"); await sleep(200);
await evalv("window.__nanjing.advance(7)"); await sleep(200);
console.log('MOBILE_TOUR',await evalv("JSON.stringify(window.__nanjing.state())"));
shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
fs.writeFileSync('nanjing-3d-tour/build/shots/16_mobile_tour.png',Buffer.from(shot.data,'base64'));
console.log('ERRORS',await evalv("JSON.stringify(1)"),events.filter(e=>e.method==='Runtime.exceptionThrown'||(e.method==='Log.entryAdded'&&e.params.entry.level==='error')).map(e=>e.params.exceptionDetails?e.params.exceptionDetails.exception.description:e.params.entry.text));
ws.close();
