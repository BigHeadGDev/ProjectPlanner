import { useRef, useState } from "react";
import { api, type Task } from "./editor";
import type { Category } from "./Roadmap";

export function LongText({label,value,change,rows=4}:{label:string;value:string;change:(v:string)=>void;rows?:number}){
  const modal=useRef<HTMLDialogElement>(null)
  const [text,set]=useState("")
  const [message,note]=useState("")
  function cancel(){if(text===value||confirm("확대 편집 내용을 버릴까요?")) {set(value);modal.current?.close()}}
  return <div className="longField">
    <div className="bar">{label}<button onClick={()=>{set(value);note("");modal.current?.showModal();modal.current?.querySelector("textarea")?.focus()}}>확대 편집</button></div>
    <textarea aria-label={label} rows={rows} value={value} onChange={e=>change(e.target.value)}/>
    <dialog data-applying={text!==value&&modal.current?.open} ref={modal} className="zoomText" onCancel={e=>{e.preventDefault();cancel()}}>
      <div className="bar"><strong>{label}</strong>{Array.from(text).length}자</div>
      <textarea aria-label={label+" 확대"} value={text} onChange={e=>set(e.target.value)}/>
      <div className="actions">{message}<button onClick={async()=>{try{await navigator.clipboard.writeText(text);note("복사 완료")}catch{note("직접 선택하여 복사하세요")}}}>전체 복사</button>
      <button onClick={cancel}>취소</button><button className="primary" onClick={()=>{if(text!==value)change(text);modal.current?.close()}}>적용</button></div>
    </dialog>
  </div>
}

export function Links({tasks,groups,ids,change}:{tasks:Task[];groups:Category[];ids:string[];change:(ids:string[])=>void}){
 const [input,type]=useState("")
 const [query,search]=useState("")
 const [errors,warn]=useState("")
 const all=new Map(tasks.map(t=>[t.id,t]))
 function add(keys:string[]){change(Array.from(new Set([...ids,...keys])))}
 function remove(keys:string[]){change(ids.filter(k=>!keys.includes(k)))}
 function bulk(){
   const keys:string[]=[],bad:string[]=[]
   const tokens=input.trim().split(/[,\s]+/).filter(Boolean)
   const compound=tasks.filter(t=>/[,\s]/.test(t.code)&&input.includes(t.code))
   if(compound.length){warn("구분자가 있는 ID는 검색에서 직접 선택하세요 · "+compound.map(t=>t.code).join(", "));return}
   for(const code of new Set(tokens)){
     const matches=tasks.filter(t=>t.code===code)
     if(matches.length===1) keys.push(matches[0].id)
     else bad.push(code+(matches.length?" (중복)":" (없음)"))
   }
   if(keys.length)add(keys)
   warn(bad.join(", "));if(!bad.length)type("")
 }
 const sections=[...groups,{id:"",name:"미분류"}].map(g=>({...g,rows:tasks.filter(t=>
 (g.id?t.category_id===g.id:!groups.some(c=>c.id===t.category_id)) &&
 [t.code,t.title,g.name].join(" ").toLowerCase().includes(query.trim().toLowerCase())
 ).sort((a,b)=>a.position-b.position)})).filter(g=>g.rows.length)
 return <div className="linkBox">
   <div className="bar"><strong>연결 작업 · {ids.length}개</strong><button disabled={!ids.length} onClick={()=>change([])}>전체 해제</button></div>
   <div className="tags">{ids.map(id=><button key={id} title={all.get(id)?.title} onClick={()=>remove([id])}>{all.get(id)?.code||id} ×</button>)}</div>
   <div className="ctxRow"><textarea rows={1} aria-label="작업 ID" placeholder="작업 ID · 쉼표, 공백, 줄바꿈" value={input} onChange={e=>{type(e.target.value);warn("")}}/><button onClick={bulk}>일괄 추가</button></div>
   {errors&&<p role="alert">{errors}</p>}
   <input type="search" aria-label="작업 검색" placeholder="ID · 제목 · 카테고리 검색" value={query} onChange={e=>search(e.target.value)}
    onKeyDown={e=>{if(e.key==="ArrowDown"||e.key==="Enter"){e.preventDefault();e.currentTarget.parentElement?.querySelector<HTMLInputElement>(".linkResults input")?.focus()}}}/>
   <div className="linkResults" tabIndex={0} onKeyDown={e=>{
     const list=Array.from(e.currentTarget.querySelectorAll<HTMLInputElement>("details[open] input"))
     const i=list.indexOf(e.target as HTMLInputElement)
     if(i<0)return
     if(e.key==="Enter"){e.preventDefault();list[i].click()}
     if(["ArrowDown","ArrowUp"].includes(e.key)){e.preventDefault();list[i+(e.key==="ArrowDown"?1:-1)]?.focus()}
   }}>
   {!sections.length&&<p>검색 결과 없음</p>}
   {sections.map((g,i)=>{
     const keys=g.rows.map(t=>t.id)
     return <details key={g.id+!!query} open={!!query||i===0}>
       <summary>{g.name} · {keys.filter(k=>ids.includes(k)).length}/{keys.length}</summary>
       <button onClick={()=>add(keys)}>{query?"검색 결과":"분류 전체"} 선택</button>
       <button onClick={()=>remove(keys)}>{query?"검색 결과":"분류 전체"} 해제</button>
       {g.rows.map(t=><label key={t.id}><input type="checkbox" checked={ids.includes(t.id)} onChange={e=>e.target.checked?add([t.id]):remove([t.id])}/>{t.code} · {t.title} {t.deleted_at?"(휴지통)":t.archived_at?"(보관)":""}<small>{g.name}</small></label>)}
     </details>
   })}
   </div>
 </div>
}

