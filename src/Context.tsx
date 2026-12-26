import { LongText, Links, Exchange } from "./RecordTools";
import { useEffect, useState, useRef } from "react";
import { createPortal } from "react-dom";
import { X, Plus, Copy, Download, ArrowLeft, BookOpen } from "lucide-react";
import { api, type Task } from "./editor";
import type { Category } from "./Roadmap";
import "./context.css";

const profileFields = {
  intro: "프로젝트 소개 및 개발 목표",
  stack: "기술 스택 및 버전",
  environment: "개발 환경",
  principles: "작업 원칙 및 주요 제약",
  resources: "관련 자료 및 참고 문서",
  note: "사용자 지정 인계 메모",
};
const extras = {
  background: "문제 및 배경",
  alternatives: "검토한 대안",
  reason: "결정 이유",
  risks: "남은 위험 및 후속 작업",
  commits: "관련 커밋",
  files: "관련 파일",
};
const statuses = ["검토 중", "채택", "보류", "기각", "대체됨"];
const empty = {
  title: "",
  body: "",
  status: "검토 중",
  background: "",
  alternatives: "",
  reason: "",
  risks: "",
  commits: "",
  files: "",
  revision: 0,
  task_ids: [] as string[],
};
type Row = typeof empty & {
  id?: string;
  successor?: string;
  replaces?: string;
  created_at?: string;
  updated_at?: string;
  archived_at?: string;
  decided_at?: string;
};
type Event = {
  snapshot: Row;
  sequence: number;
  recorded_at: string;
  action: string;
};
type Info = {
  profile: Record<string, string> & { revision: number };
  rows: Row[];
};
type Props = {
  project: string;
  tasks: Task[];
  groups: Category[];
  flush: () => Promise<boolean>;
};
const stamp = (s?: string) => (s ? new Date(s).toLocaleString("ko-KR") : "—");
const toggle = (ids: string[], k: string) =>
  ids.includes(k) ? ids.filter((id) => id !== k) : [...ids, k];
function Checks({
  items,
  ids,
  change,
}: {
  items: { id: string; name: string }[];
  ids: string[];
  change: (v: string[]) => void;
}) {
  return (
    <div className="ctxChecks">
      {items.map((t) => (
        <label key={t.id}>
          <input
            type="checkbox"
            checked={ids.includes(t.id)}
            onChange={() => change(toggle(ids, t.id))}
          />
          {t.name}
        </label>
      ))}
    </div>
  );
}

