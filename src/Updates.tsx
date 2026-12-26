import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ArrowUpCircle, ExternalLink, RefreshCw, X } from "lucide-react";
import { api } from "./editor";
import "./updates.css";

type State = {
  current: string;
  latest: string;
  checked: string;
  notes: string;
  auto: boolean;
  skipped: string;
  available: boolean;
  notify: boolean;
};
const endpoint = "/api/updates";
const display = (tag: string) => tag ? "v" + tag.replace(/^v/, "") : "없음";

export function Updates() {
  const dialog = useRef<HTMLDialogElement>(null);
  const [state, set] = useState<State>();
  const [busy, wait] = useState(false);
  const [notice, show] = useState(false);
  const [message, say] = useState("");
  const [error, fail] = useState("");

  async function check(startup = false) {
    wait(true);
    fail("");
    say("");
    try {
      const result = await api<State>(endpoint + "/check" + (startup ? "?startup=true" : ""), "POST");
      set(result);
      show(result.notify && !dialog.current?.open);
      if (!startup) say(result.available ? "새 정식 버전이 있습니다." : "확인 시점에 더 높은 정식 버전이 없습니다.");
    } catch (e) {
      if (!startup) fail((e as Error).message);
    } finally {
      wait(false);
    }
  }

  useEffect(() => {
    api<State>(endpoint).then(initial => {
      set(initial);
      if (initial.auto) void check(true);
    }).catch(() => fail("업데이트 설정을 읽지 못했습니다."));
  }, []);

  async function configure(change: {auto?: boolean; skip?: string}) {
    fail("");
    wait(true);
    try {
      set(await api<State>(endpoint, "PUT", change));
      if (change.skip) show(false);
    } catch (e) { fail((e as Error).message); }
    finally { wait(false); }
  }
  async function open(release = false) {
    try {
      await api(endpoint + "/open" + (release ? "?release=true" : ""), "POST");
      show(false);
    } catch { fail("기본 브라우저를 열지 못했습니다."); }
  }
  function dismiss() {
    show(false);
    dialog.current?.close();
  }

  const offer = state?.available && <>
    <div className="upVersion">{display(state.current)} → {display(state.latest)}</div>
    <div className="upNotes">{state.notes || "변경 내역은 공식 Release 페이지에서 확인하세요."}</div>
    <div className="upButtons">
      <button className="primary" onClick={() => open(true)}><ExternalLink/>지금 다운로드</button>
      <button onClick={dismiss}>나중에</button>
      {state.skipped !== state.latest && <button disabled={busy}
        onClick={() => configure({ skip: state.latest })}>이 버전 건너뛰기</button>}
    </div>
    <p>다운로드는 기본 브라우저에서 직접 진행합니다.</p>
  </>;

  return <>
    <button title="프로그램 버전" aria-label="프로그램 정보 및 업데이트"
      className="upTrigger" onClick={() => { show(false); dialog.current?.showModal(); }}>
      <ArrowUpCircle/>{display(state?.current || "1.5.2")}
    </button>
    {createPortal(<>
      {notice && <div className="upBox upNotice" role="region" aria-label="새 정식 버전">
        <div className="bar"><strong>새 정식 버전이 있습니다</strong>
          <button aria-label="알림 닫기" onClick={dismiss}><X/></button></div>
        {offer}
        {error && <p role="alert">{error}</p>}
      </div>}
      <dialog className="upBox" ref={dialog} aria-label="프로그램 정보 및 업데이트" onClose={() => say("")}>
        <div className="bar"><h3>프로그램 정보 및 업데이트</h3>
          <button aria-label="업데이트 닫기" onClick={dismiss}><X/></button></div>
        <dl>
          <dt>현재 버전</dt><dd>Project Planner {display(state?.current || "1.5.2")}</dd>
          <dt>마지막 확인 정식 버전</dt><dd>{display(state?.latest || "")}</dd>
          <dt>마지막 확인 성공</dt><dd>{state?.checked ? new Date(state.checked).toLocaleString("ko-KR") : "확인 기록 없음"}</dd>
          <dt>건너뛴 버전</dt><dd>{display(state?.skipped || "")}
            {state?.skipped && <button disabled={busy} onClick={() => configure({ skip: "" })}>초기화</button>}</dd>
        </dl>
        <label><input type="checkbox" disabled={!state || busy} checked={!!state?.auto}
          onChange={e => configure({ auto: e.target.checked })}/>실행 시 자동 확인</label>
        <p>24시간에 한 번까지 GitHub에 정식 버전을 조회합니다. 작업 데이터는 전송하지 않습니다.</p>
        <div className="upButtons">
          <button className="primary" disabled={busy} onClick={() => check()}><RefreshCw/>{busy ? "확인 중…" : "업데이트 확인"}</button>
          <button onClick={() => open()}><ExternalLink/>공식 Release 페이지</button>
        </div>
        {error && <p role="alert">{error}</p>}
        {message && <p role="status">{message}</p>}
        {offer}
      </dialog>
    </>, document.body)}
  </>;
}
