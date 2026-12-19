
const BASE='http://127.0.0.1:9222';
async function connect(){
  const list=await (await fetch(BASE+'/json/list')).json();
  const page=list.find(t=>t.type==='page' && (t.url.includes('127.0.0.1')||t.url.startsWith('file:'))) || list.find(t=>t.type==='page');
  if(!page) throw new Error('no page: '+JSON.stringify(list.map(x=>[x.type,x.url])));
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
await send('Runtime.enable'); events.length=0;
await evalv("window.__nanjing.start(0)");
for(let i=0;i<40;i++){ await evalv("window.__nanjing.advance(8.1)"); await sleep(40); }
await sleep(500);
console.log('TOUR_END',await evalv("JSON.stringify({state:window.__nanjing.state(),toast:document.getElementById('toast').textContent,segments:document.querySelectorAll('#tourProgress .tseg.done').length,credits:document.querySelectorAll('#creditsList a').length,active:document.querySelector('.poi-label.is-active')&&document.querySelector('.poi-label.is-active').dataset.id})"));
await evalv("document.getElementById('tourPlay').click()");
await sleep(200);
console.log('RESTART',await evalv("JSON.stringify(window.__nanjing.state())"));
console.log('ERRORS',events.filter(e=>e.method==='Runtime.exceptionThrown'||(e.method==='Log.entryAdded'&&e.params.entry.level==='error')).map(e=>e.params.exceptionDetails?e.params.exceptionDetails.exception.description:e.params.entry.text));
ws.close();
