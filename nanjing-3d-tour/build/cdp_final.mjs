
const BASE='http://127.0.0.1:9222';
const fs=await import('node:fs');
async function connect(){
  const list=await (await fetch(BASE+'/json/list')).json();
  const page=list.find(t=>t.type==='page' && t.url.includes('127.0.0.1')) || list.find(t=>t.type==='page');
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
// mobile final
events.length=0;
await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
await send('Page.navigate',{url:'http://127.0.0.1:8765/nanjing-3d-tour/index.html?v=13m'});
await sleep(4200);
const mstate=await evalv("JSON.stringify({state:window.__nanjing.state(),tab:document.getElementById('sidebarTab').getBoundingClientRect().toJSON(),dock:document.getElementById('tourDock').getBoundingClientRect().toJSON(),labels:[...document.querySelectorAll('.poi-label:not(.is-hidden)')].map(e=>e.dataset.id),map:document.getElementById('mapArea').getBoundingClientRect().toJSON()})");
console.log('MOBILE_FINAL',mstate);
let shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
fs.writeFileSync('nanjing-3d-tour/build/shots/22_mobile_final.png',Buffer.from(shot.data,'base64'));
// desktop final
await send('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
await send('Page.navigate',{url:'http://127.0.0.1:8765/nanjing-3d-tour/index.html?v=13'});
await sleep(4200);
await evalv("window.__nanjing.overview(); window.__nanjing.snap()");
await sleep(1200);
console.log('DESKTOP_FINAL',await evalv("JSON.stringify({state:window.__nanjing.state(),labels:[...document.querySelectorAll('.poi-label:not(.is-hidden)')].map(e=>e.dataset.id),cta:document.getElementById('startTourBtn').getBoundingClientRect().toJSON()})"));
shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
fs.writeFileSync('nanjing-3d-tour/build/shots/23_desktop_final.png',Buffer.from(shot.data,'base64'));
// file:// offline
const fileUrl='file:///C:/workspace/2026Spring2Winter/nanjing-3d-tour/index.html';
events.length=0;
await send('Page.navigate',{url:fileUrl});
let ready=false;
for(let i=0;i<60;i++){await sleep(250); const ok=await evalv("typeof window.__nanjing!=='undefined'"); if(ok){ready=true;break;}}
console.log('FILE_READY',ready,await evalv("document.title"));
if(ready){
  await evalv("window.__nanjing.select('zhongshan'); window.__nanjing.snap()"); await sleep(1200);
  console.log('FILE_STATE',await evalv("JSON.stringify(window.__nanjing.state())"));
  shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
  fs.writeFileSync('nanjing-3d-tour/build/shots/24_file_offline.png',Buffer.from(shot.data,'base64'));
}
console.log('FILE_ERRORS',events.filter(e=>e.method==='Runtime.exceptionThrown'||(e.method==='Log.entryAdded'&&e.params.entry.level==='error')).map(e=>e.params.exceptionDetails?e.params.exceptionDetails.exception.description:e.params.entry.text));
ws.close();
