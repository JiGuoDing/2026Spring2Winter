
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
await send('Page.enable'); await send('Runtime.enable'); await send('Log.enable');
await send('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
await send('Page.navigate',{url:'http://127.0.0.1:8765/nanjing-3d-tour/index.html'});
await new Promise(r=>setTimeout(r,4000));
const title=await send('Runtime.evaluate',{expression:'document.title',returnByValue:true});
const state=await send('Runtime.evaluate',{expression:'window.__nanjing ? JSON.stringify(window.__nanjing.state()) : "NO_API"',returnByValue:true});
const body=await send('Runtime.evaluate',{expression:'document.body.innerText.slice(0,200)',returnByValue:true});
console.log('TITLE',title.result.value);
console.log('STATE',state.result.value);
console.log('BODY',body.result.value);
console.log('EVENTS',JSON.stringify(events.filter(e=>e.method==='Runtime.exceptionThrown'||e.method==='Log.entryAdded').slice(0,10)));
ws.close();
