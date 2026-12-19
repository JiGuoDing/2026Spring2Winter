
const BASE='http://127.0.0.1:9222';
const fs=await import('node:fs');
async function connect(){
  const list=await (await fetch(BASE+'/json/list')).json();
  const page=list.find(t=>t.type==='page' && t.url.includes('127.0.0.1'));
  const ws=new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res,rej)=>{ws.onopen=res;ws.onerror=rej;});
  let id=0; const pending=new Map();
  ws.onmessage=ev=>{const m=JSON.parse(ev.data); if(m.id&&pending.has(m.id)){const p=pending.get(m.id);pending.delete(m.id); if(m.error)p.rej(new Error(JSON.stringify(m.error))); else p.res(m.result);}};
  const send=(method,params={})=>new Promise((res,rej)=>{const mid=++id;pending.set(mid,{res,rej});ws.send(JSON.stringify({id:mid,method,params}));});
  return {ws,send};
}
const {ws,send}=await connect();
await send('Runtime.enable');
await send('Runtime.evaluate',{expression:"window.__nanjing.overview(); window.__nanjing.snap();",returnByValue:true});
const expr = "(async()=>{let n=0;const t0=performance.now();await new Promise(res=>{function f(){n++; if(performance.now()-t0<3000){requestAnimationFrame(f);} else res();}requestAnimationFrame(f);});const t1=performance.now();return JSON.stringify({frames:n,ms:Math.round(t1-t0),fps:+(n/((t1-t0)/1000)).toFixed(1),vis:document.visibilityState,state:window.__nanjing.state()});})()";
const r=await send('Runtime.evaluate',{expression:expr,returnByValue:true,awaitPromise:true});
console.log(r.result.value);
ws.close();
