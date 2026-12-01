"use strict";
const el = id => document.getElementById(id);
const params = new URLSearchParams(location.hash.slice(1));
let room = params.get("room"), token = params.get("key"), state, busy = false, recorder;
let speaker, autoPlaying = false, lastAttempt = 0;
const statusText = {pending:"等待本人确认",ready:"等待来电端播放",playing:"正在播放，尚无完成回报",
  superseded:"来电方已更正 · 未播报",
  played:"已播报（来电端确认）",unknown:"播放结果未知",unconfirmed:"结束时未确认",not_played:"未播放"};
const link = (id,key) => location.origin + "/#" + new URLSearchParams({room:id,key});
async function request(path, body) {
  const response = await fetch(path,{method:"POST", headers:{"Content-Type":"application/json",Authorization:"Bearer "+(token||"")},body:JSON.stringify(body)});
  const data = await response.json();
  if (!response.ok) throw Error(data.error || "请求失败");
  return data;
}
const act = (name, data={}) => request("/api/"+room+"/"+name,data);
function bind(id,fn) {
  el(id).onclick = async () => {
    if (busy) return;
    busy=true; el("error").textContent="";
    try {await fn();} catch(e){el("error").textContent=e.message;}
    finally {busy=false;if(room) await refresh();}
  };
}
el("grant").onchange=()=>el("create").disabled=!el("grant").checked;
bind("create",async()=>{
  const keys=await request("/api/new",{});
  room=keys.room; token=keys.owner;
  sessionStorage.setItem("invite:"+room,link(room,keys.caller));
  history.replaceState(null,"",link(room,token));
});
bind("copy",async()=>{await navigator.clipboard.writeText(el("callerLink").href);el("copy").textContent="已复制";});
document.querySelectorAll(".sample").forEach(b=>b.onclick=()=>{el("words").value=b.dataset.text;});
bind("say",async()=>{
  const last=state.turns.at(-1);
  const replaces=last?.status==="pending"?last.id:null;
  // A caller gesture unlocks the speaker for later owner-approved replies.
  try {
    speaker ||= new AudioContext();
    await speaker.resume();
  } catch { /* The listen button remains available. */ }
  await act("say",{text:el("words").value,replaces,nonce:Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-")});
  el("words").value="";
});
let displayedCard;
function bindCard(turn){
  if(displayedCard===turn.id)return;
  displayedCard=turn.id;
  for(const choice of ["keep","once"]){
    const old=el(choice);
    old.replaceWith(old.cloneNode(true));
    bind(choice,()=>act("choose",{id:turn.id,choice}));
  }
}
bind("end",async()=>{if(recorder?.state==="recording") recorder.stop();await act("end");});
// The explicit playback gesture also works on phones that block autoplay.
bind("listen",async()=>{
  const turn=state.turns.at(-1);
  const audio=new Audio("/audio/"+turn.code+".wav");
  await act("claim",{id:turn.id});
  const finished=new Promise(resolve=>{
    const timer=setTimeout(()=>{audio.pause();resolve(false);},15000);
    const done=ok=>{clearTimeout(timer);resolve(ok);};
    audio.onended=()=>done(true);audio.onerror=()=>done(false);
    audio.play().catch(()=>done(false));
  });
  await act(await finished?"played":"failed",{id:turn.id});
});
async function autoPlay(turn){
  if(autoPlaying||lastAttempt===turn.id||speaker?.state!=="running")return;
  autoPlaying=true;lastAttempt=turn.id;
  let claimed=false;
  try {
    const response=await fetch("/audio/"+turn.code+".wav");
    if(!response.ok)throw Error("音频加载失败");
    const buffer=await speaker.decodeAudioData(await response.arrayBuffer());
    await act("claim",{id:turn.id});claimed=true;
    const sound=speaker.createBufferSource();sound.buffer=buffer;sound.connect(speaker.destination);
    const finished=new Promise(resolve=>{sound.onended=resolve;});
    sound.start();await finished;
    await act("played",{id:turn.id});
  }catch(e){
    if(claimed)await act("failed",{id:turn.id}).catch(()=>{});
    else el("error").textContent="若未听到答复，请点播放按钮。";
  }finally{autoPlaying=false;await refresh();}
}
bind("mic",async()=>{
  if(recorder?.state==="recording"){recorder.stop();return;}
  const stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1}});
  const parts=[];
  try {recorder=new MediaRecorder(stream);} catch(e){stream.getTracks().forEach(t=>t.stop());throw e;}
  const current=recorder;
  current.ondataavailable=e=>parts.push(e.data);
  const timer=setTimeout(()=>{if(current.state==="recording")current.stop();},12000);
  current.onstop=async()=>{
    clearTimeout(timer);stream.getTracks().forEach(t=>t.stop());el("mic").disabled=true;
    try {
      const bytes=new Uint8Array(await new Blob(parts).arrayBuffer());
      let binary="";for(const byte of bytes) binary+=String.fromCharCode(byte);
      const result=await act("recognize",{audio:btoa(binary)});
      el("words").value=result.text;
    }catch(e){el("error").textContent=e.message;}
    finally{el("mic").textContent="录音并云端转写";el("mic").disabled=false;}
  };
  current.start();el("mic").textContent="结束录音";
});
function render(){
  const owner=state.role==="owner", ended=state.ended, last=state.turns.at(-1);
  el("home").hidden=true;el("room").hidden=false;
  el("heading").textContent=ended?"本次通话回执":owner?"机主确认页":"配送来电端";
  el("end").hidden=ended;
  const invite=sessionStorage.getItem("invite:"+room);
  el("invite").hidden=ended||!owner||!invite;if(invite)el("callerLink").href=invite;
  el("caller").hidden=ended||owner;
  el("card").hidden=ended||!owner||last?.status!=="pending";
  if(!el("card").hidden){
    bindCard(last);
    el("place").textContent=last.place||"三号门门口";
    el("cardTitle").textContent=last.replaces?"地点已更正，请重新确认":"投递地点待确认";
  }
  el("quote").textContent=last?.text||"";
  el("listen").hidden=ended||owner||last?.status!=="ready";
  if(!ended&&!owner&&last?.status==="ready"&&speaker?.state==="running"&&lastAttempt!==last.id){
    el("listen").hidden=true;void autoPlay(last);
  }
  el("say").disabled=["ready","playing"].includes(last?.status);
  el("say").textContent=last?.status==="pending"?"发送更正":"发送原话";
  el("mic").hidden=!state.speech||!navigator.mediaDevices||!window.MediaRecorder;
  el("speechHint").textContent=el("mic").hidden?"当前使用文字输入，固定答语可播放。":"录音会送华为云转写；核对文字后再发送。";
  el("wait").textContent=ended?"通话已结束。包裹是否送达仍待核实。":last?statusText[last.status]:"等待第一句来电。";
  el("historyTitle").textContent=ended?"逐轮回执":"通话记录";
  el("history").replaceChildren(...state.turns.map(turn=>{
    const row=document.createElement("article");row.dataset.status=turn.status;
    const basis=turn.status==="superseded"?"第 "+turn.replaced_by+" 轮已取代本请求":turn.basis;
    for(const [tag,text] of [["strong","第 "+turn.id+" 轮　"+turn.text],["p",basis],
      ["p",(turn.status==="played"?"已播内容：":"拟播内容：")+(turn.reply||"尚无答复")],
      ["small",statusText[turn.status]]]){
      const line=document.createElement(tag);line.textContent=text;row.append(line);
    }
    return row;
  }));
}
let refreshId=0;
async function refresh(){
  const id=++refreshId;
  try{const next=await act("state");if(id===refreshId){state=next;render();}}
  catch(e){el("error").textContent=e.message;}
}
if(room&&token)refresh();
setInterval(()=>{if(room&&!busy&&!state?.ended)refresh();},650);
