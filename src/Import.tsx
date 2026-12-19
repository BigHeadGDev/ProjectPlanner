import { useEffect, useState, useRef } from "react";
import {
  FileUp,
  X,
  FileText,
  History,
  ChevronRight,
  Check,
} from "lucide-react";
import { api, labels, dates } from "./editor";
import { states, display } from "./management";
import { type Category } from "./Roadmap";
import "./import.css";

type Project = { id: string; name: string };
type Choice = {
  append_notes?: boolean;
  group?: string;
  name?: string;
  status?: string;
  kind?: string;
  link?: string;
  skip?: boolean;
};
type Input = {
  session: string;
  project: string | null;
  name: string;
  filename: string;
  source: string;
  columns: Record<string, string[]>;
  choices: Record<string, Choice>;
};
type RecordTask = {
  id: string;
  title: string;
  code: string;
  archived_at: string | null;
  deleted_at: string | null;
};
type Item = {
  notes?: string[];
  index: number;
  heading: string;
  parents: string[];
  raw: Record<string, string>;
  fields: Record<string, string>;
  type: string;
  group: string;
  name: string;
  code: string;
  target: string | null;
  candidates: string[];
  reasons: string[];
  diff: Record<string, [string | null, string | null]>;
};
type Preview = {
  token: string;
  rows: Item[];
  groups: Category[];
  tables: { header: string[]; fields: string[] }[];
  tasks: RecordTask[];
};
type Original = { id: string; filename: string; imported_at: string };
const names: Record<string, string> = {
  ...labels,
  ...dates,
  category: "카테고리",
  uuid: "UUID",
  parent_code: "상위 ID",
  parent_id: "상위 작업",
};
const columns = Object.entries(names).filter(
  ([key]) =>
    ![
      "parent_id",
      "category_id",
      "archived_at",
      "deleted_at",
      "updated_at",
    ].includes(key),
);
const types = ["신규", "변경", "변경 없음", "충돌", "제외"];
const root = "/api/imports";
const message = (e: unknown) =>
  e instanceof Error ? e.message : "불러올 수 없습니다.";

