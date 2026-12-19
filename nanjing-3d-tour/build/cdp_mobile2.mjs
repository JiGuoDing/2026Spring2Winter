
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
await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
await send('Page.navigate',{url:'http://127.0.0.1:8765/nanjing-3d-tour/index.html?v=12m'});
await sleep(4200);
console.log('INIT',await evalv("JSON.stringify({state:window.__nanjing.state(),area:document.getElementById('mapArea').getBoundingClientRect().width,sidebarRect:document.getElementById('sidebar').getBoundingClientRect().toJSON(),dockOpacity:getComputedStyle(document.getElementById('tourDock')).opacity,labels:[...document.querySelectorAll('.poi-label:not(.is-hidden)')].map(e=>e.dataset.id)})"));
let shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
fs.writeFileSync('nanjing-3d-tour/build/shots/17_mobile_map.png',Buffer.from(shot.data,'base64'));
await evalv("document.getElementById('sidebarTab').click()"); await sleep(600);
console.log('OPEN',await evalv("JSON.stringify({state:window.__nanjing.state(),dockOpacity:getComputedStyle(document.getElementById('tourDock')).opacity,sheetTop:document.getElementById('sidebar').getBoundingClientRect().top})"));
shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
fs.writeFileSync('nanjing-3d-tour/build/shots/18_mobile_sidebar.png',Buffer.from(shot.data,'base64'));
await evalv("document.getElementById('collapseBtn').click()"); await sleep(400);
await evalv("window.__nanjing.select('fuzimiao')"); await sleep(1500);
console.log('DETAIL',await evalv("JSON.stringify({state:window.__nanjing.state(),dockOpacity:getComputedStyle(document.getElementById('tourDock')).opacity,sheetTop:document.getElementById('sidebar').getBoundingClientRect().top})"));
shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
fs.writeFileSync('nanjing-3d-tour/build/shots/19_mobile_detail.png',Buffer.from(shot.data,'base64'));
await evalv("window.__nanjing.start(0)"); await sleep(1400);
console.log('TOUR',await evalv("JSON.stringify(window.__nanjing.state())"));
shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
fs.writeFileSync('nanjing-3d-tour/build/shots/20_mobile_tour.png',Buffer.from(shot.data,'base64'));
// desktop reset screenshot
await send('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
await send('Page.navigate',{url:'http://127.0.0.1:8765/nanjing-3d-tour/index.html?v=12'});
await sleep(4000);
await evalv("window.__nanjing.snap()");
shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
fs.writeFileSync('nanjing-3d-tour/build/shots/21_desktop_final.png',Buffer.from(shot.data,'base64'));
console.log('ERRORS',events.filter(e=>e.method==='Runtime.exceptionThrown'||(e.method==='Log.entryAdded'&&e.params.entry.level==='error')).map(e=>e.params.exceptionDetails?e.params.exceptionDetails.exception.description:e.params.entry.text));
ws.close();
