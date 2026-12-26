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
  Trash2,
  Undo2,
  FolderSync,
  Download,
  Sun,
  Moon,
  ArchiveRestore,
  Settings,
  FolderOpen,
  X,
} from "lucide-react";
import "./style.css";
import { useMenu, useUndo, type Item } from "./Menu";
import { api, type Task } from "./editor";
import type { Category } from "./Roadmap";
import { Recovery, ExportMenu } from "./Data";
import { SyncSettings } from "./Sync";
import { Tasks, type Navigator } from "./Tasks";
import { ImportDialog } from "./Import";

import "./theme.css";
import "./preferences.css";
import { Updates } from "./Updates";
type Project = {
  opened: number | null;
  deleted_at: string | null;
  tasks: number;
  events: number;
  decisions: number;
  imports: number;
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
  const [light, theme] = useState(
    document.documentElement.dataset.theme === "light",
  );
  const [palette, setPalette] = useState(localStorage.theme || "dark");
  function color(value: string) {
    setPalette(value);
    localStorage.theme = value;
    const on = value === "light" || (value === "system" && matchMedia("(prefers-color-scheme: light)").matches);
    document.documentElement.dataset.theme = on ? "light" : "dark";
    theme(on);
  }
  useEffect(() => {
    if (palette !== "system") return;
    const media = matchMedia("(prefers-color-scheme: light)");
    const change = () => color("system");
    media.addEventListener("change", change);
    return () => media.removeEventListener("change", change);
  }, [palette]);
  const toggle = (
    <button
      className="theme"
      title={light ? "다크 모드로 전환" : "라이트 모드로 전환"}
      aria-label="라이트 모드"
      role="switch"
      aria-checked={light}
      onClick={() => color(light ? "dark" : "light")}
    >
      <Sun />
      <Moon />
    </button>
  );
  const menu = useMenu(),
    undo = useUndo();
  const [bin, setBin] = useState(false);
  const [pending, ask] = useState<Project[]>([]);
  const [tool, launch] = useState<{
    url: string;
    groups?: Category[];
    matches?: Task[];
  } | null>(null);
  const settings = useRef<HTMLDialogElement>(null);
  type Options = {exit:boolean; startup:boolean|null; remember:boolean; version:string};
  const [prefs, setPrefs] = useState<Options>();
  const [start, startAt] = useState(localStorage.start || "last");
  const [font, fontSize] = useState(localStorage.font || "normal");
  const [density, setDensity] = useState(localStorage.density || "normal");
  const [savingClose, saving] = useState(false);
  const [closeError, reportClose] = useState("");
  async function windowMode(value?: boolean, option = "exit") {
    saving(true);
    reportClose("");
    try {
      const result = await api<Options>(
        value === undefined ? "/api/window" : "/api/window?enabled=" + value + "&option=" + option,
        value === undefined ? "GET" : "PUT"
      );
      setPrefs(result);
    } catch { reportClose("설정을 처리하지 못했습니다. 다시 시도하세요."); }
    finally { saving(false); }
  }
  const gear = <button title="설정" aria-label="설정" onClick={() => {
    setDensity(localStorage.density || "normal");
    settings.current?.showModal();
    void windowMode();
  }}><Settings /></button>;
  const confirmBox = useRef<HTMLDialogElement>(null);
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
  const trash = archived && bin;
  const active = data.items.filter((p) => !p.archived_at && !p.deleted_at);
  const recent = active
    .filter((p) => p.opened)
    .sort((a, b) => b.opened! - a.opened!)
    .slice(0, 5);
  const matches = data.items.filter((p) =>
    trash ? p.deleted_at : !p.deleted_at && !!p.archived_at === archived,
  );
  const visible = matches.filter((p) =>
    p.name.toLowerCase().includes(query.trim().toLowerCase()),
  );

  async function load(open = false) {
    const response = await fetch(endpoint);
    if (!response.ok) throw Error();
    const next: State = await response.json();
    setData(next);
    if (open && next.selected && next.items.some(p => p.id === next.selected && !p.deleted_at && !p.archived_at)) setView("work");
    fail(false);
  }
  function refresh() {
    setBusy(true);
    load(localStorage.start !== "list")
      .catch(() => fail(true))
      .finally(() => setBusy(false));
  }
  useEffect(refresh, []);
  async function change(path: string, name?: string) {
    if (busy) return;
    if (
      path.endsWith("/select") &&
      tasks.current &&
      !(await tasks.current.leave())
    )
      return;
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
      plannerFlush?: () => boolean | Promise<boolean>;
      plannerCheckpoint?: () => void;
    };
    desktop.plannerCheckpoint = () => { void tasks.current?.checkpoint(); };
    desktop.plannerFlush = () => {
      const blocked = busy || Array.from(document.querySelectorAll("[data-applying=true]"))
        .some(node => !node.closest("dialog:not([open])"));
      if (blocked) {
        desktop.plannerCheckpoint?.();
        return false;
      }
      return tasks.current?.checkpoint() ?? true;
    };
    return () => {
      delete desktop.plannerFlush;
      delete desktop.plannerCheckpoint;
    };
  }, [busy]);
  async function go(next: typeof view) {
    if (tasks.current && !(await tasks.current.leave())) return;
    search("");
    setBin(false);
    setView(next);
  }
  const work = view === "work" && current;
  async function importFile() {
    if (!tasks.current || (await tasks.current.leave())) startImport(true);
  }
  const createButtons = (
    <div className="createButtons">
      <button className="bring" disabled={busy || error} onClick={importFile}>
        <FileUp />
        Markdown 가져오기
      </button>
      <button
        className="primary"
        disabled={busy || error}
        onClick={() => show(null)}
      >
        <Plus />새 프로젝트
      </button>
    </div>
  );
  function confirm(rows: Project[]) {
    ask(rows);
    confirmBox.current?.showModal();
  }
  async function recover(p: Project) {
    if (tasks.current && !(await tasks.current.leave())) return;
    setBusy(true);
    try {
      await api(
        endpoint +
          "/" +
          p.id +
          "/recover?deleted_at=" +
          encodeURIComponent(p.deleted_at!),
        "POST",
      );
      await load();
    } catch {
      fail(true);
    } finally {
      setBusy(false);
    }
  }
  async function remove() {
    setBusy(true);
    try {
      const first = pending[0];
      if (first.deleted_at) {
        const res = await fetch("/api/trash/purge", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            confirmed: true,
            targets: Object.fromEntries(
              pending.map((p) => [p.id, p.deleted_at]),
            ),
          }),
        });
        if (!res.ok)
          throw Error(
            "안전 백업 실패 또는 대상 변경으로 삭제를 완료하지 못했습니다.",
          );
      } else {
        const stamp = await api<string>(
          endpoint + "/" + first.id + "/trash",
          "POST",
        );
        undo.notify(first.name, () => recover({ ...first, deleted_at: stamp }));
      }
      await load();
    } catch (e) {
      alert(e instanceof Error ? e.message : "처리 실패");
      fail(true);
    } finally {
      confirmBox.current?.close();
      setBusy(false);
    }
  }
  async function exportFile(p: Project) {
    const url = endpoint + "/" + p.id + "/tasks";
    setBusy(true);
    try {
      const [groups, rows] = await Promise.all([
        api<Category[]>(url + "/categories"),
        api<Task[]>(url),
      ]);
      launch({
        url,
        groups,
        matches: rows.filter((t) => !t.deleted_at && !t.archived_at),
      });
    } catch {
      fail(true);
    } finally {
      setBusy(false);
    }
  }
  function actions(p: Project): Item[] {
    const base = "/" + p.id;
    if (p.deleted_at)
      return [
        { label: "복원", icon: <Undo2 />, run: () => recover(p) },
        {
          label: "영구 삭제",
          danger: true,
          split: true,
          icon: <Trash2 />,
          run: () => confirm([p]),
        },
      ];
    const items: Item[] = p.archived_at
      ? [
          {
            label: "보관 해제",
            icon: <ArchiveRestore />,
            run: () => change(base + "/restore"),
          },
        ]
      : [
          {
            label: "프로젝트 열기",
            icon: <FolderOpen />,
            run: () => change(base + "/select"),
          },
          { label: "이름 변경", icon: <Pencil />, run: () => show(p) },
          {
            label: "동기화 설정",
            icon: <FolderSync />,
            run: () => launch({ url: p.id }),
          },
          { label: "내보내기", icon: <Download />, run: () => exportFile(p) },
          {
            label: "보관함으로 이동",
            split: true,
            icon: <Archive />,
            run: () => change(base + "/archive"),
          },
        ];
    return [
      ...items,
      {
        label: "휴지통으로 이동",
        danger: true,
        split: !!p.archived_at,
        icon: <Trash2 />,
        run: () => confirm([p]),
      },
    ];
  }
  return (
    <>
      {menu.panel}
      {undo.panel}
      {tool && (
        <div className="directTool">
          {tool.groups ? (
            <ExportMenu
              direct={() => launch(null)}
              url={tool.url}
              groups={tool.groups}
              matches={tool.matches!}
              selected={[]}
              flush={async () => true}
            />
          ) : (
            <SyncSettings
              direct={() => launch(null)}
              project={tool.url}
              leave={async () => true}
            />
          )}
        </div>
      )}
      <dialog
        ref={confirmBox}
        className="confirmBox"
        onCancel={(e) => {
          if (busy) e.preventDefault();
        }}
        aria-label="프로젝트 삭제 확인"
      >
        <h3>
          {pending[0]?.deleted_at
            ? "프로젝트 영구 삭제"
            : "프로젝트를 휴지통으로 이동할까요?"}
        </h3>
        <div className="targets">
          {pending.map((p) => (
            <div key={p.id}>
              {p.name}{" "}
              {p.deleted_at && (
                <div>
                  작업 {p.tasks} · 결정 {p.decisions} · 변경 이력 {p.events} ·
                  원본 문서 {p.imports}
                </div>
              )}
            </div>
          ))}
        </div>
        <p>
          {pending[0]?.deleted_at
            ? "안전 백업 후 관련 데이터를 모두 삭제합니다. 실행 취소할 수 없습니다."
            : "기존 보관 상태로 복원할 수 있습니다. 동기화는 중지되며 복원 후 직접 켜야 합니다."}
        </p>
        <p>외부 폴더와 기록, 기존 백업 파일은 그대로 남습니다.</p>
        <div className="actions">
          <button
            autoFocus
            disabled={busy}
            onClick={() => confirmBox.current?.close()}
          >
            취소
          </button>
          <button disabled={busy} className="destroy" onClick={remove}>
            {busy
              ? "처리 중…"
              : pending[0]?.deleted_at
                ? pending.length + "개 영구 삭제"
                : "휴지통으로 이동"}
          </button>
        </div>
      </dialog>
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
          프로젝트 관리
        </button>
        {!!recent.length && <small>최근 프로젝트</small>}
        {recent.map((p) => (
          <button
            key={p.id}
            className={work && current === p ? "active" : ""}
            title={p.name}
            disabled={busy || !!(work && current === p)}
            onClick={() => change("/" + p.id + "/select")}
          >
            <FolderOpen />
            <span>{p.name}</span>
          </button>
        ))}
        <footer>
          {gear}
          로컬 저장소{toggle}
        </footer>
      </aside>
      {importing && (
        <ImportDialog
          projects={active}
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
          {compact && <>{gear}{toggle}
            <button title="프로젝트 목록" onClick={() => go("list")}><LayoutGrid/></button>
            <button title="프로젝트 관리" onClick={() => go("archive")}><Archive/></button></>}워크스페이스 <ChevronRight />{" "}
          {archived ? "프로젝트 관리" : "프로젝트"}{" "}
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
          <Updates />
          <Recovery
            leave={() => tasks.current?.leave() ?? Promise.resolve(true)}
          />
        </header>
          <dialog className="upBox prefs" aria-label="설정" ref={settings}>
            <div className="bar"><h3>설정</h3><button onClick={() => settings.current?.close()}>닫기</button></div>
            <h4>일반</h4>
            <label>창 닫기 (X)
              <select disabled={savingClose || !prefs} value={prefs?.exit ? "exit" : "tray"}
                onChange={e => windowMode(e.target.value === "exit")}>
                <option value="tray">트레이로 숨기기</option><option value="exit">프로그램 완전 종료</option>
              </select></label>
            <label>Windows 시작 시 자동 실행
              <input type="checkbox" disabled={savingClose || prefs?.startup == null}
                checked={!!prefs?.startup} onChange={e=>windowMode(e.target.checked,"startup")}/></label>
            {prefs?.startup === null && <p>설치형 프로그램에서만 등록할 수 있습니다.</p>}
            <label>시작 화면<select value={start} onChange={e=>startAt(localStorage.start=e.target.value)}>
              <option value="last">마지막 프로젝트</option><option value="list">프로젝트 목록</option>
            </select></label>
            <label>창 크기 및 위치 기억<input type="checkbox" disabled={savingClose || !prefs}
              checked={!!prefs?.remember} onChange={e=>windowMode(e.target.checked,"remember")}/></label>
            <h4>화면</h4>
            <label>테마<select value={palette} onChange={e=>color(e.target.value)}>
              <option value="dark">다크</option><option value="light">라이트</option><option value="system">시스템 설정 따르기</option>
            </select></label>
            <label>글자 크기<select value={font} onChange={e=>fontSize(document.documentElement.dataset.font=localStorage.font=e.target.value)}>
              <option value="small">작게</option><option value="normal">기본</option><option value="large">크게</option>
            </select></label>
            <label>목록 표시 방식<select value={density} onChange={e=>setDensity(document.documentElement.dataset.density=localStorage.density=e.target.value)}>
              <option value="normal">기본 보기</option><option value="dense">간략 보기</option>
            </select></label>
            <h4>업데이트 및 관리</h4>
            <div>현재 버전 {prefs && "v"+prefs.version}<button onClick={()=>{
              settings.current?.close();
              document.querySelector<HTMLButtonElement>(".upTrigger")?.click();
            }}>업데이트 확인 및 설정</button></div>
            <div><button onClick={()=>api("/api/window/folder","POST").catch(()=>reportClose("폴더를 열지 못했습니다."))}>데이터 저장 폴더 열기</button>
              <button disabled={savingClose} onClick={async()=>{
                if(!window.confirm("화면·창·자동 실행·업데이트 환경설정을 초기화합니다. 프로젝트와 백업은 유지됩니다. 계속할까요?")) return;
                if(tasks.current && !await tasks.current.leave()) return;
                try {
                  await api("/api/window/reset","POST");
                  for(const k of Object.keys(localStorage))
                    if(["theme","start","sidebar","font","density","doneStyle","panelWidth"].includes(k)||/^(fold|hide):/.test(k))
                      localStorage.removeItem(k);
                  location.reload();
                } catch { reportClose("설정을 초기화하지 못했습니다."); }
              }}>설정 초기화</button></div>
            {closeError && <p role="alert">{closeError}</p>}
          </dialog>
        <section inert={!!work && busy} className={work ? "work" : ""}>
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
              renameProject={() => show(current)}
              importFile={importFile}
              name={current.name}
              project={current.id}
            />
          ) : (
            <>
              <div className="bar">
                <h1>
                  {archived ? "프로젝트 관리" : "프로젝트"}{" "}
                  {!archived && <em>{matches.length}</em>}
                </h1>
                {!archived
                  ? createButtons
                  : trash &&
                    !!matches.length && (
                      <button
                        className="danger"
                        disabled={busy}
                        onClick={() => confirm(matches)}
                      >
                        <Trash2 />
                        휴지통 비우기
                      </button>
                    )}
              </div>
              {archived && (
                <div className="manageTabs">
                  {["보관함", "휴지통"].map((label, i) => (
                    <button
                      key={label}
                      aria-pressed={bin === !!i}
                      onClick={() => {
                        setBin(!!i);
                        search("");
                      }}
                    >
                      {label} · {data.items.filter(p=>i?p.deleted_at:!p.deleted_at&&p.archived_at).length}
                    </button>
                  ))}
                </div>
              )}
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
                  <span>{trash ? "삭제 시각" : "최근 수정"}</span>
                  <span>관리</span>
                </div>
                {visible.map((p) => (
                  <div
                    key={p.id}
                    className="row"
                    onContextMenu={(e) =>
                      !busy && menu.show(e, p.name, actions(p))
                    }
                  >
                    <button
                      className="project"
                      disabled={busy}
                      aria-disabled={archived}
                      tabIndex={archived ? -1 : 0}
                      title={p.name}
                      onClick={() =>
                        !archived && change("/" + p.id + "/select")
                      }
                    >
                      <b
                        style={{
                          color: [
                            "var(--accent)",
                            "var(--teal)",
                            "var(--warm)",
                            "var(--blue)",
                          ][parseInt(p.id[0], 16) % 4],
                        }}
                      >
                        {Array.from(p.name)[0].toUpperCase()}
                      </b>
                      <span>{p.name}</span>
                      {p === current && <i>최근 사용</i>}
                    </button>
                    <time>
                      {p.deleted_at
                        ? new Date(p.deleted_at).toLocaleString("ko-KR")
                        : date.format(new Date(p.updated_at))}
                    </time>
                    {menu.button(p.name, () => actions(p), busy)}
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
                              ? trash
                                ? "휴지통이 비어 있습니다"
                                : "보관한 프로젝트가 없습니다"
                              : "첫 프로젝트를 만들어 보세요"}
                    </h3>
                    {!busy && !error && !query && !archived && createButtons}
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
