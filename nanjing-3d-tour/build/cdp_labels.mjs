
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
await send('Runtime.evaluate',{expression:"window.__nanjing.select('zhongshan'); window.__nanjing.snap();",returnByValue:true});
await new Promise(r=>setTimeout(r,2000));
const expr="JSON.stringify({state:window.__nanjing.state(),labels:[...document.querySelectorAll('.poi-label')].map(e=>{const r=e.getBoundingClientRect();return {id:e.dataset.id,hidden:e.classList.contains('is-hidden'),op:getComputedStyle(e).opacity,vis:getComputedStyle(e).visibility,x:Math.round(r.x),w:Math.round(r.width),txt:e.innerText}}).filter(x=>!x.hidden||x.op>0.05),all:[...document.querySelectorAll('.poi-label')].map(e=>({id:e.dataset.id,hidden:e.classList.contains('is-hidden'),op:getComputedStyle(e).opacity,x:Math.round(e.getBoundingClientRect().x)}))})";
const r=await send('Runtime.evaluate',{expression:expr,returnByValue:true});
console.log(r.result.value);
ws.close();