export function ImportDialog({
  projects,
  target,
  close,
}: {
  projects: Project[];
  target?: string;
  close: () => void;
}) {
  const modal = useRef<HTMLDialogElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const [doc, set] = useState<Input>({
    session: crypto.randomUUID(),
    filename: "",
    source: "",
    name: "",
    project: target ?? null,
    choices: {},
    columns: {},
  });
  const [preview, show] = useState<Preview>();
  const [error, fail] = useState("");
  const [processing, lock] = useState(false);
  const [only, filter] = useState(false);
  const [expanded, expand] = useState(-1);
  const [source, read] = useState<string | null>(null);
  const [history, logs] = useState<Original[]>([]);
  const [waiting, wait] = useState(false);
  useEffect(() => {
    modal.current?.showModal();
  }, []);
  useEffect(() => {
    let live = true;
    logs([]);
    if (doc.project)
      api<Original[]>(root + "/" + doc.project)
        .then((rows) => {
          if (live) logs(rows);
        })
        .catch((e) => {
          if (live) fail(message(e));
        });
    return () => {
      live = false;
    };
  }, [doc.project]);
  useEffect(() => {
    if (!doc.filename) return;
    let live = true;
    wait(true);
    const timer = setTimeout(() => {
      api<Preview>(root + "/preview", "POST", doc)
        .then((data) => {
          if (live) {
            show(data);
            fail("");
          }
        })
        .catch((e) => {
          if (live) {
            show(undefined);
            fail(message(e));
          }
        })
        .finally(() => {
          if (live) wait(false);
        });
    }, 180);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [doc]);
  function change(patch: Partial<Input>) {
    wait(true);
    fail("");
    set((old) => ({ ...old, ...patch }));
  }
  async function file(f?: File) {
    if (!f) return;
    try {
      const text = new TextDecoder("utf-8", {
        fatal: true,
        ignoreBOM: true,
      }).decode(await f.arrayBuffer());
      show(undefined);
      expand(-1);
      filter(false);
      read(null);
      change({
        filename: f.name,
        source: text,
        name: f.name.replace(/\.[^.]+$/, "").slice(0, 80),
        session: crypto.randomUUID(),
        choices: {},
        columns: {},
      });
    } catch {
      fail("UTF-8 Markdown 파일을 선택하세요.");
    }
  }
  async function apply() {
    if (!preview || waiting || processing) return;
    lock(true);
    try {
      await api(root + "/apply", "POST", { ...doc, token: preview.token });
      window.location.reload();
    } catch (e) {
      fail(message(e));
      lock(false);
    }
  }
  const rows = preview?.rows ?? [];
  const count = (type: string) => rows.filter((r) => r.type === type).length;
  const selected = rows.length - count("제외") - count("충돌");
  const groups = new Map(preview?.groups.map((g) => [g.code, g.name]));
  rows.forEach((r) => groups.set(r.group, r.name));
  function bulk(mode: "none" | "normal" | "all") {
    const choices = { ...doc.choices };
    for (const r of rows)
      choices[r.index] = {
        ...choices[r.index],
        skip: mode === "none" || (mode === "normal" && !!r.reasons.length),
      };
    change({ choices });
  }
  function value(key: string, v: string | null) {
    if (!v) return "—";
    if (key === "category_id")
      return preview?.groups.find((g) => g.id === v)?.name ?? "새 카테고리";
    if (key === "parent_id")
      return preview?.tasks.find((t) => t.id === v)?.title ?? "새 상위 작업";
    return key === "status" ? display(v) : v;
  }
  return (
    <dialog
      className="importer"
      data-applying={processing}
      ref={modal}
      onCancel={(e) => {
        e.preventDefault();
        if (!processing) close();
      }}
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        if (!processing) void file(e.dataTransfer.files[0]);
      }}
    >
      <div className="bar">
        <strong>
          <FileUp size={20} />
          Markdown 가져오기
        </strong>
        <button disabled={processing} title="닫기" onClick={close}>
          <X />
        </button>
      </div>
      <div className="destination">
        <select
          aria-label="대상 프로젝트"
          value={doc.project ?? ""}
          onChange={(e) => {
            show(undefined);
            expand(-1);
            read(null);
            filter(false);
            change({ project: e.target.value || null, choices: {} });
          }}
        >
          <option value="">새 프로젝트</option>
          {projects.map((p) => (
            <option value={p.id} key={p.id}>
              {p.name}
            </option>
          ))}
        </select>
        {!doc.project && (
          <input
            aria-label="새 프로젝트 이름"
            placeholder="새 프로젝트 이름"
            maxLength={80}
            value={doc.name}
            onChange={(e) => change({ name: e.target.value })}
          />
        )}
        <input
          ref={picker}
          hidden
          type="file"
          accept=".md,.markdown,.txt"
          onChange={(e) => {
            void file(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
        {doc.filename && (
          <>
            <button onClick={() => picker.current?.click()}>
              <FileText />
              <span>{doc.filename}</span>
            </button>
            <button onClick={() => read(source === null ? doc.source : null)}>
              {source === null ? "원문 보기" : "미리보기"}
            </button>
          </>
        )}
        {!!history.length && (
          <>
            <History size={16} />
            <select
              aria-label="이전 원문"
              value=""
              onChange={async (e) => {
                const id = e.target.value;
                if (id)
                  try {
                    read(
                      await api<string>(root + "/" + doc.project + "/" + id),
                    );
                  } catch (e) {
                    fail(message(e));
                  }
              }}
            >
              <option value="">이전 원문 열기</option>
              {history.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.filename} ·{" "}
                  {new Date(h.imported_at).toLocaleString("ko-KR")}
                </option>
              ))}
            </select>
          </>
        )}
      </div>
      {error && (
        <div role="alert">
          {error}
          <button onClick={() => change({})}>다시 분석</button>
        </div>
      )}
      {source !== null ? (
        <div className="raw">
          <button onClick={() => read(null)}>원문 닫기</button>
          <pre>{source}</pre>
        </div>
      ) : !doc.filename ? (
        <button className="dropzone" onClick={() => picker.current?.click()}>
          <FileUp />
          Markdown 파일을 놓거나 클릭하여 선택하세요
          <small>
            UTF-8 · 로컬에서 분석하며 승인 전에는 저장하지 않습니다.
          </small>
        </button>
      ) : !preview ? (
        <p>문서를 분석합니다.</p>
      ) : (
        <>
          {!!preview.tables.length && (
            <details className="mapping">
              <summary>표 열 매핑 · {preview.tables.length}개 표</summary>
              {preview.tables.map((t, i) => (
                <div key={i}>
                  <b>표 {i + 1}</b>
                  {t.header.map((h, j) => (
                    <label key={j}>
                      {h}
                      <select
                        value={t.fields[j] || ""}
                        onChange={(e) => {
                          const fields = [...t.fields];
                          fields[j] = e.target.value;
                          expand(-1);
                          filter(false);
                          change({
                            columns: { ...doc.columns, [i]: fields },
                            choices: {},
                          });
                        }}
                      >
                        <option value="">무시</option>
                        {columns.map(([k, v]) => (
                          <option key={k} value={k}>
                            {v}
                          </option>
                        ))}
                      </select>
                    </label>
                  ))}
                </div>
              ))}
              <small>
                제목 열을 지정하면 작업 표로 읽습니다. 열 변경 시 항목별 선택이
                초기화됩니다.
              </small>
            </details>
          )}
          <div className="counts">
            {types.map((t) => (
              <span key={t} data-type={t}>
                {t} <b>{count(t)}</b>
              </span>
            ))}
            <button aria-pressed={only} onClick={() => filter(!only)}>
              {only && <Check />}충돌만 보기
            </button>
          </div>
          <div className="review">
            <div className="importline legend">
              <span>선택</span>
              <span>분석</span>
              <span>작업 ID</span>
              <span>작업 · 클릭하여 비교 및 매핑</span>
              <span>카테고리</span>
              <span>상태</span>
            </div>
            {!rows.length && (
              <article>
                인식된 작업이 없습니다. 원문과 표 열 매핑을 확인하세요.
              </article>
            )}
            {rows
              .filter((r) => !only || r.type === "충돌")
              .map((r) => {
                const choice = doc.choices[r.index] ?? {};
                const edit = (v: Choice) =>
                  change({
                    choices: { ...doc.choices, [r.index]: { ...choice, ...v } },
                  });
                const open = expanded === r.index;
                const candidates = preview.tasks.filter((t) =>
                  r.candidates.includes(t.id),
                );
                const other = preview.tasks.filter(
                  (t) => !r.candidates.includes(t.id),
                );
                const opt = (t: RecordTask) => (
                  <option value={t.id} key={t.id}>
                    {t.code} · {t.title}
                    {t.deleted_at
                      ? " (휴지통)"
                      : t.archived_at
                        ? " (보관)"
                        : ""}
                  </option>
                );
                return (
                  <div key={r.index} data-type={r.type}>
                    <div className="importline">
                      <input
                        type="checkbox"
                        aria-label={r.raw.title + " 선택"}
                        checked={!choice.skip}
                        onChange={(e) => edit({ skip: !e.target.checked })}
                      />
                      <span className="flag">{r.type}</span>
                      <span title={r.code}>{r.code || "자동"}</span>
                      <button
                        aria-expanded={open}
                        onClick={() => expand(open ? -1 : r.index)}
                      >
                        <ChevronRight />
                        <span>
                          {r.parents.length
                            ? "↳ ".repeat(r.parents.length)
                            : ""}
                          {r.raw.title}
                        </span>
                        {r.notes && <i>메모 후보</i>}
                      </button>
                      <span>
                        {r.group} · {r.name}
                      </span>
                      <span>
                        {display(
                          r.fields.status || (r.type === "신규" ? "예정" : ""),
                        ) || "유지"}
                      </span>
                    </div>
                    {open && (
                      <div className="compare">
                        <div>
                          <small>{r.heading} · 원본 속성</small>
                          <p>
                            {Object.entries(r.raw)
                              .map(([k, v]) => (names[k] || k) + " " + v)
                              .join(" · ")}
                          </p>
                          {!!r.reasons.length && (
                            <p className="warning">{r.reasons.join(" · ")}</p>
                          )}
                          {r.notes && (
                            <div className="noteProposal">
                              <label>
                                <input
                                  type="checkbox"
                                  checked={choice.append_notes ?? false}
                                  onChange={(e) =>
                                    edit({ append_notes: e.target.checked })
                                  }
                                />
                                기존 메모에 부연 설명 추가
                              </label>
                              <p>{r.notes.join("\n")}</p>
                            </div>
                          )}
                          {!r.target && candidates.length > 0 && (
                            <p>
                              중복 후보 ·{" "}
                              {candidates
                                .map(
                                  (t) =>
                                    t.code +
                                    " " +
                                    t.title +
                                    (t.deleted_at
                                      ? " (휴지통)"
                                      : t.archived_at
                                        ? " (보관)"
                                        : ""),
                                )
                                .join(", ")}
                            </p>
                          )}
                          {r.target && (
                            <small>
                              기존 연결 ·{" "}
                              {
                                preview.tasks.find((t) => t.id === r.target)
                                  ?.code
                              }
                            </small>
                          )}
                          {Object.entries(r.diff).map(([k, [a, b]]) => (
                            <p key={k}>
                              <time>{names[k]}</time> {value(k, a)} →{" "}
                              {k === "category_id" ? r.name : value(k, b)}
                            </p>
                          ))}
                        </div>
                        <div className="choices">
                          <label>
                            처리 방법
                            <select
                              value={choice.link || ""}
                              onChange={(e) =>
                                edit({ link: e.target.value, skip: false })
                              }
                            >
                              <option value="">자동 대조</option>
                              <option value="new">신규 생성</option>
                              {!!candidates.length && (
                                <optgroup label="중복 후보">
                                  {candidates.map(opt)}
                                </optgroup>
                              )}
                              {!!other.length && (
                                <optgroup label="기존 작업 연결">
                                  {other.map(opt)}
                                </optgroup>
                              )}
                            </select>
                          </label>
                          <label>
                            카테고리 코드
                            <input
                              list="category-list"
                              placeholder={r.group}
                              value={choice.group ?? r.group}
                              onChange={(e) =>
                                edit({
                                  group: e.target.value.toUpperCase(),
                                  name: "",
                                })
                              }
                            />
                          </label>
                          <label>
                            카테고리 이름
                            <input
                              disabled={preview.groups.some(
                                (g) => g.code === r.group,
                              )}
                              value={choice.name ?? r.name}
                              placeholder={r.name}
                              onChange={(e) => edit({ name: e.target.value })}
                            />
                          </label>
                          <label>
                            상태
                            <select
                              value={choice.status || ""}
                              onChange={(e) => edit({ status: e.target.value })}
                            >
                              <option value="">자동 매핑</option>
                              {states.map((v) => (
                                <option key={v} value={v}>
                                  {display(v)}
                                </option>
                              ))}
                            </select>
                          </label>
                          <label>
                            작업 성격
                            <select
                              value={choice.kind || ""}
                              onChange={(e) => edit({ kind: e.target.value })}
                            >
                              <option value="">자동 매핑</option>
                              {["필수", "선택", "후보"].map((v) => (
                                <option key={v}>{v}</option>
                              ))}
                            </select>
                          </label>
                          <small>
                            같은 코드는 한 카테고리로 합칩니다. 분리하려면 새
                            영문 코드를 입력하세요. 선택을 해제하면 제외됩니다.
                          </small>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
          </div>
          <datalist id="category-list">
            {[...groups].map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </datalist>
        </>
      )}
      <div className="importfoot">
        {preview && source === null && (
          <>
            <button onClick={() => bulk("normal")}>정상 항목만 선택</button>
            <button onClick={() => bulk("all")}>전체 선택</button>
            <button onClick={() => bulk("none")}>전체 해제</button>
          </>
        )}
        <button disabled={processing} onClick={close}>
          취소
        </button>
        <button
          className="primary"
          disabled={
            processing ||
            waiting ||
            !!error ||
            !selected ||
            !!count("충돌") ||
            (!doc.project && !doc.name.trim()) ||
            source !== null
          }
          onClick={apply}
        >
          {processing
            ? "저장 중…"
            : waiting && doc.filename
              ? "분석 중…"
              : selected + "개 승인 적용"}
        </button>
      </div>
    </dialog>
  );
}
