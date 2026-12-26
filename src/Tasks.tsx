import { Exchange } from "./Exchange";
import { CodeCleanup } from "./CodeCleanup";
import { useUndo } from "./Menu";
import { Pencil } from "lucide-react";
import {
  useEffect,
  useRef,
  useState,
  useImperativeHandle,
  type Ref,
} from "react";
import {
  Archive,
  ArchiveRestore,
  Trash2,
  Undo2,
  Plus,
  X,
  ListChecks,
  History,
  FileText,
} from "lucide-react";
import {
  api,
  useEditor,
  labels,
  dates,
  type Task,
  type Action,
  type Field,
} from "./editor";
import { Roadmap, type Category } from "./Roadmap";
import { useContextPanel } from "./Context";
import "./tasks.css";

import { options, display } from "./management";
const names = {
  ...labels,
  ...dates,
  category: "카테고리",
  position: "순서",
  parent_id: "상위 작업",
};
const format = (stamp: string | null) =>
  stamp ? new Date(stamp).toLocaleString("ko-KR") : "—";
type EventRow = {
  id: string;
  sequence: number;
  occurred_at: string;
  recorded_at: string;
  actor: string;
  action: string;
  changes: Record<string, [string | null, string | null]>;
};
function HistoryList({ url, groups }: { url: string; groups: Category[] }) {
  const [events, set] = useState<EventRow[]>([]);
  const [error, fail] = useState(false);
  useEffect(() => {
    let live = true;
    api<EventRow[]>(url)
      .then((data) => {
        if (live) set(data);
      })
      .catch(() => {
        if (live) fail(true);
      });
    return () => {
      live = false;
    };
  }, [url]);
  return (
    <div className="timeline">
      {error
        ? "이력을 불러오지 못했습니다."
        : events.map((e) => (
            <div key={e.id}>
              <div className="bar">
                <strong>{e.action}</strong>
                <time>#{e.sequence}</time>
              </div>
              <time title={"기록 " + format(e.recorded_at)}>
                {format(e.occurred_at)} · {e.actor}
              </time>
              {Object.entries(e.changes).map(([key, pair]) => (
                <p key={key}>
                  <small>{names[key as keyof typeof names]}</small>
                  {pair
                    .map((v) =>
                      key.endsWith("_at")
                        ? format(v)
                        : key === "category_id"
                          ? (groups.find((g) => g.id === v)?.name ?? "—")
                          : key === "status" && v
                            ? display(v)
                            : v || "—",
                    )
                    .join(" → ")}
                </p>
              ))}
            </div>
          ))}
    </div>
  );
}

const tabs = ["작업 목록", "작업 보관함", "휴지통"];
const scope = (t: Task) => (t.deleted_at ? 2 : t.archived_at ? 1 : 0);
export type Navigator = { checkpoint: () => boolean | Promise<boolean>; leave: () => Promise<boolean> };

