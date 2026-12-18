import { useRef, useState } from "react";
import {
  Check,
  Minus,
  ChevronDown,
  ChevronRight,
  ArrowUp,
  ArrowDown,
  Plus,
  Pencil,
  Ellipsis,
  ChevronsDownUp,
  ChevronsUpDown,
} from "lucide-react";
import { api, values, type Task } from "./editor";

export type Category = {
  id: string;
  name: string;
  code: string;
  position: number;
};
export const states = [
  "예정",
  "진행 중",
  "확인 필요",
  "검토 중",
  "완료",
  "보류",
  "취소",
];
export const display = (s: string) => (s === "예정" ? "미시작" : s);
const cycle: Record<string, string> = {
  예정: "진행 중",
  "진행 중": "완료",
  완료: "예정",
};
type Props = {
  url: string;
  groups: Category[];
  items: Task[];
  tab: number;
  selected?: string;
  open: (task: Task) => void;
  sync: (task: Task) => void;
  latest: (task: Task) => Task;
  transition: (fn: () => Promise<void>) => Promise<boolean>;
  append: (task: Task) => void;
  rename: (group: Category) => void;
  replace: (group: Category) => void;
};
function Arrows({
  index,
  size,
  move,
}: {
  index: number;
  size: number;
  move: (by: number) => void;
}) {
  return (
    <div className="arrows">
      <button title="위로 이동" disabled={!index} onClick={() => move(-1)}>
        <ArrowUp />
      </button>
      <button
        title="아래로 이동"
        disabled={index === size - 1}
        onClick={() => move(1)}
      >
        <ArrowDown />
      </button>
    </div>
  );
}

function Inline({
  group,
  add,
}: {
  group: Category;
  add: (id: string, title: string) => Promise<boolean>;
}) {
  const field = useRef<HTMLInputElement>(null);
  const token = useRef("");
  const [saving, set] = useState(false);
  return (
    <form
      className="inline"
      onSubmit={async (e) => {
        e.preventDefault();
        const input = field.current!;
        if (saving || !input.value.trim()) return;
        token.current ||= crypto.randomUUID();
        set(true);
        if (await add(token.current, input.value.trim())) {
          input.value = "";
          token.current = "";
        }
        set(false);
      }}
    >
      <Plus />
      <input
        autoFocus
        ref={field}
        readOnly={saving}
        aria-label={group.code + " 작업 추가"}
        placeholder="작업 제목 입력 후 Enter"
        onKeyDown={(e) => {
          if (e.key === "Enter" && e.nativeEvent.isComposing)
            e.preventDefault();
        }}
      />
    </form>
  );
}

