import { ExportMenu } from "./Data";
import { useRef, useState } from "react";
import {
  SlidersHorizontal,
  ListChecks,
  Check,
  Minus,
  ChevronDown,
  ChevronRight,
  ArrowUp,
  ArrowDown,
  Plus,
  Pencil,
  Archive,
  ArchiveRestore,
  Trash2,
  Undo2,
  FileUp,
  Copy,
  Info,
  Circle,
  FolderInput,
  ChevronsDownUp,
  ChevronsUpDown,
} from "lucide-react";
import { api, labels, values, type Task } from "./editor";

export type Category = {
  id: string;
  name: string;
  code: string;
  position: number;
};
import {
  options,
  display,
  states,
  leaves,
  progress,
  tags,
  sorts,
  compare,
  reorder,
  type Sort,
} from "./management";
const cycle: Record<string, string> = {
  예정: "진행 중",
  "진행 중": "완료",
  완료: "예정",
};
import { useMenu, type Item } from "./Menu";
type Props = {
  importFile: () => void;
  trashed: (rows: Task[]) => void;
  url: string;
  groups: Category[];
  items: Task[];
  universe: Task[];
  close: () => void;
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
  importFile,
  trashed,
  url,
  groups,
  items,
  universe,
  close,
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
  const storage = "fold:" + url + ":" + tab;
  const [savedFold, saveFold] = useState<string[]>(() =>
    JSON.parse(localStorage.getItem(storage) || "[]"),
  );
  const [searchFold, setSearchFold] = useState<string[]>([]);
  function setFold(ids: string[]) {
    if (filtered) {
      setSearchFold(ids);
      return;
    }
    saveFold(ids);
    localStorage.setItem(storage, JSON.stringify(ids));
  }
  const [adding, addTo] = useState("");
  const hideKey = "hide:" + url;
  const [hidden, changeHidden] = useState(() => localStorage[hideKey] === "1");
  const hide = !tab && hidden;
  function setHide(value:boolean) {
    if (!tab) localStorage[hideKey] = value ? "1" : "0";
    changeHidden(value);
  }
  const [q, search] = useState("");
  const [filters, showFilters] = useState(false);
  const [filter, setFilter] = useState<Record<string, string>>({});
  const [doneStyle,displayDone]=useState(()=>localStorage.getItem("doneStyle")||"strike")
  const [order, sort] = useState<Sort>("position");
  const [multi, mode] = useState(false);
  const [picked, pick] = useState<string[]>([]);
  const [operation, choose] = useState("");
  const [value, setValue] = useState("");
  const cats = new Map(groups.map((g) => [g.id, g]));
  const byId = new Map(universe.map((t) => [t.id, t]));
  const eligible = leaves(universe);
  const fields = { ...options, category_id: groups.map((g) => g.id) };
  const choices = { ...fields, tags: [...new Set(items.flatMap(tags))].sort() };
  const label = (v: string) => cats.get(v)?.name ?? display(v);
  const query = q.trim().toLowerCase();
  const filtered = !!query || Object.values(filter).some(Boolean);
  const fold = filtered ? searchFold : savedFold;
  const manual = !tab && !filtered && !hide && order === "position" && !multi;
  const matches = items
    .filter((t) => {
      const g = cats.get(t.category_id);
      return (
        (!hide || t.status !== "완료") &&
        (!query ||
          [
            t.code,
            ...(t.previous_codes ?? []),
            t.title,
            t.description,
            t.memo,
            t.tags,
            g?.name,
            g?.code,
          ].some((v) => v?.toLowerCase().includes(query))) &&
        Object.entries(filter).every(
          ([k, v]) =>
            !v ||
            (k === "tags" ? tags(t).includes(v) : t[k as keyof Task] === v),
        )
      );
    })
    .sort(compare(order));
  const selectedRows = matches.filter((t) => picked.includes(t.id));
  function mark(rows: Task[]) {
    const ids = rows.map((t) => t.id);
    pick(
      ids.every((id) => picked.includes(id))
        ? picked.filter((id) => !ids.includes(id))
        : [...new Set([...picked, ...ids])],
    );
  }
  function reset() {
    search("");
    setFilter({});
    sort("position");
    setHide(false);
    pick([]);
  }
  function bulk(action: string, rows = selectedRows) {
    if (!rows.length) return;
    const edit = action in fields;
    const caption = edit
      ? labels[action as keyof typeof fields] + " → " + label(value)
      : actions[action];
    if (
      !window.confirm(rows.length + "개 작업에 " + caption + "을 적용할까요?" +
        (action === "category_id" ? " 이동한 작업은 새 ID를 받습니다." : ""))
    )
      return;
    void transition(async () => {
      const data = rows.map((row) => {
        const t = latest(row);
        return {
          id: t.id,
          revision: t.revision,
          event: crypto.randomUUID(),
          action: edit ? "edit" : action,
          fields: edit ? { ...values(t), [action]: value } : undefined,
        };
      });
      const result = await api<Task[]>(url + "/batch", "POST", data);
      result.forEach(sync);
      if (action === "trash") trashed(result);
      pick([]);
      choose("");
      setValue("");
    });
  }
  const actions: Record<string, string> =
    tab === 2
      ? { restore: "복원" }
      : tab === 1
        ? { unarchive: "보관 해제", trash: "휴지통 이동" }
        : { archive: "보관", trash: "휴지통 이동" };
  const drag = useRef<{ id: string; group: boolean } | null>(null);
  function dragging(id: string, group: boolean) {
    return {
      draggable: manual,
      onDragStart: (e: React.DragEvent) => {
        drag.current = { id, group };
        e.dataTransfer.setData("text/plain", id);
      },
      onDragEnd: () => {
        drag.current = null;
      },
      onDragOver: (e: React.DragEvent) => {
        if (manual && drag.current && (group || !drag.current.group)) {
          e.preventDefault();
          e.currentTarget.classList.add("over");
        }
      },
      onDragLeave: (e: React.DragEvent) =>
        e.currentTarget.classList.remove("over"),
      onDrop: (e: React.DragEvent) => {
        e.currentTarget.classList.remove("over");
        const source = drag.current;
        if (!manual || !source || source.id === id) return;
        e.preventDefault();
        if (source.group) {
          if (group) moveGroup(source.id, id);
        } else
          moveTask(
            source.id,
            group ? id : byId.get(id)!.category_id,
            group ? undefined : id,
          );
      },
    };
  }
  function moveGroup(id: string, target: string) {
    void transition(async () => {
      const ids = reorder(
        groups.map((g) => g.id),
        id,
        target,
      );
      const revisions = Object.fromEntries(
        groups.map((g) => [g.id, g.position]),
      );
      (
        await api<Category[]>(url + "/order", "POST", { ids, revisions })
      ).forEach(replace);
    });
  }
  function moveTask(id: string, target: string, anchor?: string) {
    void transition(async () => {
      const rows = items
        .map(latest)
        .filter((t) => t.category_id === target)
        .sort(compare("position"));
      const moving = latest(byId.get(id)!);
      const ids = reorder(
        rows.map((t) => t.id),
        id,
        anchor,
      );
      const revisions = Object.fromEntries(
        [...rows, moving].map((t) => [t.id, t.revision]),
      );
      (
        await api<Task[]>(url + "/order", "POST", {
          ids,
          revisions,
          target,
          moving: id,
        })
      ).forEach(sync);
    });
  }
  function depth(t: Task) {
    let n = 0,
      parent = t.parent_id;
    while (parent && n < 5) {
      n++;
      parent = byId.get(parent)?.parent_id ?? null;
    }
    return n * 12;
  }
  const all = groups.every((g) => fold.includes(g.id));
  const menu = useMenu();
  function changeOne(task: Task, action: string, fields?: Partial<Task>) {
    void transition(async () => {
      const t = latest(task);
      const result = await api<Task>(url + "/" + t.id, "PUT", {
        revision: t.revision,
        event: crypto.randomUUID(),
        action,
        fields: fields ? { ...values(t), ...fields } : undefined,
      });
      sync(result);
      if (action === "trash") trashed([result]);
    });
  }
  const caption = (t: Task) => t.code + (multi ? " · 이 작업만" : "");
  function taskActions(t: Task): Item[] {
    const result: Item[] = [
      { label: "상세 정보", icon: <Info />, run: () => open(t) },
    ];
    if (!tab)
      result.push(
        {
          label: "상태 변경",
          icon: <Circle />,
          children: states.map((s) => ({
            label: display(s),
            checked: t.status === s,
            run: () => status(t, s),
          })),
        },
        {
          label: "카테고리 이동",
          icon: <FolderInput />,
          children: groups.map((g) => ({
            label: g.name + " · " + g.code,
            checked: g.id === t.category_id,
            run: () => changeOne(t, "edit", { category_id: g.id }),
          })),
        },
      );
    result.push({
      label: "작업 ID 복사",
      icon: <Copy />,
      run: () =>
        navigator.clipboard
          .writeText(t.code)
          .catch(() => alert("복사할 수 없습니다.")),
    });
    if (tab === 2)
      result.push({
        label: "복원",
        split: true,
        icon: <Undo2 />,
        run: () => changeOne(t, "restore"),
      });
    else
      result.push(
        {
          label: tab ? "보관 해제" : "보관함으로 이동",
          icon: tab ? <ArchiveRestore /> : <Archive />,
          split: true,
          run: () => changeOne(t, tab ? "unarchive" : "archive"),
        },
        {
          label: "휴지통으로 이동",
          icon: <Trash2 />,
          danger: true,
          run: () => changeOne(t, "trash"),
        },
      );
    return result;
  }
  function status(task: Task, state: string) {
    changeOne(task, "edit", { status: state });
  }
  return (
    <>
      {menu.panel}
      <div className="tools">
        <input
          type="search"
          aria-label="작업 검색"
          placeholder="ID, 제목, 메모 검색"
          value={q}
          onChange={(e) => {
            search(e.target.value);
            pick([]);
          }}
        />
        <b>{matches.length}개</b>
        <button className="bring" onClick={importFile}>
          <FileUp />
          가져오기
        </button>
        <ExportMenu
          url={url}
          groups={groups}
          matches={matches}
          selected={selectedRows}
          flush={() => transition(async () => {})}
        />
        <button
          aria-pressed={filters || filtered}
          onClick={() => showFilters(!filters)}
        >
          <SlidersHorizontal />
          필터
          {Object.values(filter).some(Boolean)
            ? " · " + Object.values(filter).filter(Boolean).length
            : ""}
        </button>
        <select
          aria-label="정렬"
          value={order}
          onChange={(e) => sort(e.target.value as Sort)}
        >
          {Object.entries(sorts).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        {(filtered || hide || order !== "position") && (
          <button onClick={reset}>초기화</button>
        )}
        <button title="간략 보기 전환" aria-label="간략 보기 전환" onClick={()=>{
          const root = document.documentElement;
          root.dataset.density = localStorage.density = root.dataset.density === "dense" ? "normal" : "dense";
        }}><span className="densityIcon" aria-hidden="true">☰</span></button>
        <button
          aria-pressed={multi}
          onClick={() =>
            transition(async () => {
              close();
              pick([]);
              mode(!multi);
              addTo("");
            })
          }
        >
          <ListChecks />
          {multi ? "선택 종료" : "다중 선택"}
        </button>
        {!tab && (
          <>
            <button
              aria-pressed={hide}
              onClick={() => {
                setHide(!hide);
                pick([]);
              }}
            >
              <span>{hide && <Check size={13} />}</span>완료 숨기기
            </button>
            <select aria-label="완료 작업 표시" value={doneStyle} onChange={e=>{displayDone(e.target.value);localStorage.setItem("doneStyle",e.target.value)}}>
              <option value="strike">취소선 및 흐리게</option><option value="dim">흐리게만</option><option value="plain">일반 텍스트</option>
            </select>
            <button onClick={() => setFold(all ? [] : groups.map((g) => g.id))}>
              {all ? <ChevronsUpDown /> : <ChevronsDownUp />}
              {all ? "전체 펼치기" : "전체 접기"}
            </button>
          </>
        )}
      </div>
      {filters && (
        <div className="tools filter">
          {Object.entries(choices).map(([k, vs]) => (
            <select
              key={k}
              aria-label={labels[k as keyof typeof choices] + " 필터"}
              value={filter[k] || ""}
              onChange={(e) => {
                pick([]);
                setFilter({ ...filter, [k]: e.target.value });
              }}
            >
              <option value="">{labels[k as keyof typeof choices]} 전체</option>
              {vs.map((v) => (
                <option key={v} value={v}>
                  {k === "category_id"
                    ? label(v) + " · " + cats.get(v)?.code
                    : k === "status"
                      ? display(v)
                      : v}
                </option>
              ))}
            </select>
          ))}
        </div>
      )}
      {multi && (
        <div className="tools bulk">
          <b>{selectedRows.length}개 선택</b>
          <button
            disabled={!matches.length}
            onClick={() => pick(matches.map((t) => t.id))}
          >
            전체 선택
          </button>
          <button disabled={!picked.length} onClick={() => pick([])}>
            선택 해제
          </button>
          <select
            aria-label="일괄 변경"
            value={operation}
            onChange={(e) => {
              choose(e.target.value);
              setValue("");
            }}
          >
            <option value="">일괄 변경</option>
            {!tab &&
              Object.keys(fields).map((k) => (
                <option key={k} value={k}>
                  {labels[k as keyof typeof fields]}
                </option>
              ))}
            {Object.entries(actions).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          {operation in fields && (
            <select
              aria-label="변경 값"
              value={value}
              onChange={(e) => setValue(e.target.value)}
            >
              <option value="">값 선택</option>
              {fields[operation as keyof typeof fields].map((v) => (
                <option key={v} value={v}>
                  {label(v)} {cats.get(v)?.code}
                </option>
              ))}
            </select>
          )}
          <button
            className="primary"
            disabled={
              !selectedRows.length ||
              !operation ||
              (operation in fields && !value)
            }
            onClick={() => bulk(operation)}
          >
            적용
          </button>
          {!tab && (
            <button
              disabled={!matches.some((t) => t.status === "완료")}
              onClick={() =>
                bulk(
                  "archive",
                  matches.filter((t) => t.status === "완료"),
                )
              }
            >
              결과 중 완료 보관 (
              {matches.filter((t) => t.status === "완료").length})
            </button>
          )}
        </div>
      )}
      {!tab && (
        <div className="metrics">
          전체 <b>{progress(eligible)}</b> 필수{" "}
          <b>{progress(eligible.filter((t) => t.kind === "필수"))}</b>
        </div>
      )}
      {filtered && !matches.length && <p>조건에 맞는 작업이 없습니다.</p>}

      {groups.map((g, i) => {
        const list = matches.filter((t) => t.category_id === g.id);
        if ((tab || filtered) && !list.length) return null;
        const closed = fold.includes(g.id);
        return (
          <div className="group" key={g.id}>
            <div className="ghead" {...dragging(g.id, true)}>
              {multi && (
                <input
                  type="checkbox"
                  aria-label={g.name + " 전체 선택"}
                  disabled={!list.length}
                  checked={
                    !!list.length && list.every((t) => picked.includes(t.id))
                  }
                  onChange={() => mark(list)}
                />
              )}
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
                  {progress(eligible.filter((t) => t.category_id === g.id))}
                </time>
              </button>
              {!tab && !multi && (
                <>
                  {manual && (
                    <Arrows
                      index={i}
                      size={groups.length}
                      move={(by) => moveGroup(g.id, groups[i + by].id)}
                    />
                  )}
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
                  className="taskrow" data-done={doneStyle}
                  onContextMenu={(e) =>
                    menu.show(e, caption(t), taskActions(t))
                  }
                  {...dragging(t.id, false)}
                  data-selected={
                    multi ? picked.includes(t.id) : t.id === selected
                  }
                  data-state={t.status}
                  style={
                    t.parent_id ? { paddingLeft: 6 + depth(t) } : undefined
                  }
                >
                  {multi ? (
                    <input
                      type="checkbox"
                      aria-label={t.code + " 선택"}
                      checked={picked.includes(t.id)}
                      onChange={() => mark([t])}
                    />
                  ) : (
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
                  )}
                  <button
                    className="tasklink"
                    onClick={() => (multi ? mark([t]) : open(t))}
                  >
                    <span title={t.code}>{t.code}</span>
                    <span title={t.title}>
                      {t.parent_id
                        ? "↳ " + (byId.get(t.parent_id)?.code ?? "상위") + " · "
                        : ""}
                      {t.title}
                    </span>
                    {(!cycle[t.status] || !!tab) && <i>{display(t.status)}</i>}
                  </button>
                  {!tab && !multi && (
                    <>
                      {manual && (
                        <Arrows
                          index={j}
                          size={list.length}
                          move={(by) => moveTask(t.id, g.id, list[j + by].id)}
                        />
                      )}
                    </>
                  )}
                  {menu.button(caption(t), () => taskActions(t))}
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