export function Tasks({
  renameProject,
  importFile,
  project,
  name,
  ref,
}: {
  renameProject: () => void;
  importFile: () => void;
  project: string;
  name: string;
  ref: Ref<Navigator>;
}) {
  const [width, resize] = useState(Number(localStorage.panelWidth) || 440);
  const url = "/api/projects/" + project + "/tasks";
  const [items, set] = useState<Task[]>([]);
  const [tab, switchTab] = useState(0);
  const [history, toggle] = useState(false);
  const [error, fail] = useState("");
  const [busy, lock] = useState(false);
  const [ready, loaded] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useRef<HTMLInputElement>(null);
  const [groups, setGroups] = useState<Category[]>([]);
  const [editing, rename] = useState<Category | null>(null);
  function replace(group: Category) {
    setGroups((old) =>
      [...old.filter((g) => g.id !== group.id), group].sort(
        (a, b) => a.position - b.position,
      ),
    );
  }
  function show(group: Category | null) {
    void transition(() => {
      rename(group);
      dialog.current!.querySelector("form")!.reset();
      title.current!.value = group?.name ?? "";
      dialog.current!.showModal();
      title.current!.focus();
    });
  }
  const changing = useRef(false);
  function update(task: Task) {
    set((old) => old.map((t) => t.id !== task.id ? t : {
      ...task,
      previous_codes: [...new Set([...(t.previous_codes ?? []), t.code])].filter(c => c !== task.code),
    }));
  }
  const editor = useEditor(url, update);
  const { draft, edit } = editor;
  const current = editor.saved.current;
  const records = useContextPanel({
    project,
    tasks: items,
    groups,
    flush: () => transition(() => {}),
  });
  const visible = items.filter((t) => scope(t) === tab);

  function load() {
    Promise.all([api<Task[]>(url), api<Category[]>(url + "/categories")])
      .then(([rows, cats]) => {
        setGroups(cats);
        set(rows);
        loaded(true);
        fail("");
      })
      .catch(() => fail("작업 목록을 불러오지 못했습니다."));
  }
  useEffect(load, [url]);

  async function transition(next: () => void | Promise<void>) {
    if (changing.current) return false;
    changing.current = true;
    lock(true);
    fail("");
    try {
      if (!(await editor.flush())) return false;
      await next();
      return true;
    } catch (e) {
      fail(e instanceof Error ? e.message : "처리 실패");
      return false;
    } finally {
      changing.current = false;
      lock(false);
    }
  }
  useImperativeHandle(ref, () => ({
    leave: () => transition(() => {}),
    checkpoint: () => !changing.current && (!editor.dirty.current || editor.flush()),
  }));
  function select(task: Task | null) {
    toggle(false);
    editor.select(task);
  }
  const undo = useUndo();
  function trashed(rows: Task[]) {
    undo.notify(
      rows.length === 1
        ? rows[0].code
        : rows.length + "개 작업 (" + rows[0].code + " 외)",
      () =>
        transition(async () => {
          const restored = await api<Task[]>(
            url + "/batch",
            "POST",
            rows.map((t) => ({
              id: t.id,
              revision: t.revision,
              event: crypto.randomUUID(),
              action: "restore",
            })),
          );
          restored.forEach(update);
          if (restored.some((t) => t.id === editor.saved.current?.id))
            select(null);
        }),
    );
  }
  function move(action: Action) {
    void transition(async () => {
      const row = editor.saved.current!;
      const result = await api<Task>(url + "/" + row.id, "PUT", {
        action,
        event: crypto.randomUUID(),
        revision: row.revision,
      });
      update(result);
      if (action === "trash") trashed([result]);
      select(null);
    });
  }
  function field(key: Field, multi = false) {
    const props = {
      "aria-label": labels[key],
      value: draft![key],
      disabled: busy || tab !== 0,
    };
    return (
      <label key={key}>
        {labels[key]}
        {key === "category_id" ? (
          <select {...props} onChange={(e) => edit(key, e.target.value, true)}>
            {groups.map((g) => (
              <option key={g.id} value={g.id}>
                {g.name} ({g.code})
              </option>
            ))}
          </select>
        ) : key in options ? (
          <select {...props} onChange={(e) => edit(key, e.target.value, true)}>
            {options[key as keyof typeof options].map((v) => (
              <option key={v} value={v}>
                {display(v)}
              </option>
            ))}
          </select>
        ) : multi ? (
          <textarea
            {...props}
            rows={3}
            onChange={(e) => edit(key, e.target.value)}
          />
        ) : (
          <input
            {...props}
            onBlur={key === "code" ? () => void editor.flush() : undefined}
            onKeyDown={key === "code" ? (e) => {
              if (e.key === "Enter") e.currentTarget.blur();
              if (e.key === "Escape") {
                e.preventDefault();
                e.stopPropagation();
                edit("code", editor.saved.current!.code, true);
              }
            } : undefined}
            onChange={(e) => edit(key, e.target.value)}
          />
        )}
      </label>
    );
  }
  return (
    <div
      style={{ "--width": width + "px" } as React.CSSProperties}
      className={"workspace" + (draft ? " split" : "")}
    >
      {records.panel}
      {undo.panel}
      <div className="tasks">
        <div className="bar">
          <h1 onDoubleClick={renameProject}>
            <span title={name}>{name}</span>
            <button title="이름 변경" onClick={renameProject}>
              <Pencil />
            </button>
          </h1>
          {tab === 0 && (
            <button
              className="primary"
              disabled={!ready || busy}
              onClick={() => show(null)}
            >
              <Plus />
              카테고리 추가
            </button>
          )}
        </div>
        <nav>
          {tabs.map((v, i) => (
            <button
              key={v}
              aria-pressed={tab === i}
              onClick={() =>
                transition(() => {
                  select(null);
                  switchTab(i);
                })
              }
            >
              {v} <em>{items.filter((t) => scope(t) === i).length}</em>
            </button>
          ))}
          {!tab && ready && (
            <CodeCleanup url={url} busy={busy} prepare={() => transition(() => select(null))}
              update={update} />
          )}
          {ready && <Exchange url={url} items={items}
            merge={rows => {
              const fresh = rows.find(t => t.id === editor.saved.current?.id);
              if (fresh && fresh.revision > editor.saved.current!.revision && !editor.dirty.current)
                editor.select(fresh);
              set(old => {
                const map = new Map(old.map(t => [t.id,t]));
                for (const t of rows) if ((map.get(t.id)?.revision ?? 0) < t.revision) map.set(t.id,t);
                return [...map.values()];
              });
            }}
            open={task => void transition(() => {switchTab(scope(task));select(task)})}
          />}
          <button className="ctxTrigger" onClick={() => records.open()}>
            결정·인계
          </button>
        </nav>
        {error && (
          <p role="alert">
            {error}
            {!ready && <button onClick={load}>재시도</button>}
          </p>
        )}
        {editor.recovery.map(item => {
          const task = items.find(t => t.id === item.id);
          return task && <details key={item.key}>
            <summary>{task.code} · 저장 확인이 끝나지 않은 입력</summary>
            <p>현재 작업과 비교하고 필요한 내용을 복사하세요. 이미 저장됐을 수 있습니다.</p>
            <textarea readOnly aria-label="복구용 입력" value={item.text} />
            <button onClick={() => editor.forget(item.key)}>확인 후 임시본 삭제</button>
          </details>;
        })}
        <Roadmap
          importFile={importFile}
          trashed={trashed}
          key={tab}
          url={url}
          groups={groups}
          items={visible}
          universe={items}
          close={() => select(null)}
          tab={tab}
          transition={transition}
          selected={current?.id}
          latest={(t) =>
            editor.saved.current?.id === t.id ? editor.saved.current : t
          }
          open={(t) =>
            transition(() =>
              select(
                editor.saved.current?.id === t.id ? editor.saved.current : t,
              ),
            )
          }
          sync={(t) => {
            update(t);
            if (editor.saved.current?.id === t.id)
              select(scope(t) === tab ? t : null);
          }}
          append={(t) => set((old) => [...old, t])}
          rename={show}
          replace={replace}
        />
        {ready && (!tab ? !groups.length : !visible.length) && (
          <article>
            <ListChecks size={36} />
            <h3>
              {
                [
                  "카테고리를 추가해 로드맵을 시작하세요",
                  "보관한 작업이 없습니다",
                  "휴지통이 비어 있습니다",
                ][tab]
              }
            </h3>
          </article>
        )}
      </div>
      {current && draft && (
        <div className="panel" key={current.id}>
          <div
            className="resize"
            title="상세 너비 조절"
            onPointerDown={(e) =>
              e.currentTarget.setPointerCapture(e.pointerId)
            }
            onPointerMove={(e) => {
              if (!e.currentTarget.hasPointerCapture(e.pointerId)) return;
              const w = Math.max(
                380,
                Math.min(680, window.innerWidth - e.clientX),
              );
              resize(w);
              localStorage.panelWidth = String(w);
            }}
          />
          <div className="bar">
            <strong>작업 상세</strong>
            <div className="actions">
              <time role="status">{tab ? "읽기 전용" : editor.message}</time>
              {tab === 0 && (
                <button title="작업 보관" onClick={() => move("archive")}>
                  <Archive />
                </button>
              )}
              {tab === 1 && (
                <button title="보관 해제" onClick={() => move("unarchive")}>
                  <ArchiveRestore />
                  보관 해제
                </button>
              )}
              {tab === 2 ? (
                <button title="복원" onClick={() => move("restore")}>
                  <Undo2 />
                  복원
                </button>
              ) : (
                <button title="휴지통 이동" onClick={() => move("trash")}>
                  <Trash2 />
                </button>
              )}
              <button
                title="상세 닫기"
                onClick={() => transition(() => select(null))}
              >
                <X />
              </button>
            </div>
          </div>
          {editor.error && (
            <div role="alert">
              {editor.error}
              {items.some(t=>t.id===current.id && t.revision>current.revision) &&
                <button onClick={()=>{
                  if(window.confirm("입력을 복사했나요? 저장하지 않은 편집을 버리고 최신 작업을 엽니다."))
                    editor.discard(items.find(t=>t.id===current.id)!);
                }}>최신본 열기</button>}
              <button onClick={() => editor.flush()}>재시도</button>
            </div>
          )}
          <nav>
            <button aria-pressed={!history} onClick={() => toggle(false)}>
              <FileText />
              상세 정보
            </button>
            <button
              aria-pressed={history}
              onClick={() => transition(() => toggle(true))}
            >
              <History />
              변경 이력
            </button>
          </nav>
          {history ? (
            <HistoryList
              key={current.id + ":" + current.revision}
              groups={groups}
              url={url + "/" + current.id + "/events"}
            />
          ) : (
            <>
              <div className="fields">
                {field("code")}
                {field("title")}
              </div>
              {!tab && <div className="codeHint">
                {groups.find(g => g.id === draft.category_id)?.code} 접두사 · Enter로 저장 · Esc로 되돌리기
                <br />카테고리를 이동하면 새 ID가 발급됩니다.
              </div>}
              {field("status")}
              {field("description", true)}
              {field("memo", true)}
              <details>
                <summary>
                  연결된 결정 ·{" "}
                  {
                    records.rows.filter((d) => d.task_ids.includes(current.id))
                      .length
                  }
                </summary>
                {records.rows
                  .filter((d) => d.task_ids.includes(current.id))
                  .map((d) => (
                    <button key={d.id} onClick={() => records.open(d.id)}>
                      {d.title} · {d.status}
                      {d.archived_at ? " · 보관" : ""}
                    </button>
                  ))}
                <button onClick={() => records.open(undefined, current.id)}>
                  연결 결정 작성
                </button>
              </details>
              <details>
                <summary>추가 설정</summary>
                <div className="extra">
                  {field("priority")}
                  {field("kind")}
                  {field("tags")}
                  {field("milestone")}
                </div>
                {field("category_id")}
                {field("criteria", true)}
              </details>
              <details>
                <summary>시간 기록</summary>
                <dl>
                  {Object.entries(dates).map(([key, v]) => (
                    <div key={key}>
                      <dt>{v}</dt>
                      <dd>
                        {key === "created_at" &&
                        JSON.parse(current.date_sources).created_at
                          ?.accuracy === "미상"
                          ? "미상"
                          : format(current[key as keyof typeof dates])}
                      </dd>
                    </div>
                  ))}
                  {current.imported_at && (
                    <div>
                      <dt>가져오기</dt>
                      <dd>{format(current.imported_at)}</dd>
                    </div>
                  )}
                </dl>
              </details>
            </>
          )}
        </div>
      )}
      <dialog
        ref={dialog}
        onCancel={(e) => {
          if (busy) e.preventDefault();
        }}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const name = title.current!.value.trim();
            if (!name) {
              fail("이름을 입력하세요.");
              return;
            }
            const code = String(
              new FormData(e.currentTarget).get("code") ?? "",
            ).trim();
            void transition(async () => {
              replace(
                editing
                  ? await api<Category>(
                      url + "/categories/" + editing.id,
                      "PUT",
                      { name },
                    )
                  : await api<Category>(url + "/categories", "POST", {
                      name,
                      code,
                    }),
              );
              dialog.current?.close();
            });
          }}
        >
          <h3>{editing ? "카테고리 이름 변경" : "카테고리 추가"}</h3>
          <label>
            <input
              ref={title}
              required
              autoFocus
              disabled={busy}
              maxLength={120}
              placeholder="카테고리 이름"
              aria-label="카테고리 이름"
            />
          </label>
          {!editing && (
            <label>
              <input
                name="code"
                required
                pattern="[A-Za-z]+"
                placeholder="영문 코드 (예: PT)"
                aria-label="영문 코드"
              />
            </label>
          )}
          {error && <p role="alert">{error}</p>}
          <div className="actions">
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                fail("");
                dialog.current?.close();
              }}
            >
              취소
            </button>
            <button disabled={busy} className="primary">
              {editing ? "저장" : "만들기"}
            </button>
          </div>
        </form>
      </dialog>
    </div>
  );
}
