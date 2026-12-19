
const BASE='http://127.0.0.1:9222';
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
await send('Runtime.enable'); events.length=0;
await evalv("window.__nanjing.pause(); window.__nanjing.overview(); window.__nanjing.snap()");
const list=JSON.parse(await evalv("JSON.stringify(window.__nanjing.list)"));
const kmLon=111.32*Math.cos(32.04*Math.PI/180);
const mapW=(119.00-118.60)*kmLon, mapH=(32.20-31.88)*111.32;
const rows=[];
for(let i=0;i<18;i++){
  await evalv("window.__nanjing.goto("+i+"); window.__nanjing.snap()");
  await sleep(1000);
  const st=JSON.parse(await evalv("JSON.stringify(window.__nanjing.state())"));
  const dl=JSON.parse(await evalv("JSON.stringify({name:document.getElementById('detailName').textContent,photoW:document.getElementById('detailPhoto').naturalWidth,src:document.getElementById('detailPhoto').src.slice(0,22),active:document.querySelector('.poi-label.is-active')?document.querySelector('.poi-label.is-active').dataset.id:null,hidden:document.querySelector('.poi-label.is-active')?document.querySelector('.poi-label.is-active').classList.contains('is-hidden'):null})"));
  const p=list[i]; const ex=(p.lon-118.60)*kmLon-mapW/2, ez=-(p.lat-31.88)*111.32+mapH/2;
  const pin=st.activePinPosition?st.activePinPosition.map(Number):null;
  const okPin=pin&&Math.abs(pin[0]-ex)<0.06&&Math.abs(pin[1]-ez)<0.06;
  const okHl=st.highlight&&Number(st.highlight.haloOpacity)>0.5&&Number(st.highlight.gemEmissive)>0.9;
  const okPhoto=dl.photoW>=900&&dl.src==='data:image/jpeg;base64';
  const okActive=dl.active===p.id&&dl.hidden===false;
  const okName=dl.name===p.name;
  rows.push({i,id:p.id,okPin,okHl,okPhoto,okActive,okName,pin,expected:[+ex.toFixed(2),+ez.toFixed(2)]});
}
console.log(JSON.stringify({all:rows.every(r=>r.okPin&&r.okHl&&r.okPhoto&&r.okActive&&r.okName),rows,errors:events.filter(e=>e.method==='Runtime.exceptionThrown'||(e.method==='Log.entryAdded'&&e.params.entry.level==='error')).map(e=>e.params.exceptionDetails?e.params.exceptionDetails.exception.description:e.params.entry.text)},null,1));
ws.close();
