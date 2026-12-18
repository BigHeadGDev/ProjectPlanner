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
  ArrowLeft,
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
import "./tasks.css";

const options = {
  status: ["예정", "진행 중", "확인 필요", "검토 중", "완료", "보류", "취소"],
  priority: ["긴급", "높음", "보통", "낮음"],
  kind: ["필수", "선택", "후보"],
};
const names = { ...labels, ...dates };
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
function HistoryList({ url }: { url: string }) {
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
                    .map((v) => (key.endsWith("_at") ? format(v) : v || "—"))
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
export type Navigator = { leave: () => Promise<boolean> };

export function Tasks({
  project,
  name,
  ref,
  back,
}: {
  project: string;
  name: string;
  ref: Ref<Navigator>;
  back: () => void;
}) {
  const url = "/api/projects/" + project + "/tasks";
  const [items, set] = useState<Task[]>([]);
  const [tab, switchTab] = useState(0);
  const [history, toggle] = useState(false);
  const [error, fail] = useState("");
  const [busy, lock] = useState(false);
  const [ready, loaded] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useRef<HTMLInputElement>(null);
  const creationId = useRef("");
  const changing = useRef(false);
  function update(task: Task) {
    set((old) => old.map((t) => (t.id === task.id ? task : t)));
  }
  const editor = useEditor(url, update);
  const { draft, edit } = editor;
  const current = editor.saved.current;
  const visible = items.filter((t) => scope(t) === tab);

  function load() {
    api<Task[]>(url)
      .then((rows) => {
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
  useImperativeHandle(ref, () => ({ leave: () => transition(() => {}) }));
  function select(task: Task | null) {
    toggle(false);
    editor.select(task);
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
        {key in options ? (
          <select {...props} onChange={(e) => edit(key, e.target.value, true)}>
            {options[key as keyof typeof options].map((v) => (
              <option key={v}>{v}</option>
            ))}
          </select>
        ) : multi ? (
          <textarea
            {...props}
            rows={3}
            onChange={(e) => edit(key, e.target.value)}
          />
        ) : (
          <input {...props} onChange={(e) => edit(key, e.target.value)} />
        )}
      </label>
    );
  }
  return (
    <div className={"workspace" + (draft ? " split" : "")}>
      <div className="tasks">
        <button onClick={back}>
          <ArrowLeft />
          프로젝트 목록
        </button>
        <div className="bar">
          <h1>{name}</h1>
          {tab === 0 && (
            <button
              className="primary"
              disabled={!ready || busy}
              onClick={() =>
                transition(() => {
                  creationId.current = crypto.randomUUID();
                  title.current!.value = "";
                  dialog.current!.showModal();
                  title.current!.focus();
                })
              }
            >
              <Plus />새 작업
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
        </nav>
        {error && (
          <p role="alert">
            {error}
            {!ready && <button onClick={load}>재시도</button>}
          </p>
        )}
        <div className="table">
          <div className="taskrow head">
            <span>ID</span>
            <span>작업 제목</span>
            <span>상태</span>
            <span>중요도</span>
            <span>작업 성격</span>
          </div>
          {visible.map((t) => (
            <button
              key={t.id}
              className="taskrow"
              aria-pressed={t.id === current?.id}
              onClick={() =>
                transition(() =>
                  select(t.id === current?.id ? editor.saved.current : t),
                )
              }
            >
              <span title={t.code}>{t.code}</span>
              <span title={t.title}>{t.title}</span>
              <i data-state={t.status}>{t.status}</i>
              <span data-level={t.priority}>{t.priority}</span>
              <span>{t.kind}</span>
            </button>
          ))}
          {ready && !visible.length && (
            <article>
              <ListChecks size={36} />
              <h3>
                {
                  [
                    "아직 작업이 없습니다",
                    "보관한 작업이 없습니다",
                    "휴지통이 비어 있습니다",
                  ][tab]
                }
              </h3>
              {!tab && "새 작업을 눌러 시작하세요."}
            </article>
          )}
        </div>
      </div>
      {current && draft && (
        <div className="panel" key={current.id}>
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
              key={current.id}
              url={url + "/" + current.id + "/events"}
            />
          ) : (
            <>
              <div className="fields">
                {field("code")}
                {field("title")}
                {field("status")}
                {field("priority")}
                {field("kind")}
                {field("category")}
                {field("tags")}
                {field("milestone")}
              </div>
              {field("description", true)}
              {field("criteria", true)}
              {field("memo", true)}
              <dl>
                {Object.entries(dates).map(([key, v]) => (
                  <div key={key}>
                    <dt>{v}</dt>
                    <dd>{format(current[key as keyof typeof dates])}</dd>
                  </div>
                ))}
              </dl>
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
            const value = title.current!.value.trim();
            if (!value) {
              fail("제목을 입력하세요.");
              return;
            }
            void transition(async () => {
              const t = await api<Task>(url, "POST", {
                id: creationId.current,
                title: value,
              });
              set((old) => [...old, t]);
              select(t);
              dialog.current?.close();
            });
          }}
        >
          <h3>새 작업</h3>
          <label>
            <input
              ref={title}
              required
              autoFocus
              disabled={busy}
              placeholder="작업 제목"
              aria-label="작업 제목"
            />
          </label>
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
              만들기
            </button>
          </div>
        </form>
      </dialog>
    </div>
  );
}