export function useContextPanel({ project, tasks, groups, flush }: Props) {
  const [wide,expand]=useState(false);
  const root = "/api/projects/" + project + "/context";
  const dialog = useRef<HTMLDialogElement>(null);
  const [data, set] = useState<Info>();
  const [page, nav] = useState("decisions");
  const [draft, edit] = useState<Row>();
  const [generation,renew]=useState(0);
  const [history, events] = useState<Event[]>([]);
  const [query, search] = useState("");
  const [status, filter] = useState("");
  const [archived, archive] = useState(false);
  const [busy, lock] = useState(false);
  const [dirty, mark] = useState(false);
  const prefix = "pp-context:" + project + ":";
  const journal = useRef("");
  const [copies, setCopies] = useState(() => Object.keys(localStorage).filter(k => k.startsWith(prefix)));
  useEffect(() => {
    try {
      if (dirty) {
        journal.current ||= prefix + crypto.randomUUID();
        localStorage.setItem(journal.current, JSON.stringify(page === "info" ? data?.profile : draft, null, 2));
      } else if (journal.current) {
        localStorage.removeItem(journal.current);
        journal.current = "";
      }
    } catch { fail("임시 보관에 실패했습니다. 저장 상태를 확인하세요."); }
  }, [dirty, draft, page, data]);
  const [error, fail] = useState("");
  const [message, notify] = useState("");
  const rows = data?.rows || [];
  const taskMap = new Map(tasks.map((t) => [t.id, t]));
  const name = (id: string) => {
    const t = taskMap.get(id);
    return t ? t.code + " · " + t.title : id;
  };
  const taskChoices = tasks.map((t) => ({
    id: t.id,
    name:
      name(t.id) +
      (t.deleted_at ? " (휴지통)" : t.archived_at ? " (보관)" : ""),
  }));
  async function load() {
    const value = await api<Info>(root);
    set(value);
    return value;
  }
  useEffect(() => {
    void load().catch(() => fail("결정을 불러올 수 없습니다."));
  }, [root]);
  async function run(action: () => Promise<void>) {
    if (busy) return;
    lock(true);
    fail("");
    notify("");
    try {
      await action();
    } catch (e) {
      fail(e instanceof Error ? e.message : "처리 실패");
    } finally {
      lock(false);
    }
  }
  function discard() {
    if ((dirty || dialog.current?.querySelector(".exchange[data-applying=true]")) && !confirm("저장하지 않은 입력을 버릴까요?")) return false;
    mark(false);
    return true;
  }
  async function select(row: Row) {
    const changes = row.id
      ? await api<Event[]>(root + "/" + row.id + "/events")
      : [];
    renew(n=>n+1);
    edit(row);
    events(changes);
    archive(!!row.archived_at);
  }
  function open(id?: string, task?: string) {
    void run(async () => {
      if (!(await flush())) return;
      dialog.current?.showModal();
      nav("decisions");
      search("");
      filter("");
      archive(false);
      edit(undefined);
      const value = await load();
      if (task) await select({ ...empty, task_ids: [task] });
      else if (id) await select(value.rows.find((r) => r.id === id)!);
    });
  }
  function change(patch: Partial<Row>) {
    mark(true);
    edit({ ...draft!, ...patch });
  }
  async function save(isArchived = false) {
    if (
      draft?.replaces &&
      !confirm("새 결정을 채택하고 이전 결정을 대체됨으로 변경할까요?")
    )
      return;
    const id = await api<string>(root + "/decision", "POST", {
      ...draft,
      archived: isArchived,
    });
    mark(false);
    const value = await load();
    search("");
    filter("");
    await select(value.rows.find((r) => r.id === id)!);
    notify("저장 완료");
  }
  const filtered = rows.filter(
    (r) =>
      !!r.archived_at === archived &&
      (!status || r.status === status) &&
      [
        r.title,
        r.body,
        ...Object.keys(extras).map((k) => r[k as keyof typeof extras]),
        ...r.task_ids.map(name),
      ]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  const go = (next: string) => {
    if (next===page || !discard()) return;
    nav(next);
    edit(undefined);
    fail("");
    notify("");
    void run(loadOnly);
  };
  async function loadOnly() {
    await load();
  }
  useEffect(()=>{
    function guard(e:BeforeUnloadEvent){if ("pywebview" in window) return; if(dirty||busy||dialog.current?.querySelector("[data-applying=true]")){e.preventDefault();e.returnValue=true}}
    window.addEventListener("beforeunload",guard)
    return ()=>window.removeEventListener("beforeunload",guard)
  },[dirty,busy])
  const panel = (
    <dialog
      className={"ctx"+(wide?" wide":"")} spellCheck={false}
      ref={dialog}
      data-applying={busy || dirty}
      onClose={e=>{if(e.target===e.currentTarget){nav("decisions");edit(undefined)}}}
      onCancel={(e) => {
        if(e.target!==e.currentTarget)return;
        if (busy || !discard()) e.preventDefault();
      }}
    >
      <div className="bar">
        <strong>
          <BookOpen />
          프로젝트 기록
        </strong>
        <button style={{marginLeft:"auto"}} aria-pressed={wide} onClick={()=>expand(!wide)}>{wide?"축소":"확대"}</button>
        <button
          title="기록 닫기"
          disabled={busy}
          onClick={() => {
            if (discard()) dialog.current?.close();
          }}
        >
          <X />
        </button>
      </div>
      <div className="ctxFrame" inert={busy}>
        <div className="ctxTabs">
          {[
            ["decisions", "의사결정"],
            ["info", "기본 정보"],
            ["handoff", "AI 인계"],["records","기록 Markdown"],
          ].map(([k, v]) => (
            <button key={k} aria-pressed={page === k} onClick={() => go(k)}>
              {v}
            </button>
          ))}
        </div>
        {error && <p role="alert">{error}</p>}
        {message && <p role="status">{message}</p>}
        <div className="ctxBody" key={page} tabIndex={0}>
        {copies.map(k => <details key={k}>
          <summary>저장 확인이 끝나지 않은 기록 · 필요한 내용을 복사하세요</summary>
          <textarea readOnly value={localStorage[k] || ""} />
          <button onClick={() => {
            localStorage.removeItem(k);
            setCopies(old => old.filter(item => item !== k));
          }}>확인 후 임시본 삭제</button>
        </details>)}
        {data &&
          (page==="records"?<Exchange {...{project,rows,run,notify}} reload={loadOnly}/>:page === "info" ? (
            <>
              <p>
                모두 선택 사항입니다. 작업 원칙은 참고 자료와 구분해 인계합니다.
              </p>
              <div className="ctxGrid">
                {Object.entries(profileFields).map(([k, label]) => (
                  <LongText key={k} label={label} value={data.profile[k]||""} change={v=>{
                    mark(true);set({...data,profile:{...data.profile,[k]:v}})
                  }}/>
                ))}
              </div>
              <div className="actions">
                <button onClick={()=>{if(discard())void run(loadOnly)}}>취소</button>
                <button
                  className="primary"
                  onClick={() =>
                    run(async () => {
                      await api(root + "/profile", "PUT", data.profile);
                      mark(false);
                      await load();
                      notify("저장 완료");
                    })
                  }
                >
                  기본 정보 저장
                </button>
              </div>
            </>
          ) : page === "handoff" ? (
            <Handoff
              {...{
                project,
                groups,
                taskChoices: taskChoices.filter(
                  (t) => !taskMap.get(t.id)?.deleted_at,
                ),
                run,
                notify,
              }}
            />
          ) : (
            <div className="ctxSplit">
              <div className="ctxList" tabIndex={0}>
                <input
                  type="search"
                  placeholder="결정, 작업 ID 검색"
                  value={query}
                  onChange={(e) => search(e.target.value)}
                />
                <div className="ctxRow">
                  <select
                    aria-label="결정 상태 필터"
                    value={status}
                    onChange={(e) => filter(e.target.value)}
                  >
                    <option value="">모든 상태</option>
                    {statuses.map((s) => (
                      <option key={s}>{s}</option>
                    ))}
                  </select>
                  <button
                    aria-pressed={archived}
                    onClick={() => {
                      if (discard()) {
                        archive(!archived);
                        edit(undefined);
                      }
                    }}
                  >
                    보관함
                  </button>
                </div>
                <div className="bar">
                  <time>{filtered.length}개 결정</time>
                  <button
                    onClick={() => {
                      if (discard()) void run(() => select(empty));
                    }}
                  >
                    <Plus />새 결정
                  </button>
                </div>
                <div className="ctxRows">
                  {filtered.map((r) => (
                    <button
                      key={r.id}
                      aria-pressed={r.id === draft?.id}
                      onClick={() => {
                        if (discard()) void run(() => select(r));
                      }}
                    >
                      <span>{r.title}</span>
                      <em data-active={r.status === "채택"}>{r.status}</em>
                    </button>
                  ))}
                </div>
              </div>
              <div className="ctxEdit" tabIndex={0} key={generation}>
                {draft ? (
                  <>
                    <label>
                      제목
                      <input
                        value={draft.title}
                        onChange={(e) => change({ title: e.target.value })}
                      />
                    </label>
                    <LongText label="결정 내용" value={draft.body} change={body=>change({body})}/>
                    <div className="ctxRow">
                      <select
                        aria-label="결정 상태"
                        disabled={!!draft.successor || !!draft.replaces}
                        value={draft.status}
                        onChange={(e) => change({ status: e.target.value })}
                      >
                        {statuses.map((s) => (
                          <option disabled={s === "대체됨"} key={s}>
                            {s}
                          </option>
                        ))}
                      </select>
                      {draft.id && <time>수정 {stamp(draft.updated_at)}</time>}
                    </div>
                    {rows
                      .filter(
                        (r) =>
                          r.id === draft.successor ||
                          (r.successor === draft.id && draft.id),
                      )
                      .map((r) => (
                        <button
                          key={r.id}
                          onClick={() => {
                            if (discard()) void run(() => select(r));
                          }}
                        >
                          {r.id === draft.successor ? "대체 결정" : "이전 결정"}{" "}
                          · {r.title}
                        </button>
                      ))}
                    {draft.replaces && (
                      <p>
                        대체할 결정 ·{" "}
                        {rows.find((r) => r.id === draft.replaces)?.title}
                      </p>
                    )}
                    <Links tasks={tasks} groups={groups} ids={draft.task_ids} change={task_ids=>change({task_ids})}/>
                    {([["background","alternatives","reason"],["risks"],["commits","files"]] as (keyof typeof extras)[][]).map(keys=>
                      <details key={keys[0]}>
                        <summary>{keys.map(k=>extras[k]).join(" · ")} {keys.some(k=>draft[k])?"● 작성됨":""}</summary>
                        {keys.map(k=><LongText key={k} label={extras[k]} rows={3} value={draft[k]} change={v=>change({[k]:v})}/>)}
                      </details>)}
                    <details>
                      <summary>이전 결정 대체 {draft.replaces?"● 선택됨":""}</summary>
                      {!draft.successor && (
                        <label>
                          채택 시 대체할 이전 결정
                          <select
                            value={draft.replaces || ""}
                            onChange={(e) =>
                              change({
                                replaces: e.target.value || undefined,
                                status: "채택",
                              })
                            }
                          >
                            <option value="">없음</option>
                            {rows
                              .filter(
                                (r) =>
                                  !r.successor &&
                                  !r.archived_at &&
                                  r.id !== draft.id,
                              )
                              .map((r) => (
                                <option key={r.id} value={r.id}>
                                  {r.title}
                                </option>
                              ))}
                          </select>
                        </label>
                      )}
                    </details>
                    {draft.id && (
                      <details>
                        <summary>변경 이력 · {history.length}건</summary>
                        <time>
                          생성 {stamp(draft.created_at)} · 결정{" "}
                          {stamp(draft.decided_at)}
                        </time>
                        {history.map((e) => (
                          <details key={e.sequence}>
                            <summary>
                              #{e.sequence} {e.action} · {stamp(e.recorded_at)}
                            </summary>
                            <p>
                              {e.snapshot.title} · {e.snapshot.status}
                            </p>
                            <pre>{e.snapshot.body}</pre>
                            {Object.entries(extras).map(
                              ([k, label]) =>
                                e.snapshot[k as keyof typeof extras] && (
                                  <p key={k}>
                                    {label} ·{" "}
                                    {e.snapshot[k as keyof typeof extras]}
                                  </p>
                                ),
                            )}
                            {e.snapshot.task_ids.map((id) => (
                              <p key={id}>↳ {name(id)}</p>
                            ))}
                            {e.snapshot.successor && (
                              <p>
                                대체 결정 ·{" "}
                                {
                                  rows.find(
                                    (r) => r.id === e.snapshot.successor,
                                  )?.title
                                }
                              </p>
                            )}
                          </details>
                        ))}
                      </details>
                    )}
                    <div className="actions">
                      <button onClick={()=>{if(discard())edit(undefined)}}>취소</button>
                      {draft.id && (
                        <button
                          disabled={dirty}
                          onClick={() => run(() => save(!draft.archived_at))}
                        >
                          {draft.archived_at ? "복원" : "보관"}
                        </button>
                      )}
                      {draft.id && !draft.successor && !draft.archived_at && (
                        <button
                          onClick={() => {
                            if (discard())
                              void run(() =>
                                select({
                                  ...empty,
                                  replaces: draft.id,
                                  status: "채택",
                                  task_ids: draft.task_ids,
                                }),
                              );
                          }}
                        >
                          새 결정으로 대체
                        </button>
                      )}
                      <button
                        className="primary"
                        disabled={!draft.title.trim() || !draft.body.trim()}
                        onClick={() => run(() => save(!!draft.archived_at))}
                      >
                        결정 저장
                      </button>
                    </div>
                  </>
                ) : (
                  <p>결정을 선택하거나 새 결정을 작성하세요.</p>
                )}
              </div>
            </div>
          ))}
      </div></div>
    </dialog>
  );
  return { panel: createPortal(panel, document.body), open, rows };
}
const choices = {
  ...profileFields,
  progress: "전체·필수 진행률",
  active: "진행 및 확인·검토",
  recent: "최근 완료",
  next: "다음 작업 후보",
  hold: "보류",
  decisions: "현재 유효한 결정",
  roadmap: "전체 로드맵",
  history: "과거 변경 이력",
};
function Handoff({
  project,
  groups,
  taskChoices,
  run,
  notify,
}: {
  project: string;
  groups: Category[];
  taskChoices: { name: string; id: string }[];
  run: (fn: () => Promise<void>) => void;
  notify: (s: string) => void;
}) {
  const [preset, choose] = useState("standard");
  const [scope, setScope] = useState("all");
  const [ids, select] = useState<string[]>([]);
  const [sections, include] = useState(Object.keys(choices).slice(0, -2));
  const [flags, check] = useState<string[]>([]);
  const [recent, setRecent] = useState(5);
  const [limit, setLimit] = useState(10);
  const [text, preview] = useState("");
  const options = {
    preset,
    scope,
    ids,
    sections,
    recent,
    limit,
    private: flags.includes("private"),
    notes: flags.includes("notes"),
    changes: flags.includes("changes"),
  };
  async function save() {
    const res = await fetch("/api/data/export/" + project, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ handoff: options, text }),
    });
    if (!res.ok) throw Error((await res.json()).detail);
    if (res.status === 204) return;
    if (res.status === 200) {
      const a = document.createElement("a");
      a.download = "HANDOFF.md";
      a.href = URL.createObjectURL(await res.blob());
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    }
    notify("HANDOFF.md 저장 요청 완료");
  }
  if (text)
    return (
      <>
        <div className="ctxRow">
          <button
            onClick={() => {
              preview("");
              notify("");
            }}
          >
            <ArrowLeft />
            설정
          </button>
          <time title="문자 종류에 따른 추정치로 모델에 따라 달라집니다">
            Markdown · {Array.from(text).length.toLocaleString()}자 · 약{" "}
            {Math.ceil(
              Array.from(text).reduce(
                (n, c) => n + (c.charCodeAt(0) < 128 ? 0.3 : 1),
                0,
              ),
            ).toLocaleString()}{" "}
            토큰 (추정)
          </time>
          <button
            onClick={() =>
              run(async () => {
                await navigator.clipboard.writeText(text);
                notify("클립보드 복사 완료");
              })
            }
          >
            <Copy />
            복사
          </button>
          <button className="primary" onClick={() => run(save)}>
            <Download />
            HANDOFF.md 저장
          </button>
        </div>
        <textarea
          className="ctxPreview"
          aria-label="인계 문서 미리보기"
          readOnly
          value={text}
        />
      </>
    );
  return (
    <>
      <h3>인계 문서 구성</h3>
      <div className="ctxRow">
        {[
          ["brief", "간략"],
          ["standard", "표준"],
          ["detail", "상세"],
          ["custom", "사용자 지정"],
        ].map(([k, v]) => (
          <button key={k} aria-pressed={preset === k} onClick={() => choose(k)}>
            {v}
          </button>
        ))}
      </div>
      <p>
        {
          {
            brief:
              "진행률과 현재 작업, 최근 완료, 다음 작업 후보를 요약합니다.",
            standard:
              "프로젝트 정보, 진행 상황, 주요 결정과 다음 작업을 전달합니다.",
            detail: "표준 항목에 전체 로드맵과 시간순 변경 이력을 추가합니다.",
            custom: "전달할 항목을 직접 선택하세요.",
          }[preset]
        }
      </p>
      {preset === "custom" && (
        <Checks
          items={Object.entries(choices).map(([id, name]) => ({ id, name }))}
          ids={sections}
          change={include}
        />
      )}
      <div className="ctxGrid three">
        <label>
          대상 범위
          <select
            value={scope}
            onChange={(e) => {
              setScope(e.target.value);
              select([]);
            }}
          >
            <option value="all">프로젝트 전체</option>
            <option value="groups">카테고리 선택</option>
            <option value="tasks">작업 선택</option>
          </select>
        </label>
        <label>
          최근 완료 개수
          <input
            type="number"
            min={0}
            max={500}
            value={recent}
            onChange={(e) => setRecent(+e.target.value)}
          />
        </label>
        <label>
          유효한 결정 개수
          <input
            type="number"
            min={0}
            max={500}
            disabled={preset === "brief"}
            value={limit}
            onChange={(e) => setLimit(+e.target.value)}
          />
        </label>
      </div>
      {scope !== "all" && (
        <Checks
          items={scope === "groups" ? groups : taskChoices}
          ids={ids}
          change={select}
        />
      )}
      <h3>민감 정보 포함</h3>
      <Checks
        items={[
          { id: "private", name: "로컬 경로" },
          { id: "notes", name: "로드맵 설명·메모 및 결정 배경" },
          { id: "changes", name: "이력 내 상세 변경값" },
        ]}
        ids={flags}
        change={check}
      />
      <p>
        원본 가져오기 문서와 휴지통은 제외합니다. 경로 숨김은 일반적인 절대
        경로에 적용됩니다. 공유 전 직접 확인하세요.
      </p>
      <div className="actions">
        <button
          className="primary"
          disabled={scope !== "all" && !ids.length}
          onClick={() =>
            run(async () =>
              preview(
                await api<string>(
                  "/api/data/handoff/" + project,
                  "POST",
                  options,
                ),
              ),
            )
          }
        >
          인계 문서 미리보기
        </button>
      </div>
    </>
  );
}
