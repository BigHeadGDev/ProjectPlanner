import { useRef, useState } from "react";
import { api, type Task } from "./editor";

type Proposal = Pick<Task, "id" | "title" | "revision"> & {
  old: string;
  prefix: string;
  target: string | null;
  reason: string;
};

export function CodeCleanup({ url, busy, prepare, update }: {
  url: string;
  busy: boolean;
  prepare: () => Promise<boolean>;
  update: (task: Task) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [rows, setRows] = useState<Proposal[]>([]);
  const [selected, choose] = useState<string[]>([]);
  const [waiting, wait] = useState(false);
  const [error, fail] = useState("");
  const [result, done] = useState("");
  const available = rows.filter(r => r.target);

  async function open() {
    if (!(await prepare())) return;
    fail("");
    done("");
    setRows([]);
    choose([]);
    wait(true);
    dialog.current!.showModal();
    try {
      const plan = await api<Proposal[]>(url + "/cleanup");
      setRows(plan);
      choose(plan.filter(r => r.target).map(r => r.id));
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }

  async function apply() {
    const picked = rows.filter(r => selected.includes(r.id));
    if (!picked.length || !window.confirm(
      "전체 안전 백업 후 선택한 " + picked.length + "개 작업의 ID를 변경할까요?"
    )) return;
    wait(true);
    fail("");
    try {
      const data = await api<{ tasks: Task[]; backup: string }>(url + "/cleanup", "POST", {
        selected: Object.fromEntries(picked.map(r => [r.id, [r.revision, r.old, r.target]])),
      });
      data.tasks.forEach(update);
      done(data.tasks.length + "개 변경 완료 · 안전 백업 " + data.backup);
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }

  return <>
    <button disabled={busy || waiting} onClick={open}>ID 정리</button>
    <dialog className="codeCleanup" ref={dialog} aria-label="작업 ID 정리"
      onCancel={e => { if (waiting) e.preventDefault(); }}>
      <h3>프로젝트 작업 ID 정리</h3>
      {error && <p role="alert">{error}</p>}
      {result ? <p role="status">{result}</p> : <>
        <p>정상 ID는 유지합니다. 기존 번호와 이력, 가져온 원본 ID는 보호합니다.</p>
        {rows.length > 0 && <>
          <label>
            <input type="checkbox" disabled={waiting || !available.length}
              checked={!!available.length && selected.length === available.length}
              onChange={e => choose(e.target.checked ? available.map(r => r.id) : [])}/>
            변경 가능 {available.length}개 전체 선택
          </label>
          <div className="codeList">
            {rows.map(r => <label key={r.id}>
              <input type="checkbox" disabled={waiting || !r.target}
                checked={selected.includes(r.id)}
                onChange={e => choose(e.target.checked
                  ? [...selected, r.id] : selected.filter(id => id !== r.id))}/>
              <span>[{r.prefix}] {r.title}</span>
              <strong>{r.old} → {r.target ?? "유지"}</strong>
              <span>{r.reason}</span>
            </label>)}
          </div>
        </>}
        {!rows.length && !waiting && !error && <p>정리할 ID가 없습니다.</p>}
      </>}
      <div className="actions">
        <button disabled={waiting} onClick={() => dialog.current?.close()}>닫기</button>
        {!result && <button className="primary" disabled={waiting || !selected.length}
          onClick={apply}>{waiting ? "처리 중…" : selected.length + "개 백업 후 적용"}</button>}
      </div>
    </dialog>
  </>;
}
