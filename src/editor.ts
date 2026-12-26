import { useEffect, useRef, useState } from "react";

export const labels = {
  code: "작업 ID",
  title: "제목",
  status: "상태",
  priority: "중요도",
  kind: "작업 성격",
  category_id: "카테고리",
  tags: "태그",
  milestone: "마일스톤",
  description: "설명",
  criteria: "완료 기준",
  memo: "메모",
};
export const dates = {
  created_at: "생성",
  started_at: "최초 시작",
  completed_at: "현재 완료",
  updated_at: "수정",
  archived_at: "보관",
  deleted_at: "삭제",
};
export type Field = keyof typeof labels;
type Fields = Record<Field, string>;
export type Task = Fields &
  Record<keyof typeof dates, string | null> & {
    id: string;
    previous_codes?: string[];
    revision: number;
    position: number;
    parent_id: string | null;
    imported_at: string | null;
    date_sources: string;
  };
export type Action = "archive" | "unarchive" | "trash" | "restore";
type Entry = { event: string; fields: Fields };
class InvalidInput extends Error {}

export async function api<T>(
  url: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const res = await fetch(url, {
    method,
    body: JSON.stringify(body),
    headers: { "Content-Type": "application/json" },
    signal: AbortSignal.timeout(12000),
  });
  if (!res.ok) {
    const detail = (await res.json().catch(() => null))?.detail;
    const message =
      typeof detail === "string" ? detail : "요청을 처리할 수 없습니다.";
    if (res.status === 422) throw new InvalidInput(message);
    throw new Error(message);
  }
  return res.json();
}

export function values(task: Task) {
  return Object.fromEntries(
    Object.keys(labels).map((k) => [k, task[k as Field]]),
  ) as Fields;
}

export function useEditor(url: string, update: (t: Task) => void) {
  const [draft, render] = useState<Fields | null>(null);
  const [message, status] = useState("");
  const [error, fail] = useState("");
  const saved = useRef<Task | null>(null);
  const latest = useRef<Fields | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const queue = useRef<Entry[]>([]);
  const running = useRef<Promise<boolean> | null>(null);
  const dirty = useRef(false);
  // One journal per editor session. Never replay an unconfirmed save automatically.
  const prefix = "pp-edit:" + url + ":";
  const journal = useRef("");
  const [recovery, recover] = useState(() => Object.keys(localStorage)
    .filter(k => k.startsWith(prefix)).flatMap(key => {
      try {
        const value = JSON.parse(localStorage[key]);
        if (typeof value?.id === "string" && typeof value.text === "string")
          return [{key, id:String(value.id), text:String(value.text)}];
      } catch { /* Leave unreadable data untouched. */ }
      return [];
    }));
  function forget(key: string) {
    localStorage.removeItem(key);
    recover(old => old.filter(item => item.key !== key));
  }
  function checkpoint() {
    const task = saved.current;
    if (!task || !latest.current) return;
    const fields = latest.current;
    const text = (Object.keys(labels) as Field[]).filter(k =>
      fields[k] !== task[k] || queue.current.some(item => item.fields[k] !== fields[k]))
      .map(k => labels[k] + " · " + fields[k]).join("\n");
    try {
      journal.current ||= prefix + crypto.randomUUID();
      localStorage.setItem(journal.current, JSON.stringify({id:task.id, text}));
    } catch { fail("임시 보관에 실패했습니다. 저장 상태를 확인하세요."); }
  }
  function clearJournal() {
    if (journal.current) localStorage.removeItem(journal.current);
    journal.current = "";
  }

  useEffect(() => {
    function warn(e: BeforeUnloadEvent) {
      if (dirty.current && !("pywebview" in window)) {
        e.preventDefault();
        e.returnValue = true;
      }
    }
    window.addEventListener("beforeunload", warn);
    return () => {
      window.removeEventListener("beforeunload", warn);
      clearTimeout(timer.current);
    };
  }, []);

  function select(task: Task | null) {
    saved.current = task;
    latest.current = task ? values(task) : null;
    render(latest.current);
    fail("");
    status("저장 완료");
  }

  async function drain() {
    fail("");
    status("저장 중…");
    try {
      while (queue.current.length) {
        const item = queue.current[0];
        const task = saved.current!;
        const result = await api<Task>(url + "/" + task.id, "PUT", {
          ...item,
          revision: task.revision,
          action: "edit",
        });
        // A move or normalization may change the code while later edits wait.
        if (item.fields.code !== result.code) {
          const draft = latest.current;
          if (draft && draft !== item.fields && draft.code === item.fields.code) {
            latest.current = { ...draft, code: result.code };
            render(latest.current);
          }
          for (const pending of queue.current.slice(1)) {
            if (pending.fields.code === item.fields.code) {
              pending.fields = pending.fields === draft
                ? latest.current!
                : { ...pending.fields, code: result.code };
            }
          }
        }
        saved.current = result;
        update(result);
        queue.current.shift();
        if (latest.current === item.fields) {
          latest.current = values(result);
          render(latest.current);
          clearJournal();
          dirty.current = false;
          status("저장 완료");
        }
      }
      return true;
    } catch (e) {
      // Validation failures cannot commit. Keep uncertain requests for replay
      // with the same event UUID before writing any newer edits.
      if (e instanceof InvalidInput) queue.current = [];
      fail(e instanceof Error ? e.message : "연결 오류");
      status("저장 실패");
      return false;
    } finally {
      running.current = null;
    }
  }

  function flush(): Promise<boolean> {
    clearTimeout(timer.current);
    if (!dirty.current) return Promise.resolve(true);
    const fields = latest.current!;
    if (queue.current.at(-1)?.fields !== fields) {
      queue.current.push({ fields, event: crypto.randomUUID() });
    }
    return (running.current ??= drain());
  }

  function edit(key: Field, value: string, immediate = false) {
    latest.current = { ...latest.current!, [key]: value };
    render(latest.current);
    dirty.current = true;
    clearTimeout(timer.current);
    status("저장 대기");
    fail("");
    checkpoint();
    if (immediate) void flush();
    else if (key !== "code") timer.current = window.setTimeout(flush, 550);
  }
  function discard(task:Task) {
    if (running.current) return;
    clearTimeout(timer.current);
    queue.current=[];
    clearJournal();
    dirty.current=false;
    select(task);
  }
  return { recovery, forget, draft, select, edit, flush, message, error, saved, dirty, discard };
}
