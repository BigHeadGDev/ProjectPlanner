import { useState, useEffect, useRef } from "react";
import { CloudOff, FolderSync, FolderOpen, X } from "lucide-react";
import { api } from "./editor";
import { Browse } from "./Data";
import "./sync.css";

type Link = {
  root: string;
  folder: string;
  auto: number;
  decisions: number;
  success: string | null;
  notice: string;
  error: string;
  running: boolean;
  requested: number;
  version: number;
  synced: number;
  conflict: null | {
    token: string;
    name: string;
    actual: string | null;
    expected: string | null;
  };
  manifest: Record<string, { success?: string; pending?: string }>;
};
type Links = Record<string, Link>;
const date = (s?: string | null) =>
  s ? new Date(s).toLocaleString("ko-KR") : "없음";
function Target({
  kind,
  link,
  send,
  busy,
}: {
  kind: string;
  link?: Link;
  send: (body: object) => void;
  busy: boolean;
}) {
  const [root, setRoot] = useState(link?.root || "");
  const [auto, setAuto] = useState(!!link?.auto);
  const [decisions, include] = useState(!!link?.decisions);
  const ai = kind === "ai",
    changed =
      root !== link?.root ||
      auto !== !!link?.auto ||
      decisions !== !!link?.decisions;
  const c = link?.conflict;
  return (
    <fieldset disabled={busy}>
      <legend>{ai ? "프로젝트 폴더" : "ProjectRecords 루트"}</legend>
      <p>
        {ai
          ? ".planner 폴더에 현재 상태 · 로드맵 · tasks.json 생성"
          : "프로젝트 UUID 폴더에 같은 파일과 PROJECT.md · DECISIONS.md · 월별 작업 및 결정 이력 생성"}
      </p>
      {ai && (
        <label style={{ width: "auto", margin: 0, padding: "5px" }}>
          <input
            style={{ width: 16 }}
            type="checkbox"
            checked={decisions}
            onChange={(e) => include(e.target.checked)}
          />
          결정 기록 포함 · 해제해도 기존 파일은 남습니다
        </label>
      )}
      <div className="syncRow">
        <input
          aria-label={ai ? "프로젝트 경로" : "기록 경로"}
          value={root}
          placeholder="기존 로컬 폴더의 전체 경로 붙여넣기"
          onChange={(e) => setRoot(e.target.value)}
        />
        <Browse pick={setRoot} />
        <label>
          <input
            type="checkbox"
            checked={auto}
            onChange={(e) => setAuto(e.target.checked)}
          />
          자동 동기화
        </label>
        <button
          className="primary"
          disabled={!root.trim() || !changed}
          onClick={() => send({ action: "connect", root, auto, decisions })}
        >
          {link ? "설정 저장" : "연결"}
        </button>
      </div>
      {link ? (
        <>
          <p>{link.notice}</p>
          <div className="syncRow">
            <b>
              {link.error
                ? "중지"
                : link.running
                  ? "동기화 중"
                  : link.requested ||
                      (link.auto && link.version !== link.synced)
                    ? "대기 중"
                    : link.version !== link.synced
                      ? "미반영"
                      : "최신"}
            </b>
            <time>마지막 성공 · {date(link.success)}</time>
            <button
              disabled={changed || link.running}
              onClick={() => send({ action: "run" })}
            >
              지금 동기화
            </button>
            <button
              title="결과 폴더 열기"
              onClick={() => send({ action: "open" })}
            >
              <FolderOpen />
              열기
            </button>
            <button
              onClick={() => {
                if (confirm("기존 파일은 유지하고 연결을 해제할까요?"))
                  send({ action: "disconnect" });
              }}
            >
              연결 해제
            </button>
          </div>
          {link.error && <p role="alert">{link.error}</p>}
          {c && (
            <div className="syncRow">
              <time>
                관리 해시 {c.expected?.slice(0, 10) || "없음"} → 현재{" "}
                {c.actual?.slice(0, 10) || "없음"}
              </time>
              <button onClick={() => send({ action: "keep", token: c.token })}>
                외부 유지 · 자동 중지
              </button>
              <button
                onClick={() => {
                  if (
                    confirm(
                      c.name +
                        " 파일을 DB 기준으로 다시 생성할까요? 기존 파일이 있으면 같은 폴더에 .bak 사본을 남깁니다.",
                    )
                  )
                    send({ action: "replace", token: c.token });
                }}
              >
                보호 후 재생성
              </button>
            </div>
          )}
          <details>
            <summary>결과 파일 · {link.folder}</summary>
            {Object.entries(link.manifest).map(([file, m]) => (
              <p key={file}>
                {file} · {m.pending ? "쓰기 확인 필요" : "마지막 반영"} ·{" "}
                {date(m.success)}
              </p>
            ))}
          </details>
        </>
      ) : (
        <p>미연결</p>
      )}
    </fieldset>
  );
}
export function SyncSettings({
  direct,
  project,
  leave,
}: {
  direct?: () => void;
  project: string;
  leave: () => Promise<boolean>;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const box = dialog.current;
    if (!box || !direct) return;
    box.addEventListener("close", direct);
    box.showModal();
    return () => box.removeEventListener("close", direct);
  }, [direct]);
  const [links, set] = useState<Links>({});
  const [error, fail] = useState("");
  const [busy, lock] = useState(false);
  const url = "/api/projects/" + project + "/sync";
  const seq = useRef(0);
  async function load() {
    const ticket = ++seq.current;
    try {
      const data = await api<Links>(url);
      if (ticket === seq.current) set(data);
    } catch {
      fail("동기화 상태 확인 실패");
    }
  }
  useEffect(() => {
    void load();
    const id = setInterval(load, 2500);
    return () => clearInterval(id);
  }, [url]);
  async function send(kind: string, body: object) {
    lock(true);
    fail("");
    try {
      await api(url + "/" + kind, "POST", body);
    } catch (e) {
      fail(e instanceof Error ? e.message : "동기화 요청 실패");
    } finally {
      await load();
      lock(false);
    }
  }
  const warning = error || Object.values(links).some((l) => l.error);
  return (
    <>
      <button
        className="syncTrigger"
        onClick={async () => {
          if (await leave()) {
            fail("");
            await load();
            dialog.current?.showModal();
          }
        }}
      >
        {warning ? <CloudOff /> : <FolderSync />}
        {warning ? "동기화 확인" : "동기화"}
      </button>
      <dialog className="syncPanel" ref={dialog}>
        <div className="bar">
          <strong>파일 동기화</strong>
          <button title="닫기" onClick={() => dialog.current?.close()}>
            <X />
          </button>
        </div>
        <p>
          설명·메모가 포함됩니다. 기록에는 휴지통과 과거 변경값도 포함됩니다.
          비밀값을 적지 말고 공개 저장소의 추적 여부를 확인하세요.
        </p>
        <p>
          자동 생성 파일은 읽기 전용입니다. 경로 변경이나 연결 해제 시 기존
          파일은 유지됩니다.
        </p>
        {error && <p role="alert">{error}</p>}
        {["ai", "records"].map((kind) => (
          <Target
            key={
              kind +
              links[kind]?.root +
              links[kind]?.auto +
              links[kind]?.decisions
            }
            kind={kind}
            link={links[kind]}
            busy={busy}
            send={(body) => send(kind, body)}
          />
        ))}
      </dialog>
    </>
  );
}
