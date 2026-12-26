import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Inbox, RefreshCw, Power, X, Check, ArrowRight, ArrowUpRight, CircleCheck, CircleAlert, Clock3, CheckCheck } from "lucide-react";
import { api, type Task } from "./editor";
import "./exchange.css";

type Row = {
  id: string; stamp: string; reason: string; state: string; before?: string;
  payload: { task_id: string; room: string; actor: string; action: string; summary: string;
    status?: string; priority?: string; title?: string; verification: string[]; expected_revision?: number };
};
type Feed = { notice?: {key:string;message:string}; invalid: string[]; connected: boolean; enabled: boolean; rows: Row[] };
const labels: Record<string,string> = {pending:"승인 대기", conflict:"충돌", failed:"실패", applied:"반영 완료", rejected:"거절됨"};
const actions: Record<string,string> = {create_task:"작업 등록", update_status:"상태", update_priority:"중요도",append_note:"메모",add_verification:"검증"};
const groups = ["전체","승인 대기","처리 완료","충돌·실패"];
const group = (r:Row) => r.state==="pending"?1:["applied","rejected"].includes(r.state)?2:3;
const date = new Intl.DateTimeFormat("ko-KR",{month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false});

export function Exchange({url,items,merge,open}:{
  url:string; items:Task[]; merge:(rows:Task[])=>void; open:(task:Task)=>void;
}){
  const path=url.replace(/\/tasks$/, "/exchange");
  const dialog=useRef<HTMLDialogElement>(null);
  const list=useRef<HTMLDivElement>(null);
  const [data,set]=useState<Feed>();
  const [error,fail]=useState("");
  const [notice,notify]=useState<Row>();
  const [filter,choose]=useState(0);
  const [picked,pick]=useState<string[]>([]);
  const [busy,lock]=useState(false);
  const running=useRef(false);
  const seen=useRef<string|null>(null);
  const serial=useRef(0);
  const latest=useRef(merge);
  latest.current=merge;
  // Preserve order and membership until a deliberate navigation or refresh.
  const pinned=useRef(new Map<string,number>());
  const source=useRef<Feed | undefined>(undefined);
  function reset(){
    pinned.current.clear();
    pick([]);
    if(list.current)list.current.scrollTop=0;
  }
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
        if(head && seen.current!==null && stamp!==seen.current && !dialog.current?.open) notify(head);
        seen.current=stamp;
      }
      source.current=feed;
      const stable=dialog.current?.open && !force;
      if(force)reset();
      set(old=>{
        if(!old || !stable)return feed;
        const incoming=new Map(feed.rows.map(r=>[r.id,r]));
        const rows=old.rows.map(r=>{
          const next=incoming.get(r.id);
          incoming.delete(r.id);
          return next??r;
        });
        return {...feed,rows:rows.concat([...incoming.values()])};
      });
    }catch(e){fail(String(e))}
  }
  useEffect(()=>{
    void poll();
    const timer=setInterval(()=>{if(!running.current)void poll()},1200);
    return ()=>{clearInterval(timer);serial.current++};
  },[path]);
  async function send(action:string,row?:Row,ids?:string[]){
    if(running.current)return;
    running.current=true;lock(true);serial.current++;fail("");
    const task=items.find(t=>t.id===row?.payload.task_id);
    try{
      await api(path,"POST",{action,request_id:row?.id,request_ids:ids,revision:action==="retry"?task?.revision:undefined});
      pick(old=>old.filter(id=>id!==row?.id&&!ids?.includes(id)));
    }catch(e){fail(String(e))}
    finally{
      await poll(action==="refresh");
      running.current=false;lock(false);
    }
  }
  function show(){
    reset();choose(0);notify(undefined);
    set(source.current);dialog.current?.showModal();
  }
  function jump(row:Row){
    const t=items.find(t=>t.id===row.payload.task_id);
    if(!t || row.state!=="applied" && !dialog.current?.open){show();return}
    dialog.current?.close();notify(undefined);open(t);
  }
  const rows=data?.rows??[];
  const counts=groups.map((_,i)=>rows.filter(r=>!i||group(r)===i).length);
  const [dismissed, dismiss] = useState(() => localStorage["seen-invalid:" + path] || "");
  const alert = data?.notice && data.notice.key !== dismissed ? data.notice : null;
  const count=counts[1]+counts[3]+(data?.invalid.length||0)+Number(!!alert);
  const visible=rows.filter(r=>!filter||group(r)===filter||pinned.current.get(r.id)===filter);
  const pending=visible.filter(r=>group(r)===1);
  const selected=pending.filter(r=>picked.includes(r.id)).map(r=>r.id);
  const disabled=busy||!data?.enabled;
  const all=selected.length>0 && selected.length===Math.min(100,pending.length);
  useEffect(()=>{
    if(dialog.current?.open && filter)
      for(const r of rows) if(group(r)===filter)pinned.current.set(r.id,filter);
  },[data,filter]);
  return <>
    <button className="exTrigger" onClick={show}><Inbox/>Codex{count>0&&<span>{count}</span>}</button>
    {createPortal(<>
      {notice && <div className="changeNotice" role="status">
        <button onClick={()=>jump(notice)}><Inbox/>{notice.payload.room} · {actions[notice.payload.action]} {labels[notice.state]}<ArrowUpRight/></button>
        <button aria-label="알림 닫기" onClick={()=>notify(undefined)}><X/></button></div>}
      <dialog ref={dialog} className="exchangeBox" aria-label="Codex 요청함">
        <div className="exHead">
          <strong><Inbox/>Codex 요청함</strong>
          <button disabled={!data?.connected||busy} onClick={()=>send(data?.enabled?"disable":"enable")}><Power/>{data?.enabled?"연동 끄기":"연동 켜기"}</button>
          <button disabled={disabled} onClick={()=>send("refresh")}><RefreshCw/>새로고침</button>
          <button aria-label="닫기" onClick={()=>dialog.current?.close()}><X/></button>
        </div>
        {!data?.enabled&&<div className="exAlert">{data?.connected?"폴더 쓰기 권한이 있으면 진행·검토·메모·검증 요청을 보낼 수 있습니다. 신뢰하는 폴더만 연결하세요.":"동기화 설정에서 프로젝트 폴더를 먼저 연결하세요."}</div>}
        <div className="exFilters">{groups.map((name,i)=>
          <button key={name} aria-pressed={i===filter} onClick={()=>{reset();choose(i)}}>{name}<b>{counts[i]}</b></button>)}</div>
        <div className="exBulk">
          <button disabled={disabled||!pending.length} onClick={()=>pick(all?[]:pending.slice(0,100).map(r=>r.id))}>
            <CheckCheck/>{all?"선택 해제":pending.length>100?"상위 100건 선택":"대기 전체 선택"}</button>
          <span>{selected.length}건 선택 · 최대 100건</span>
          <button disabled={disabled||!selected.length} onClick={()=>send("reject",undefined,selected)}><X/>일괄 거절</button>
          <button className="exYes" disabled={disabled||!selected.length} onClick={()=>send("approve",undefined,selected)}><Check/>일괄 승인</button>
        </div>
        {error&&<div className="exAlert" role="alert">{error}</div>}
        <div className="exList" ref={list}>
          {alert && <div className="exAlert">{alert.message} <button onClick={()=>dismiss(localStorage["seen-invalid:" + path] = alert.key)}>확인</button></div>}
          {data?.invalid.map((v,i)=><div className="exAlert" key={i}>연동 오류 · {v}</div>)}
          {!visible.length&&<div className="exEmpty">표시할 요청이 없습니다.</div>}
          {visible.map(row=>{
            const q=row.payload,t=items.find(t=>t.id===q.task_id);
            const title=q.title||t?.title||q.task_id;
            const before=row.before??(q.status?t?.status:t?.priority);
            const details=[q.summary,...q.verification].filter(Boolean).join("\n");
            const waiting=group(row)===1, done=group(row)===2;
            const Mark=waiting?Clock3:done?CircleCheck:CircleAlert;
            return <article key={row.id} data-state={row.state} className={selected.includes(row.id)?"exPicked":""}>
              <input aria-label={title+" 선택"} type="checkbox" checked={selected.includes(row.id)}
                disabled={disabled||!waiting||selected.length>=100&&!selected.includes(row.id)}
                onChange={e=>pick(e.target.checked?[...selected,row.id]:selected.filter(id=>id!==row.id))}/>
              <div className="exInfo">
                <div className="exTitle">
                  <span className="exBadge"><Mark/>{labels[row.state]}</span>
                  {t&&(q.action!=="create_task"||row.state==="applied")?<button onClick={()=>jump(row)} title={title}><span>{t.code}　{title}</span><ArrowUpRight/></button>:<strong title={title}>{title}</strong>}
                </div>
                <div className="exDiff"><b>{actions[q.action]}</b>
                  {(q.status||q.priority)&&<>{before||"—"}<ArrowRight/><strong>{q.status||q.priority}</strong></>}
                  {q.action==="create_task"&&"신규 후보"}
                  {(!waiting&&!done)&&<span title={row.reason}>{row.reason}</span>}
                </div>
                <div className="exMeta" title={row.reason}>{q.actor} · {q.room}　{date.format(new Date(row.stamp))}{q.expected_revision&&"　v"+q.expected_revision}</div>
                {details&&<div className="exDetails">{details}</div>}
              </div>
              <div className="exOps">{done?<span><Mark/>{row.state==="applied"?"처리 완료":"거절 완료"}</span>:<>
                <button disabled={disabled} onClick={()=>send("reject",row)}><X/>거절</button>
                <button className="exYes" disabled={disabled} onClick={()=>send(waiting?"approve":"retry",row)}>{waiting?<Check/>:<RefreshCw/>}{waiting?"승인":"재처리"}</button>
              </>}</div>
            </article>
          })}
        </div>
      </dialog>
    </>,document.body)}
  </>
}
