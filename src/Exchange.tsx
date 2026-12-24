import { useEffect, useRef, useState } from "react";
import { api, type Task } from "./editor";
import "./exchange.css";

type Row = {
  id:string; stamp:string; reason:string; state:string;
  payload:{task_id:string; room:string; actor:string; action:string; summary:string;
    status?:string; priority?:string; title?:string; verification:string[]; expected_revision?:number};
};
type Feed = { invalid:string[]; connected:boolean; enabled:boolean; rows:Row[] };
const labels:Record<string,string> = {pending:"승인 대기", conflict:"충돌", failed:"실패", applied:"반영", rejected:"거절"};
const actions:Record<string,string> = {create_task:"작업 등록", update_status:"상태", update_priority:"중요도",append_note:"메모",add_verification:"검증"};

export function Exchange({url,items,merge,open}:{
  url:string; items:Task[]; merge:(rows:Task[])=>void; open:(task:Task)=>void;
}){
  const path=url.replace(/\/tasks$/, "/exchange");
  const dialog=useRef<HTMLDialogElement>(null);
  const [data,set]=useState<Feed>();
  const [error,fail]=useState("");
  const [notice,notify]=useState<Row>();
  const seen=useRef<string|null>(null);
  const serial=useRef(0);
  const latest=useRef(merge);
  latest.current=merge;
  async function poll(force=false){
    const id=++serial.current;
    try{
      const feed=await api<Feed>(path);
      if(id!==serial.current)return;
      const head=feed.rows[0], stamp=head?.stamp||"";
      if(force || stamp!==seen.current){
        const rows=await api<Task[]>(url);
        if(id!==serial.current)return;
        latest.current(rows);
        if(head && seen.current!==null && stamp!==seen.current) notify(head);
        seen.current=stamp;
      }
      set(old=>JSON.stringify(old)===JSON.stringify(feed)?old:feed);
    }catch(e){fail(String(e))}
  }
  useEffect(()=>{
    void poll();
    const timer=setInterval(()=>void poll(),1200);
    return ()=>{clearInterval(timer);serial.current++};
  },[path]);
  async function send(action:string,row?:Row){
    fail("");
    const task=items.find(t=>t.id===row?.payload.task_id);
    try{
      await api(path,"POST",{action,request_id:row?.id,revision:action==="retry"?task?.revision:undefined});
      await poll(true);
    }catch(e){fail(String(e));void poll(true)}
  }
  const count=(data?.rows.filter(r=>["pending","conflict","failed"].includes(r.state)).length||0)+(data?.invalid.length||0);
  function jump(row:Row){
    const t=items.find(t=>t.id===row.payload.task_id);
    if(!t || row.state!=="applied" && !dialog.current?.open){dialog.current?.showModal();return}
    dialog.current?.close();notify(undefined);open(t);
  }
  return <>
    <button className="ctxTrigger" onClick={()=>dialog.current?.showModal()}>Codex{count?" · "+count:""}</button>
    {notice && !dialog.current?.open && <div className="changeNotice" role="status">
      <button onClick={()=>jump(notice)}>{notice.payload.room} · {actions[notice.payload.action]} {labels[notice.state]} · {notice.reason}</button>
      <button onClick={()=>notify(undefined)}>닫기</button></div>}
    <dialog ref={dialog} className="exchangeBox">
      <header><strong>Codex · 프로젝트 연동</strong><button onClick={()=>dialog.current?.close()}>닫기</button></header>
      {!data?.connected ? <p>동기화 설정에서 AI 열람 폴더를 먼저 연결하세요.</p> :
        <><p>이 폴더에 쓸 수 있는 작업방의 진행·검토·메모·검증을 자동 반영합니다. 신뢰하는 폴더만 연결하세요.</p>
        <button onClick={()=>send(data.enabled?"disable":"enable")}>{data.enabled?"연동 끄기":"연동 켜기"}</button>
        <button disabled={!data.enabled} onClick={()=>send("refresh")}>새로고침</button></>}
      {data?.invalid.map((v,i)=><p key={i}>연동 오류 · {v} — conflicts 원본을 수정해 새 UUID로 제출하세요.</p>)}
      {error&&<p role="alert">{error}</p>}
      {data?.rows.map(row=>{
        const q=row.payload,t=items.find(t=>t.id===q.task_id);
        return <article key={row.id}>
          <strong>{labels[row.state]} · {actions[q.action]} {q.status||q.priority||q.title}</strong>
          {t&&<button onClick={()=>jump(row)}>{t.code} {t.title}</button>}
          <p>{q.actor} / {q.room} · {new Date(row.stamp).toLocaleString()} · {row.reason}</p>
          <p>{[q.summary,...q.verification].filter(Boolean).join("\n")}</p>
          {data.enabled&&["pending","failed","conflict"].includes(row.state)&&<>
            {t&&<p>요청 v{q.expected_revision} / 현재 v{t.revision} · {t.status} · {t.priority}</p>}
            {row.state==="pending"?<button onClick={()=>send("approve",row)}>승인</button>:
              <button onClick={()=>send("retry",row)}>현재 버전으로 재처리</button>}
            <button onClick={()=>send("reject",row)}>거절</button></>}
        </article>
      })}
    </dialog>
  </>
}
