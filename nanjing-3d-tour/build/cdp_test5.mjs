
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
await send('Page.enable'); await send('Runtime.enable'); await send('Log.enable');
await send('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
events.length=0;
await send('Page.navigate',{url:'http://127.0.0.1:8765/nanjing-3d-tour/index.html?v=5'});
await new Promise(r=>setTimeout(r,5000));
const state=await send('Runtime.evaluate',{expression:'JSON.stringify(window.__nanjing ? window.__nanjing.state() : null)',returnByValue:true});
const info=await send('Runtime.evaluate',{expression:"JSON.stringify({index:document.querySelectorAll('#ovIndex .stop-chip').length,shown:[...document.querySelectorAll('.poi-label:not(.is-hidden)')].map(e=>e.dataset.id),photo:document.getElementById('detailPhoto').naturalWidth})",returnByValue:true});
let shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
fs.writeFileSync('nanjing-3d-tour/build/shots/05_overview.png',Buffer.from(shot.data,'base64'));
await send('Runtime.evaluate',{expression:"window.__nanjing.select('zhongshan'); window.__nanjing.snap();",returnByValue:true});
await new Promise(r=>setTimeout(r,900));
const state2=await send('Runtime.evaluate',{expression:'JSON.stringify(window.__nanjing.state())',returnByValue:true});
const labels2=await send('Runtime.evaluate',{expression:"JSON.stringify([...document.querySelectorAll('.poi-label:not(.is-hidden)')].map(e=>e.dataset.id))",returnByValue:true});
shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
fs.writeFileSync('nanjing-3d-tour/build/shots/06_zhongshan.png',Buffer.from(shot.data,'base64'));
console.log('STATE',state.result.value);
console.log('INFO',info.result.value);
console.log('STATE2',state2.result.value);
console.log('LABELS2',labels2.result.value);
const errs=events.filter(e=>e.method==='Runtime.exceptionThrown'||(e.method==='Log.entryAdded'&&e.params.entry.level==='error')).map(e=>e.params.exceptionDetails?e.params.exceptionDetails.exception.description:e.params.entry.text);
console.log('ERRORS',JSON.stringify(errs));
ws.close();
