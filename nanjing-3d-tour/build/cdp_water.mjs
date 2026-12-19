
const BASE='http://127.0.0.1:9222';
const fs=await import('node:fs');
async function connect(){
  const list=await (await fetch(BASE+'/json/list')).json();
  const page=list.find(t=>t.type==='page' && (t.url.includes('127.0.0.1')||t.url.startsWith('file:'))) || list.find(t=>t.type==='page');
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
await send('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
events.length=0;
await send('Page.navigate',{url:'http://127.0.0.1:8765/nanjing-3d-tour/index.html?v=14'});
await sleep(4000);
await evalv("window.__nanjing.snap()"); await sleep(800);
let shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
fs.writeFileSync('nanjing-3d-tour/build/shots/25_overview_water.png',Buffer.from(shot.data,'base64'));
await evalv("window.__nanjing.select('xuanwu'); window.__nanjing.snap()"); await sleep(1500);
shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
fs.writeFileSync('nanjing-3d-tour/build/shots/26_xuanwu_water.png',Buffer.from(shot.data,'base64'));
console.log('STATE',await evalv("JSON.stringify(window.__nanjing.state())"));
console.log('ERRORS',events.filter(e=>e.method==='Runtime.exceptionThrown'||(e.method==='Log.entryAdded'&&e.params.entry.level==='error')).map(e=>e.params.exceptionDetails?e.params.exceptionDetails.exception.description:e.params.entry.text));
ws.close();
