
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
await send('Page.enable'); await send('Runtime.enable'); await send('Log.enable');
await send('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
await send('Page.reload',{ignoreCache:true});
await new Promise(r=>setTimeout(r,4500));
const state=await send('Runtime.evaluate',{expression:'window.__nanjing ? JSON.stringify(window.__nanjing.state()) : "NO_API"',returnByValue:true});
const info=await send('Runtime.evaluate',{expression:'JSON.stringify({canvas:[gl.width,gl.height],labels:document.querySelectorAll(".poi-label").length,areas:document.querySelectorAll(".area-label").length,sidebar:!document.body.classList.contains("side-collapsed"),detail:document.getElementById("detailView").style.display,loading:document.getElementById("loading").className,photo:document.getElementById("detailPhoto").naturalWidth})',returnByValue:true});
const shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
fs.mkdirSync('nanjing-3d-tour/build/shots',{recursive:true});
fs.writeFileSync('nanjing-3d-tour/build/shots/01_overview.png',Buffer.from(shot.data,'base64'));
console.log('STATE',state.result.value);
console.log('INFO',info.result.value);
const errs=events.filter(e=>e.method==='Runtime.exceptionThrown'||(e.method==='Log.entryAdded'&&e.params.entry.level==='error')).map(e=>e.params.exceptionDetails?e.params.exceptionDetails.exception.description:e.params.entry.text);
console.log('ERRORS',JSON.stringify(errs));
ws.close();