export function Roadmap({
  url,
  groups,
  items,
  tab,
  selected,
  open,
  sync,
  latest,
  transition,
  append,
  rename,
  replace,
}: Props) {
  const [fold, setFold] = useState<string[]>([]);
  const [adding, addTo] = useState("");
  const [hide, setHide] = useState(false);
  const all = groups.every((g) => fold.includes(g.id));
  const byId = new Map(items.map((t) => [t.id, t]));
  function indent(t: Task) {
    let depth = 0;
    let parent = t.parent_id;
    while (parent && depth < 6) {
      depth++;
      parent = byId.get(parent)?.parent_id ?? null;
    }
    return depth * 14;
  }
  function status(task: Task, state: string) {
    void transition(async () => {
      const t = latest(task);
      sync(
        await api<Task>(url + "/" + t.id, "PUT", {
          revision: t.revision,
          event: crypto.randomUUID(),
          action: "edit",
          fields: { ...values(t), status: state },
        }),
      );
    });
  }
  function swap(first: string, second: string, group = false) {
    void transition(async () => {
      const body = { first, second };
      if (group)
        (await api<Category[]>(url + "/categories/swap", "POST", body)).forEach(
          replace,
        );
      else (await api<Task[]>(url + "/swap", "POST", body)).forEach(sync);
    });
  }
  return (
    <>
      {!!groups.length && !tab && (
        <div className="tools">
          <button aria-pressed={hide} onClick={() => setHide(!hide)}>
            <span>{hide && <Check size={13} />}</span>완료 숨기기
          </button>
          <button onClick={() => setFold(all ? [] : groups.map((g) => g.id))}>
            {all ? <ChevronsUpDown /> : <ChevronsDownUp />}
            {all ? "전체 펼치기" : "전체 접기"}
          </button>
        </div>
      )}
      {groups.map((g, i) => {
        const rows = items
          .filter((t) => t.category_id === g.id)
          .sort((a, b) => a.position - b.position);
        if (tab && !rows.length) return null;
        const done = rows.filter((t) => t.status === "완료").length;
        const list = rows.filter((t) => tab || !hide || t.status !== "완료");
        const closed = fold.includes(g.id);
        return (
          <div className="group" key={g.id}>
            <div className="ghead">
              <button
                className="disclose"
                aria-expanded={!closed}
                onClick={() =>
                  setFold(
                    closed ? fold.filter((k) => k !== g.id) : [...fold, g.id],
                  )
                }
              >
                {closed ? <ChevronRight /> : <ChevronDown />}
                <span>{g.name}</span>
                <em>{g.code}</em>
                <time>
                  {done} / {rows.length}
                </time>
              </button>
              {!tab && (
                <>
                  <Arrows
                    index={i}
                    size={groups.length}
                    move={(by) => swap(g.id, groups[i + by].id, true)}
                  />
                  <button title="카테고리 이름 변경" onClick={() => rename(g)}>
                    <Pencil />
                  </button>
                  <button
                    className="add"
                    title="작업 추가"
                    onClick={() => {
                      setFold(fold.filter((k) => k !== g.id));
                      addTo(adding === g.id && !closed ? "" : g.id);
                    }}
                  >
                    <Plus />
                    작업 추가
                  </button>
                </>
              )}
            </div>
            <div hidden={closed}>
              {list.map((t, j) => (
                <div
                  key={t.id}
                  className="taskrow"
                  data-selected={t.id === selected}
                  data-state={t.status}
                  style={
                    t.parent_id ? { paddingLeft: 6 + indent(t) } : undefined
                  }
                >
                  <button
                    className="check"
                    role="checkbox"
                    disabled={!!tab}
                    aria-checked={
                      t.status === "완료"
                        ? true
                        : t.status === "진행 중"
                          ? "mixed"
                          : false
                    }
                    aria-label={t.code + " " + display(t.status)}
                    title={display(t.status)}
                    onClick={() => status(t, cycle[t.status] ?? "진행 중")}
                  >
                    <span>
                      {t.status === "완료" ? (
                        <Check />
                      ) : t.status === "진행 중" ? (
                        <Minus />
                      ) : null}
                    </span>
                  </button>
                  <button className="tasklink" onClick={() => open(t)}>
                    <span title={t.code}>{t.code}</span>
                    <span title={t.title}>
                      {t.parent_id ? "↳ " : ""}
                      {t.title}
                    </span>
                    {(!cycle[t.status] || !!tab) && <i>{display(t.status)}</i>}
                  </button>
                  {!tab && (
                    <>
                      <Arrows
                        index={j}
                        size={list.length}
                        move={(by) => swap(t.id, list[j + by].id)}
                      />
                      <div className="pick">
                        <Ellipsis size={17} />
                        <select
                          aria-label={t.code + " 상태 선택"}
                          title="상태 선택"
                          value={t.status}
                          onChange={(e) => status(t, e.target.value)}
                        >
                          {states.map((s) => (
                            <option key={s} value={s}>
                              {display(s)}
                            </option>
                          ))}
                        </select>
                      </div>
                    </>
                  )}
                </div>
              ))}
              {!tab && adding === g.id && (
                <Inline
                  group={g}
                  add={(id, title) =>
                    transition(async () => {
                      append(
                        await api<Task>(url, "POST", {
                          id,
                          title,
                          category_id: g.id,
                        }),
                      );
                    })
                  }
                />
              )}
            </div>
          </div>
        );
      })}
    </>
  );
}
