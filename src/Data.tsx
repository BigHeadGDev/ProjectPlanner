import { useEffect, useRef, useState, type ReactNode } from "react";
import { Download, FolderOpen, DatabaseBackup, X } from "lucide-react";
import type { Task } from "./editor";
import type { Category } from "./Roadmap";
import "./data.css";

const base = "/api/data";
async function request(path: string, body?: object | File) {
  const r = await fetch(
    base + path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: {
            "Content-Type":
              body instanceof File
                ? "application/octet-stream"
                : "application/json",
          },
          body: body instanceof File ? body : JSON.stringify(body),
        },
  );
  if (!r.ok)
    throw Error((await r.json().catch(() => null))?.detail || "요청 실패");
  return r;
}
const native = () =>
  Boolean(
    (window as Window & { chrome?: { webview?: unknown } }).chrome?.webview,
  );
export function Browse({ pick }: { pick: (path: string) => void }) {
  if (!native()) return null;
  return (
    <button
      type="button"
      onClick={async () => {
        try {
          const s = await (await request("/folder", {})).json();
          if (s) pick(s);
        } catch {
          alert("폴더를 열 수 없습니다. 경로를 직접 입력하세요.");
        }
      }}
    >
      <FolderOpen />
      찾아보기
    </button>
  );
}
function useModal() {
  const ref = useRef<HTMLDialogElement>(null);
  const [busy, lock] = useState(false);
  const [note, say] = useState("");
  const [error, fail] = useState("");
  async function run(fn: () => Promise<void>) {
    if (busy) return;
    lock(true);
    fail("");
    say("");
    try {
      await fn();
    } catch (e) {
      fail(e instanceof Error ? e.message : "처리 실패");
    } finally {
      lock(false);
    }
  }
  function modal(title: string, content: ReactNode) {
    return (
      <dialog
        className="dataPanel"
        ref={ref}
        data-applying={busy}
        onCancel={(e) => {
          if (busy) e.preventDefault();
        }}
      >
        <div className="bar">
          <strong>{title}</strong>
          <button
            title="닫기"
            disabled={busy}
            onClick={() => ref.current?.close()}
          >
            <X />
          </button>
        </div>
        <fieldset disabled={busy}>{content}</fieldset>
        {error && <p role="alert">{error}</p>}
        {(busy || note) && <p role="status">{busy ? "처리 중…" : note}</p>}
      </dialog>
    );
  }
  return { ref, modal, run, say };
}
type ExportProps = {
  direct?: () => void;
  url: string;
  groups: Category[];
  matches: Task[];
  selected: Task[];
  flush: () => Promise<boolean>;
};
export function ExportMenu({
  direct,
  url,
  groups,
  matches,
  selected,
  flush,
}: ExportProps) {
  const { ref, modal, run, say } = useModal();
  useEffect(() => {
    const box = ref.current;
    if (!box || !direct) return;
    box.addEventListener("close", direct);
    box.showModal();
    return () => box.removeEventListener("close", direct);
  }, [direct]);
  const [format, setFormat] = useState("table");
  const [scope, setScope] = useState("all");
  const [cats, setCats] = useState<string[]>([]);
  const [flags, setFlags] = useState<Record<string, boolean>>({
    description: true,
    criteria: true,
  });
  const json = format === "json";
  async function save() {
    const filename = json ? "Planner.json" : "Planner.md";
    const options = {
      ...flags,
      json,
      simple: format === "simple",
      scope,
      ids:
        scope === "categories"
          ? cats
          : (scope === "selected" ? selected : matches).map((t) => t.id),
    };
    const response = await request("/export/" + url.split("/")[3], options);
    if (response.status === 204) return;
    if (response.status === 200) {
      const object = URL.createObjectURL(await response.blob());
      const a = document.createElement("a");
      a.href = object;
      a.download = filename;
      a.click();
      setTimeout(() => URL.revokeObjectURL(object), 30000);
    }
    say(
      response.status === 201 ? "저장 완료" : "브라우저 다운로드를 확인하세요.",
    );
  }
  return (
    <>
      <button
        title="내보내기"
        onClick={() =>
          run(async () => {
            if (await flush()) {
              setScope(selected.length ? "selected" : "all");
              ref.current?.showModal();
            }
          })
        }
      >
        <Download />
        내보내기
      </button>
      {modal(
        "프로젝트 내보내기",
        <>
          <h3>파일 형식</h3>
          <div className="dataRow">
            {[
              ["table", "상세 로드맵 표"],
              ["simple", "간편 체크리스트"],
              ["json", "프로젝트 이전 JSON"],
            ].map(([k, v]) => (
              <button
                key={k}
                aria-pressed={format === k}
                onClick={() => setFormat(k)}
              >
                {v}
              </button>
            ))}
          </div>
          {json ? (
            <p>
              보관함·휴지통, 모든 작업 속성과 변경 이력, 번호 예약, 가져온
              원문까지 포함합니다. 외부 폴더 연결은 제외합니다. 비공개로
              보관하세요.
            </p>
          ) : (
            <>
              <h3>내보낼 범위</h3>
              <select
                aria-label="내보낼 범위"
                value={scope}
                onChange={(e) => setScope(e.target.value)}
              >
                <option value="all">전체 로드맵</option>
                <option value="open">미완료</option>
                <option value="done">완료</option>
                <option value="categories">카테고리 선택</option>
                <option value="results">
                  현재 검색·필터 결과 ({matches.length})
                </option>
                <option value="selected">
                  다중 선택 작업 ({selected.length})
                </option>
              </select>
              {scope === "categories" && (
                <div className="dataRow">
                  {groups.map((g) => (
                    <label key={g.id}>
                      <input
                        type="checkbox"
                        checked={cats.includes(g.id)}
                        onChange={(e) =>
                          setCats(
                            e.target.checked
                              ? [...cats, g.id]
                              : cats.filter((c) => c !== g.id),
                          )
                        }
                      />
                      {g.name} ({g.code})
                    </label>
                  ))}
                </div>
              )}
              <h3>포함할 정보</h3>
              <div className="dataRow">
                {Object.entries({
                  description: "설명",
                  criteria: "완료 기준",
                  memo: "메모",
                  archive: "보관 작업",
                }).map(([key, v]) => (
                  <label key={key}>
                    <input
                      type="checkbox"
                      checked={!!flags[key]}
                      onChange={(e) =>
                        setFlags({ ...flags, [key]: e.target.checked })
                      }
                    />
                    {v}
                  </label>
                ))}
              </div>
              <p>
                휴지통은 제외합니다. 결과와 선택 범위는 현재 탭에 한정됩니다.
                보관 여부는 열람용으로 표시합니다.
              </p>
              {format === "simple" && (
                <p>
                  간편 형식은 완료 여부 중심이며 성격·중요도는 생략합니다. 상세
                  상태와 상위 ID는 문구로만 표시됩니다.
                </p>
              )}
            </>
          )}
          <div className="actions">
            <button className="primary" onClick={() => run(save)}>
              <Download />
              {json ? "JSON" : "Markdown"} 저장
            </button>
          </div>
        </>,
      )}
    </>
  );
}
type Entry = { name: string; created: string; kind: string; size: number; too_large:boolean };
type Status = {
  windows:boolean; db_size:number; limit:number;
  path: string;
  default: string;
  auto: boolean;
  success?: string;
  error: string;
  files: Entry[];
};
type Preview = {
  token: string;
  created: string;
  names: string[];
  tasks: number;
  events: number;
  conflict: boolean;
};
const time = (s: string) => new Date(s).toLocaleString("ko-KR");
const labels: Record<string, string> = {
  auto: "자동",
  manual: "수동",
  safety: "복원 전",
  migration: "이전 전",
};
export function Recovery({ leave }: { leave: () => Promise<boolean> }) {
  const { ref, modal, run, say } = useModal();
  const [info, set] = useState<Status>();
  const [path, folder] = useState("");
  const [auto, enable] = useState(true);
  const [preview, show] = useState<Preview>();
  const [source, choose] = useState<File | string>("");
  const [copy, duplicate] = useState(false);
  const [project, mode] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  async function refresh() {
    const s: Status = await (await request("")).json();
    set(s);
    folder(s.path);
    enable(s.auto);
  }
  async function inspect(
    file: File | string,
    isProject = false,
    clone = false,
    approve = "",
  ) {
    const size=typeof file==="string"?info?.files.find(f=>f.name===file)?.size:file.size
    if(!isProject && size && size>(info?.limit??256*1024*1024)+1048576)throw Error("복원 ZIP 한도 257 MiB를 초과했습니다.")
    const name = typeof file === "string" ? file : "";
    const result = await (
      await request(
        "/load?" +
          new URLSearchParams({
            name,
            project: String(isProject),
            copy: String(clone),
            approve,
          }),
        name ? new File([], "empty") : (file as File),
      )
    ).json();
    if (approve) {
      location.reload();
      return;
    }
    mode(isProject);
    duplicate(clone);
    choose(file);
    show(result);
  }
  function open(json: boolean) {
    const el = input.current!;
    el.value = "";
    el.accept = json ? ".json" : ".zip,.ppwin";
    el.click();
  }
  return (
    <>
      <button
        title="백업 및 데이터 이전"
        onClick={() =>
          run(async () => {
            if (await leave()) {
              show(undefined);
              ref.current?.showModal();
              await refresh();
            }
          })
        }
      >
        <DatabaseBackup />
        백업·이전
      </button>
      {modal(
        preview
          ? project
            ? "프로젝트 이전 미리보기"
            : "전체 복원 미리보기"
          : "백업 및 데이터 이전",
        <>
          <input
            hidden
            type="file"
            ref={input}
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) void run(() => inspect(f, e.target.accept === ".json"));
            }}
          />
          {preview ? (
            <>
              <h3>{typeof source === "string" ? source : source.name}</h3>
              <p>
                {preview.created && time(preview.created)} · 프로젝트{" "}
                {preview.names.length}개 · 작업 {preview.tasks}개 · 이벤트{" "}
                {preview.events}건
              </p>
              <div className="fileList">
                {preview.names.map((n, i) => (
                  <p key={i}>{n}</p>
                ))}
              </div>
              {project ? (
                <>
                  <div className="dataRow">
                    {["원본 UUID 유지", "별도 복사본"].map((v, i) => (
                      <button
                        key={v}
                        aria-pressed={copy === !!i}
                        onClick={() => run(() => inspect(source, true, !!i))}
                      >
                        {v}
                      </button>
                    ))}
                  </div>
                  {preview.conflict && !copy && (
                    <p role="alert">
                      같은 UUID가 있습니다. 별도 복사본을 선택하세요.
                    </p>
                  )}
                  <p>
                    기존 프로젝트는 유지됩니다. 가져온 프로젝트의 외부 폴더는
                    다시 연결하세요.
                  </p>
                </>
              ) : (
                <>
                  <p>해시와 SQLite 무결성, 스키마 검사를 통과했습니다.</p>
                  <p className="caution">
                    현재 모든 프로젝트·작업·이력·가져오기 기록과 마지막 선택을
                    교체합니다. 먼저 안전 백업을 만들고 모든 외부 동기화 연결을
                    해제합니다. 다른 탭에서 편집 중인 내용은 먼저 저장하세요.
                  </p>
                </>
              )}
              <div className="actions">
                <button onClick={() => show(undefined)}>돌아가기</button>
                <button
                  className="primary"
                  disabled={project && preview.conflict && !copy}
                  onClick={() =>
                    run(async () => {
                      if (
                        confirm(
                          project
                            ? "프로젝트를 추가할까요?"
                            : "현재 데이터 전체를 이 백업으로 교체할까요?",
                        ) &&
                        (await leave())
                      )
                        await inspect(source, project, copy, preview.token);
                    })
                  }
                >
                  {project ? "가져오기" : "전체 복원"}
                </button>
              </div>
            </>
          ) : (
            info && (
              <>
                <h3>자동 백업</h3>
                <p>DB {(info.db_size/1048576).toFixed(2)} MiB / 256 MiB · 백업 {info.files.length}개 · 합계 {(info.files.reduce((n,f)=>n+f.size,0)/1048576).toFixed(2)} MiB</p>
                {info.db_size>info.limit*.9&&<p role="alert">DB 복원 한도 256 MiB에 근접했거나 초과했습니다.</p>}
                <div className="dataRow">
                  <label>
                    <input
                      type="checkbox"
                      checked={auto}
                      onChange={(e) => enable(e.target.checked)}
                    />
                    변경 시 하루 한 번 · 최근 14개
                  </label>
                  {info.success && (
                    <time>최근 자동 백업 {time(info.success)}</time>
                  )}
                </div>
                <div className="dataRow">
                  <input
                    aria-label="백업 경로"
                    value={path}
                    placeholder="기본 · 사용자 데이터 폴더의 backups"
                    title={info.default}
                    onChange={(e) => folder(e.target.value)}
                  />
                  <Browse pick={folder} />
                  <button
                    disabled={auto === info.auto && path === info.path}
                    onClick={() =>
                      run(async () => {
                        await request("/settings", { path, auto });
                        await refresh();
                        say("설정 저장 완료");
                      })
                    }
                  >
                    설정 저장
                  </button>
                </div>
                <p>
                  경로를 비우고 저장하면 기본 폴더를 사용합니다. ZIP에는 원문과
                  로컬 연결 정보가 있어 안전하게 보관하세요.
                </p>
                {info.error && <p role="alert">{info.error}</p>}
                <div className="dataRow">
                  <button
                    className="primary"
                    onClick={() =>
                      run(async () => {
                        await request("/backup", {});
                        await refresh();
                        say("전체 백업 완료");
                      })
                    }
                  >
                    지금 전체 백업
                  </button>
                  <button
                    onClick={() =>
                      run(async () => {
                        await request("/backup?open_folder=true", {});
                      })
                    }
                  >
                    <FolderOpen />
                    폴더 열기
                  </button>
                  <button onClick={() => open(false)}>백업 열기</button>
                  <button onClick={() => open(true)}>프로젝트 JSON 열기</button>
                </div>
                {info.windows && <details>
                  <summary>Windows 계정으로 암호화한 별도 사본</summary>
                  <p>원래 PC와 Windows 계정에서 복원하는 .ppwin 파일입니다. 계정이나 PC를 잃으면 열지 못할 수 있습니다. 이전용 ZIP을 따로 보관하세요. 자동 백업과 기존 ZIP에는 적용되지 않습니다.</p>
                  <button onClick={()=>run(async()=>{
                    const response=await request("/windows-copy",{})
                    if(response.status===204)return
                    if(response.status===200){
                      const a=document.createElement("a")
                      a.href=URL.createObjectURL(await response.blob())
                      a.download="Planner-Windows.ppwin"
                      a.click()
                      setTimeout(()=>URL.revokeObjectURL(a.href),30000)
                    }
                    say("보호 사본 저장 요청 완료")
                  })}>보호 사본 저장</button>
                </details>}
                <h3>백업 목록 · {info.files.length}개</h3>
                <div className="fileList">
                  {info.files.map((f) => (
                    <button
                      key={f.name}
                      disabled={f.too_large} title={f.name}
                      onClick={() => run(() => inspect(f.name))}
                    >
                      <em>{labels[f.kind] ?? "백업"}</em>
                      {time(f.created)}
                      <time>{Math.ceil(f.size / 1024)} KB</time>{f.too_large?"복원 한도 초과":"복원 미리보기"}
                    </button>
                  ))}
                </div>
              </>
            )
          )}
        </>,
      )}
    </>
  );
}
