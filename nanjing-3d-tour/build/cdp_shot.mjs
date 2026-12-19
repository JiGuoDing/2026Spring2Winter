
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
events.length=0;
await send('Page.navigate',{url:'http://127.0.0.1:8765/nanjing-3d-tour/index.html?v=3'});
await new Promise(r=>setTimeout(r,5000));
const state=await send('Runtime.evaluate',{expression:'JSON.stringify(window.__nanjing ? window.__nanjing.state() : null)',returnByValue:true});
const expr = "JSON.stringify((()=>{" +
 "const area=document.getElementById('mapArea').getBoundingClientRect();" +
 "const side=document.getElementById('sidebar').getBoundingClientRect();" +
 "const cv=document.getElementById('gl');" +
 "const labels=[...document.querySelectorAll('.poi-label')].map(e=>{const r=e.getBoundingClientRect();return {id:e.dataset.id,x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),vis:getComputedStyle(e).visibility,op:getComputedStyle(e).opacity}});" +
 "let overlaps=0,pairs=[];" +
 "for(let i=0;i<labels.length;i++)for(let j=i+1;j<labels.length;j++){const a=labels[i],b=labels[j];if(a.x<b.x+b.w&&a.x+a.w>b.x&&a.y<b.y+b.h&&a.y+a.h>b.y){overlaps++;pairs.push([a.id,b.id]);}}" +
 "return {area:[area.width,area.height,area.x],side:[side.x,side.width],canvas:[cv.width,cv.height,cv.clientWidth,cv.clientHeight],labels,overlaps,pairs,leaders:document.querySelectorAll('#leaderLayer line').length};" +
 "})())";
const info=await send('Runtime.evaluate',{expression:expr,returnByValue:true});
const shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true});
fs.writeFileSync('nanjing-3d-tour/build/shots/02_overview.png',Buffer.from(shot.data,'base64'));
console.log('STATE',state.result.value);
console.log('INFO',info.result.value);
const errs=events.filter(e=>e.method==='Runtime.exceptionThrown'||(e.method==='Log.entryAdded'&&e.params.entry.level==='error')).map(e=>e.params.exceptionDetails?e.params.exceptionDetails.exception.description:e.params.entry.text);
console.log('ERRORS',JSON.stringify(errs));
ws.close();
