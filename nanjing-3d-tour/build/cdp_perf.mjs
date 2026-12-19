
const BASE='http://127.0.0.1:9222';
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
const fpsExpr = "(async()=>{let n=0;const t0=performance.now();await new Promise(res=>{function f(){n++; if(performance.now()-t0<2000){requestAnimationFrame(f);} else res();}requestAnimationFrame(f);});return +(n/((performance.now()-t0)/1000)).toFixed(1);})()";
async function evalv(expr){const r=await send('Runtime.evaluate',{expression:expr,returnByValue:true,awaitPromise:true});return r.result.value;}
await evalv("window.__nanjing.overview(); window.__nanjing.snap();");
let base=await evalv(fpsExpr); console.log('base',base);
await evalv("document.querySelectorAll('.glass,.sidebar,.credits-btn,.sidebar-tab,.sidebar-tab,.poi-label').forEach(el=>{el.style.backdropFilter='none';el.style.webkitBackdropFilter='none'})");
let noblur=await evalv(fpsExpr); console.log('noblur',noblur);
await evalv("document.getElementById('gl').style.display='none'");
let nocanvas=await evalv(fpsExpr); console.log('nocanvas',nocanvas);
await evalv("document.getElementById('gl').style.display='block'; document.getElementById('mapArea').style.width='720px'; document.getElementById('gl').style.width='720px'");
let half=await evalv(fpsExpr); console.log('halfwidth',half);
ws.close();