type Preview={token:string;items:{key:string;title:string;issues:string[];status:string;changes:{field:string;label:string;before:string|string[];after:string|string[];error:string}[]}[]}
export function Exchange({project,rows,run,reload,notify}:{project:string;rows:{id?:string;title:string;archived_at?:string;successor?:string}[];run:(fn:()=>Promise<void>)=>void;reload:()=>Promise<void>;notify:(m:string)=>void}){
 const [profile,info]=useState(true)
 const [ids,pick]=useState<string[]>([])
 const [source,set]=useState("")
 const [plan,preview]=useState<Preview>()
 const [accept,approve]=useState<Record<string,string[]>>({})
 const root="/api/projects/"+project+"/context/records"
 const active=rows
 function reset(v:string){set(v);preview(undefined);approve({});notify("")}
 async function download(){
   const res=await fetch("/api/data/export/"+project,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({records:{profile,ids}})})
   if(!res.ok)throw Error((await res.json()).detail)
   if(res.status===204)return
   if(res.status===200){
     const a=document.createElement("a");a.href=URL.createObjectURL(await res.blob());a.download="PROJECT_RECORDS.md";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000)
   }
   notify("기록 저장 요청 완료")
 }
 function choose(key:string,fields:string[]){
   const next={...accept};if(fields.length)next[key]=fields;else delete next[key];approve(next)
 }
 return <div className="exchange" data-applying={!!source}>
 <h3>기록 내보내기</h3>
 <p>선택한 기록의 원문과 개인 경로가 포함됩니다. 공유 시 AI 인계에서 민감 정보를 확인하세요. 전체 이력·보관·대체된 기록 복원은 JSON이나 백업을 사용하세요.</p>
 <div className="ctxRow"><button aria-pressed={profile} onClick={()=>info(!profile)}>기본 정보 {profile?"포함":"제외"}</button>
 <button onClick={()=>pick(active.map(r=>r.id!))}>의사결정 전체</button><button onClick={()=>pick([])}>결정 해제</button>
 <button disabled={!profile&&!ids.length} onClick={()=>run(download)}>Markdown 저장 · 결정 {ids.length}건</button></div>
 <div className="ctxChecks">{active.map(r=><label key={r.id}><input type="checkbox" checked={ids.includes(r.id!)} onChange={e=>pick(e.target.checked?[...ids,r.id!]:ids.filter(k=>k!==r.id))}/>{r.title} {r.archived_at?"(보관)":r.successor?"(대체됨)":""}</label>)}</div>
 <h3>기록 가져오기</h3>
 <input type="file" accept=".md" onChange={e=>{const f=e.target.files?.[0];if(f&&(!source||confirm("작성 중인 Markdown을 선택한 파일로 바꿀까요?")))run(async()=>{if(f.size>16000000)throw Error("파일 크기를 줄이세요");reset(new TextDecoder("utf-8",{fatal:true}).decode(await f.arrayBuffer()))});e.target.value=""}}/>
 <textarea aria-label="기록 Markdown" rows={5} value={source} placeholder="프로젝트 기록 v1 문서 붙여넣기" onChange={e=>reset(e.target.value)}/>
 <button disabled={!source} onClick={()=>run(async()=>{approve({});preview(await api<Preview>(root,"POST",{source}))})}>변경 미리보기</button>
 {plan&&<><p>체크한 필드만 적용합니다. 연결 작업은 승인한 목록으로 교체됩니다. 빈 값과 기존 연결 변경, 대체 관계는 개별 승인하세요.</p>
 {plan.items.map(item=>{
   const {key,status,changes}=item, selected=accept[key]||[]
   const safe=changes.filter(c=>!c.error&&c.after.length&&c.field!=="replaces"&&!(c.field==="task_ids"&&c.before.length)).map(c=>c.field)
   return <details key={key} open={status!=="변경 없음"}>
     <summary>{status} · {item.title} · {key}</summary>
     {item.issues.map(m=><p key={m} role="alert">{m}</p>)}
     {status!=="제외"&&safe.length>0&&<><button onClick={()=>choose(key,safe)}>일반 필드 선택</button><button onClick={()=>choose(key,[])}>항목 제외</button></>}
     {changes.map(c=><label key={c.field}><input type="checkbox" disabled={status==="제외"||!!c.error} checked={selected.includes(c.field)} onChange={e=>choose(key,e.target.checked?[...selected,c.field]:selected.filter(f=>f!==c.field))}/>
       {c.label} {!c.after.length&&"· 기존 값 지우기"} {c.error}
       <pre>이전　{JSON.stringify(c.before)}{"\n"}이후　{JSON.stringify(c.after)}</pre></label>)}
   </details>
 })}
 <div className="actions"><button onClick={()=>reset("")}>가져오기 취소</button>
 <button className="primary" disabled={!Object.keys(accept).length} onClick={()=>run(async()=>{
   if(!confirm("선택한 항목을 현재 프로젝트에 적용할까요?"))return
   await api(root,"POST",{source,token:plan.token,accept});reset("");await reload();notify("가져오기 완료")
 })}>선택 적용 · {Object.keys(accept).length}건</button></div></>}
 </div>
}
