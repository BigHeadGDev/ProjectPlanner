import { useState, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  PanelLeft,
  FileUp,
  LayoutGrid,
  Archive,
  Plus,
  Search,
  ChevronRight,
  Pencil,
  ArchiveRestore,
  Database,
  FolderOpen,
  X,
} from "lucide-react";
import "./style.css";
import { Recovery } from "./Data";
import { SyncSettings } from "./Sync";
import { Tasks, type Navigator } from "./Tasks";
import { ImportDialog } from "./Import";

type Project = {
  id: string;
  name: string;
  updated_at: string;
  archived_at: string | null;
};
type State = { items: Project[]; selected: string | null };
const date = new Intl.DateTimeFormat("ko-KR", {
  year: "numeric",
  month: "short",
  day: "numeric",
});
const endpoint = "/api/projects";

function App() {
  const [compact, collapse] = useState(localStorage.sidebar === "hidden");
  const [importing, startImport] = useState(false);
  const [data, setData] = useState<State>({ items: [], selected: null });
  const [view, setView] = useState<"list" | "archive" | "work">("list");
  const [query, search] = useState("");
  const [error, fail] = useState(false);
  const [busy, setBusy] = useState(true);
  const [editing, edit] = useState<Project | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const current = data.items.find((p) => p.id === data.selected);
  const archived = view === "archive";
  const matches = data.items.filter((p) => !!p.archived_at === archived);
  const visible = matches.filter((p) =>
    p.name.toLowerCase().includes(query.trim().toLowerCase()),
  );

  async function load(open = false) {
    const response = await fetch(endpoint);
    if (!response.ok) throw Error();
    const next: State = await response.json();
    setData(next);
    if (open && next.selected) setView("work");
    fail(false);
  }
  function refresh() {
    setBusy(true);
    load(true)
      .catch(() => fail(true))
      .finally(() => setBusy(false));
  }
  useEffect(refresh, []);
  async function change(path: string, name?: string) {
    setBusy(true);
    try {
      const response = await fetch(endpoint + path, {
        method: name && path ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: name ? JSON.stringify({ name }) : undefined,
      });
      if (!response.ok) throw Error();
      dialog.current?.close();
      if (name) search("");
      await load(path.endsWith("/select"));
    } catch {
      dialog.current?.close();
      fail(true);
    } finally {
      setBusy(false);
    }
  }
  function show(p: Project | null) {
    edit(p);
    input.current!.value = p?.name ?? "";
    input.current!.setCustomValidity("");
    dialog.current!.showModal();
    input.current!.select();
  }
  const tasks = useRef<Navigator>(null);
  useEffect(() => {
    const desktop = window as Window & {
      plannerFlush?: () => Promise<boolean>;
    };
    desktop.plannerFlush = async () => {
      if (busy || document.querySelector("[data-applying=true]")) return false;
      return tasks.current ? tasks.current.leave() : true;
    };
    return () => {
      delete desktop.plannerFlush;
    };
  }, [busy]);
  async function go(next: typeof view) {
    if (tasks.current && !(await tasks.current.leave())) return;
    search("");
    setView(next);
  }
  const work = view === "work" && current;
  return (
    <>
      <aside className={compact ? "collapsed" : ""}>
        <strong>
          <img src="/logo.png" width="26" height="26" alt="" /> Project Planner
        </strong>
        <small>워크스페이스</small>
        <button
          className={view === "list" ? "active" : ""}
          onClick={() => go("list")}
        >
          <LayoutGrid />
          프로젝트
        </button>
        <button
          className={archived ? "active" : ""}
          onClick={() => go("archive")}
        >
          <Archive />
          프로젝트 보관함
        </button>
        <button
          disabled={busy || error}
          onClick={async () => {
            if (!tasks.current || (await tasks.current.leave()))
              startImport(true);
          }}
        >
          <FileUp />
          Markdown 가져오기
        </button>
        {current && (
          <>
            <small>마지막 프로젝트</small>
            <button
              className={work ? "active" : ""}
              onClick={() => change("/" + current.id + "/select")}
              disabled={busy || !!work}
            >
              <FolderOpen />
              <span>{current.name}</span>
            </button>
          </>
        )}
        <footer>
          <Database />
          로컬 저장소
        </footer>
      </aside>
      {importing && (
        <ImportDialog
          projects={data.items.filter((p) => !p.archived_at)}
          target={work ? current.id : undefined}
          close={() => startImport(false)}
        />
      )}
      <main>
        <header>
          <button
            title={compact ? "사이드바 펼치기" : "사이드바 접기"}
            onClick={() => {
              localStorage.sidebar = compact ? "open" : "hidden";
              collapse(!compact);
            }}
          >
            <PanelLeft />
          </button>
          워크스페이스 <ChevronRight /> {archived ? "보관함" : "프로젝트"}{" "}
          {work && (
            <>
              <ChevronRight />
              <span>{current.name}</span>
            </>
          )}
          {work && (
            <SyncSettings
              key={current.id}
              project={current.id}
              leave={() => tasks.current?.leave() ?? Promise.resolve(true)}
            />
          )}
          <Recovery
            leave={() => tasks.current?.leave() ?? Promise.resolve(true)}
          />
        </header>
        <section className={work ? "work" : ""}>
          {error && (
            <p role="alert">
              저장 상태를 확인할 수 없습니다.{" "}
              <button onClick={refresh}>다시 불러오기</button>
            </p>
          )}
          {work ? (
            <Tasks
              ref={tasks}
              key={current.id}
              name={current.name}
              project={current.id}
            />
          ) : (
            <>
              <div className="bar">
                <h1>
                  {archived ? "보관함" : "프로젝트"} <em>{matches.length}</em>
                </h1>
                {!archived && (
                  <button
                    className="primary"
                    disabled={busy || error}
                    onClick={() => show(null)}
                  >
                    <Plus />새 프로젝트
                  </button>
                )}
              </div>
              <label>
                <Search />
                <input
                  type="search"
                  placeholder="프로젝트 검색"
                  aria-label="프로젝트 검색"
                  value={query}
                  onChange={(e) => search(e.target.value)}
                />
              </label>
              <div className="table">
                <div className="row head">
                  <span>프로젝트 이름</span>
                  <span>최근 수정</span>
                  <span>관리</span>
                </div>
                {visible.map((p) => (
                  <div key={p.id} className="row">
                    <button
                      className="project"
                      disabled={archived || busy}
                      title={p.name}
                      onClick={() => change("/" + p.id + "/select")}
                    >
                      <b
                        style={{
                          color: ["#ac9aff", "#68d8bf", "#ffb478", "#85baff"][
                            parseInt(p.id[0], 16) % 4
                          ],
                        }}
                      >
                        {Array.from(p.name)[0].toUpperCase()}
                      </b>
                      <span>{p.name}</span>
                      {p === current && <i>최근 사용</i>}
                    </button>
                    <time>{date.format(new Date(p.updated_at))}</time>
                    <div className="actions">
                      <button
                        disabled={busy}
                        title="이름 변경"
                        aria-label="이름 변경"
                        onClick={() => show(p)}
                      >
                        <Pencil />
                      </button>
                      <button
                        disabled={busy}
                        title={archived ? "보관 해제" : "보관"}
                        aria-label={archived ? "보관 해제" : "보관"}
                        onClick={() =>
                          change(
                            "/" + p.id + (archived ? "/restore" : "/archive"),
                          )
                        }
                      >
                        {archived ? <ArchiveRestore /> : <Archive />}
                      </button>
                    </div>
                  </div>
                ))}
                {!visible.length && (
                  <article>
                    <FolderOpen size={36} />
                    <h3>
                      {busy
                        ? "불러오는 중…"
                        : error
                          ? "목록 확인 필요"
                          : query
                            ? "검색 결과가 없습니다"
                            : archived
                              ? "보관한 프로젝트가 없습니다"
                              : "첫 프로젝트를 만들어 보세요"}
                    </h3>
                    {!busy &&
                      !error &&
                      !query &&
                      !archived &&
                      "새 프로젝트를 눌러 이름을 입력하세요."}
                  </article>
                )}
              </div>
            </>
          )}
        </section>
      </main>
      <dialog ref={dialog} aria-labelledby="title">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const field = input.current!;
            if (!field.value.trim()) {
              field.setCustomValidity("이름을 입력하세요.");
              field.reportValidity();
              return;
            }
            change(editing ? "/" + editing.id : "", field.value.trim());
          }}
        >
          <div className="bar">
            <h3 id="title">{editing ? "이름 변경" : "새 프로젝트"}</h3>
            <button
              type="button"
              aria-label="닫기"
              onClick={() => dialog.current?.close()}
            >
              <X />
            </button>
          </div>
          <label>
            <input
              ref={input}
              onInput={(e) => e.currentTarget.setCustomValidity("")}
              required
              maxLength={80}
              aria-label="프로젝트 이름"
              placeholder="프로젝트 이름"
              autoFocus
            />
          </label>
          <div className="actions">
            <button type="button" onClick={() => dialog.current?.close()}>
              취소
            </button>
            <button disabled={busy} className="primary">
              {editing ? "저장" : "만들기"}
            </button>
          </div>
        </form>
      </dialog>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
